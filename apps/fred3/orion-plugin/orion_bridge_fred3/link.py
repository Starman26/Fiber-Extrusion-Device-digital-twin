"""link.py — TCP client for the FrED 3.0 twin link (stdlib only).

One background thread owns the socket: it connects, reads the JSON lines the
machine streams, keeps the latest row / a rolling history / the session meta,
resolves pending requests by ``id``, sends the fault heartbeat, and reconnects
when the link drops. Callers never touch the socket for reading; they only
``request()`` (send + wait for the matching reply) or read the cached state.

Fault heartbeat: the machine clears an injected fault when it hears no
``{"ping": 1}`` for 6 s, so while this client holds a fault the reader thread
pings every 2 s. The hold ends when the requested duration is over, when the
machine reports the fault gone, when the link drops (the machine clears the
fault of a client that disconnects) or when the caller clears it. A fault is
never re-injected after a reconnect.
"""

from __future__ import annotations

import base64
import collections
import json
import logging
import socket
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Tuple

from . import protocol

log = logging.getLogger(__name__)

RECV_TIMEOUT_S = 0.25         # also the tick of the heartbeat / deadline checks
RECONNECT_MIN_S = 0.5
RECONNECT_MAX_S = 5.0
MAX_LINE_BYTES = 1 << 20
MAX_EVENTS = 200


class LinkError(RuntimeError):
    """The request could not be delivered (link down or dropped mid-request)."""


class LinkTimeout(LinkError):
    """The machine did not answer in time."""


class TwinLinkClient:
    def __init__(self, host: str, port: int = protocol.DEFAULT_PORT, *,
                 connect_timeout_s: float = 5.0, history_s: float = 600.0,
                 ping_period_s: float = protocol.PING_PERIOD_S):
        self.host, self.port = host, int(port)
        self.connect_timeout_s = float(connect_timeout_s)
        self.history_s = float(history_s)
        self.ping_period_s = float(ping_period_s)

        self._lock = threading.Lock()          # cached state
        self._send_lock = threading.Lock()     # socket writes
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._connected = threading.Event()
        self._listeners: List[Any] = []        # fn(kind, payload), called from the reader thread
        self._video_wanted = 0                 # listeners that want camera frames (streaming.py)
        self._camera: Optional[bool] = None    # the machine's answer to {"video": true}: camera feed running
        self._frames = 0
        self._cameras: list = []               # cameras the machine streams ("microscope", "webcam")
        self._first_row = threading.Event()

        self._next_id = 0
        self._pending: Dict[int, Dict[str, Any]] = {}

        self._meta: Dict[str, Any] = {}
        self._stamp: Optional[str] = None
        self._row: Optional[Dict[str, Any]] = None
        self._row_mono = 0.0
        maxlen = max(100, int(self.history_s * protocol.ROW_RATE_HZ * 1.2))
        self._history: Deque[Tuple[float, Dict[str, Any]]] = collections.deque(maxlen=maxlen)
        self._events: Deque[Tuple[float, Any, str]] = collections.deque(maxlen=MAX_EVENTS)

        self._connects = 0
        self._last_error: Optional[str] = None
        self._connected_mono = 0.0

        # Fault held by this client (heartbeat owner).
        self._held: Optional[Dict[str, Any]] = None
        self._last_fault_end: Optional[Dict[str, Any]] = None

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = threading.Event()         # one per thread: a stale thread never revives
        self._thread = threading.Thread(target=self._run, args=(self._stop,),
                                        name="fred3-link", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close_socket()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._mark_down("disconnected by the bridge")

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def wait_connected(self, timeout: float) -> bool:
        return self._connected.wait(timeout)

    def wait_first_row(self, timeout: float) -> bool:
        return self._first_row.wait(timeout)

    # ── cached state ──────────────────────────────────────────────────────────

    def latest(self) -> Tuple[Optional[Dict[str, Any]], Optional[float]]:
        """(latest row, its age in seconds) — (None, None) before the first row."""
        with self._lock:
            if self._row is None:
                return None, None
            return dict(self._row), time.monotonic() - self._row_mono

    def history(self, seconds: float) -> List[Tuple[float, Dict[str, Any]]]:
        """Rows received in the last ``seconds`` as (age_s, row), oldest first."""
        now = time.monotonic()
        with self._lock:
            return [(now - t, r) for t, r in self._history if now - t <= seconds]

    def events(self, seconds: float) -> List[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            return [{"age_s": round(now - t, 1), "session_time_s": ts, "event": ev}
                    for t, ts, ev in self._events if now - t <= seconds]

    def meta(self) -> Tuple[Dict[str, Any], Optional[str]]:
        with self._lock:
            return dict(self._meta), self._stamp

    # ── listeners (live rows, see streaming.py) ───────────────────────────────

    def add_listener(self, fn) -> None:
        """``fn(kind, payload)`` for every "row" (the row dict), "meta" ({"meta", "stamp"}) and, while some
        listener wants video, "frame" ({"meta": {cam, n, t_s, t_epoch, w, h}, "jpeg": bytes}); called from the reader
        thread, it must not block."""
        with self._lock:
            if fn not in self._listeners:
                self._listeners.append(fn)

    def remove_listener(self, fn) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def want_video(self, on: bool) -> None:
        """Ask the machine for camera frames while at least one listener wants them (asked again on reconnect)."""
        with self._lock:
            before = self._video_wanted
            self._video_wanted = max(0, before + (1 if on else -1))
            changed = (before == 0) != (self._video_wanted == 0)
            wanted = self._video_wanted > 0
        if changed:
            try:
                self.send({"video": wanted})
            except LinkError:
                pass

    def _notify(self, kind: str, payload: Any) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(kind, payload)
            except Exception:  # noqa: BLE001 — a listener must never take the link down
                pass

    def info(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "connected": self.connected,
                "connections_made": self._connects,
                "connected_for_s": (round(time.monotonic() - self._connected_mono, 1)
                                    if self.connected else None),
                "last_link_error": self._last_error,
                "camera": self._camera,
                "cameras": list(self._cameras),
                "frames_received": self._frames,
            }

    # ── requests ──────────────────────────────────────────────────────────────

    def send(self, payload: Dict[str, Any]) -> None:
        """Send one JSON line. Raises LinkError when the link is down."""
        data = (json.dumps(payload) + "\n").encode("utf-8")
        with self._send_lock:
            sock = self._sock
            if sock is None or not self.connected:
                raise LinkError("not connected to the FrED 3.0 twin link at %s:%s"
                                % (self.host, self.port))
            try:
                sock.sendall(data)
            except OSError as exc:
                raise LinkError("send failed: %s" % exc) from None

    def request(self, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
        """Send a request and wait for the reply carrying the same ``id``.

        Returns the reply dict (it may be a ``{"refused": ...}``). Raises
        LinkTimeout if nothing came back, LinkError if the link is or goes down.
        """
        with self._lock:
            self._next_id += 1
            req_id = self._next_id
            slot = {"event": threading.Event(), "reply": None, "error": None}
            self._pending[req_id] = slot
        try:
            self.send(dict(payload, id=req_id))
            if not slot["event"].wait(timeout):
                raise LinkTimeout("no reply from the machine within %.1f s" % timeout)
            if slot["error"] is not None:
                raise LinkError(slot["error"])
            return slot["reply"]
        finally:
            with self._lock:
                self._pending.pop(req_id, None)

    # ── fault heartbeat ───────────────────────────────────────────────────────

    def hold_fault(self, name: str, max_s: float) -> None:
        """Start keeping ``name`` alive with pings for at most ``max_s`` seconds."""
        now = time.monotonic()
        with self._lock:
            self._held = {"name": name, "started": now, "deadline": now + max_s,
                          "max_s": max_s, "last_ping": now, "seen_in_rows": False,
                          "pings_sent": 0}

    def release_fault(self, reason: str) -> None:
        with self._lock:
            self._end_hold_locked(reason)

    def held_fault(self) -> Optional[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            h = self._held
            if h is None:
                return None
            return {"name": h["name"], "active_for_s": round(now - h["started"], 1),
                    "remaining_s": round(max(0.0, h["deadline"] - now), 1),
                    "max_s": h["max_s"], "seen_in_telemetry": h["seen_in_rows"],
                    "heartbeats_sent": h["pings_sent"]}

    def last_fault_end(self) -> Optional[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            e = self._last_fault_end
            if e is None:
                return None
            return {"name": e["name"], "reason": e["reason"],
                    "lasted_s": e["lasted_s"], "ended_s_ago": round(now - e["mono"], 1)}

    def _end_hold_locked(self, reason: str) -> None:
        h, self._held = self._held, None
        if h is not None:
            now = time.monotonic()
            self._last_fault_end = {"name": h["name"], "reason": reason, "mono": now,
                                    "lasted_s": round(now - h["started"], 1)}

    def _tick_fault(self) -> None:
        now = time.monotonic()
        with self._lock:
            h = self._held
            if h is None:
                return
            expired = now >= h["deadline"]
            ping_due = (not expired) and now - h["last_ping"] >= self.ping_period_s
            if expired:
                self._end_hold_locked("max_s reached (%.0f s)" % h["max_s"])
            elif ping_due:
                h["last_ping"] = now
                h["pings_sent"] += 1
        try:
            if expired:
                # The machine clears it on its own timer too; this makes it explicit.
                self.send({"fault": ""})
            elif ping_due:
                self.send({"ping": 1})
        except LinkError:
            pass        # the reader loop notices the drop and ends the hold

    # ── reader thread ─────────────────────────────────────────────────────────

    def _run(self, stop: threading.Event) -> None:
        backoff = RECONNECT_MIN_S
        while not stop.is_set():
            try:
                sock = socket.create_connection((self.host, self.port),
                                                timeout=self.connect_timeout_s)
            except OSError as exc:
                with self._lock:
                    self._last_error = "connect to %s:%s failed: %s" % (self.host, self.port, exc)
                if stop.wait(backoff):
                    break
                backoff = min(backoff * 2.0, RECONNECT_MAX_S)
                continue
            backoff = RECONNECT_MIN_S
            if stop.is_set():
                sock.close()
                break
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            sock.settimeout(RECV_TIMEOUT_S)
            with self._send_lock:
                self._sock = sock
            with self._lock:
                self._connects += 1
                self._connected_mono = time.monotonic()
            self._connected.set()
            with self._lock:
                wanted = self._video_wanted > 0
            if wanted:
                try:
                    self.send({"video": True})
                except LinkError:
                    pass
            reason = self._read_loop(sock, stop)
            if stop.is_set():
                # stop() already tore the shared state down (and a newer thread
                # may own it by now): only this thread's socket is ours to close.
                try:
                    sock.close()
                except OSError:
                    pass
                break
            self._close_socket()
            self._mark_down(reason)
            log.warning("fred3 link %s:%s dropped: %s", self.host, self.port, reason)

    def _mark_down(self, reason: str) -> None:
        self._connected.clear()
        self._first_row.clear()
        with self._lock:
            self._last_error = reason
            self._row = None        # a row from before the drop must not pass as current
            self._end_hold_locked("link to the machine lost (%s); the machine clears the "
                                  "fault of a client that disconnects" % reason)
            for slot in self._pending.values():
                slot["error"] = "link to the machine lost: %s" % reason
                slot["event"].set()

    def _read_loop(self, sock: socket.socket, stop: threading.Event) -> str:
        buf = b""
        while not stop.is_set():
            self._tick_fault()
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError as exc:
                return "socket error: %s" % exc
            if not chunk:
                return "closed by the machine"
            buf += chunk
            if len(buf) > MAX_LINE_BYTES and b"\n" not in buf:
                return "protocol error: line longer than %d bytes" % MAX_LINE_BYTES
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    self._on_message(msg)
        return "stopped"

    def _on_message(self, msg: Dict[str, Any]) -> None:
        row = msg.get("row")
        if isinstance(row, dict):
            self._on_row(row)
            return
        frame = msg.get("frame")
        if isinstance(frame, dict):
            try:
                jpeg = base64.b64decode(str(frame.get("jpeg") or ""), validate=True)
            except ValueError:
                return
            meta = {k: frame.get(k) for k in ("n", "t_s", "t_epoch", "w", "h")}
            meta["cam"] = str(frame.get("cam") or "microscope")
            with self._lock:
                self._frames += 1
                self._camera = True
                if meta["cam"] not in self._cameras:
                    self._cameras.append(meta["cam"])
            self._notify("frame", {"meta": meta, "jpeg": jpeg})
            return
        if "video_ack" in msg:
            with self._lock:
                self._camera = bool(msg.get("camera"))
                if isinstance(msg.get("cameras"), list):
                    self._cameras = [str(c) for c in msg["cameras"]]
        if "meta" in msg:
            with self._lock:
                self._meta = msg.get("meta") if isinstance(msg.get("meta"), dict) else {}
                self._stamp = msg.get("stamp")
            self._notify("meta", {"meta": dict(self._meta), "stamp": self._stamp})
            return
        req_id = msg.get("id")
        with self._lock:
            slot = self._pending.get(req_id) if isinstance(req_id, int) else None
            if slot is not None:
                slot["reply"] = msg
                slot["event"].set()

    def _on_row(self, row: Dict[str, Any]) -> None:
        now = time.monotonic()
        with self._lock:
            self._row, self._row_mono = row, now
            self._history.append((now, row))
            while self._history and now - self._history[0][0] > self.history_s:
                self._history.popleft()
            event = protocol.text(row.get("event"))
            if event:
                self._events.append((now, protocol.num(row.get("t_s")), event))
            h = self._held
            if h is not None:
                machine_fault = protocol.text(row.get("fault"))
                if machine_fault == h["name"]:
                    h["seen_in_rows"] = True
                elif h["seen_in_rows"]:
                    why = "cleared by the machine"
                    if event and event.startswith("fault_off"):
                        why += " (%s)" % event
                    elif machine_fault:
                        why = "replaced on the machine by %s" % machine_fault
                    self._end_hold_locked(why)
        self._first_row.set()
        self._notify("row", row)

    def _close_socket(self) -> None:
        with self._send_lock:
            sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
