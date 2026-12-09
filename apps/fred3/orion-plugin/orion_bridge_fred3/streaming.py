"""Live rows: push the machine's telemetry rows to the ORION relay while somebody reads them.

``get_status`` travels on the command channel, one request per reading, a few
per second at best. A digital twin that runs next to the machine from another
computer needs every row, at the machine's own 10 Hz, as it is logged. That
does not fit there, so the server hands this device a one-time publish address
over its own authenticated socket (the internal ``_stream_start`` action, kind
``rows``) and the rows go out on a WebSocket of their own:

    link reader thread -> queue -> JSON text -> ws.send(text)

Every message is one JSON object, in the shape of the twin link itself
(``protocol.py``): ``{"meta": {...}, "stamp": ...}`` once per session, first,
then ``{"row": {...}}`` per sample. The reader on the other side can therefore
be the same code that reads the Pi directly. Rows are never queued for long:
if the link to the relay is slow the oldest waiting row is dropped and counted.

Camera frames ride on the same socket, as binary messages, while the machine's
camera feed runs and ``video_fps`` (device config) is above 0: the link asks the
machine for video ({"video": true}) and only the newest frame of each camera
waits, never in front of a row; each camera ("microscope", the measuring one, and
"webcam", the overview webcam) is sent at ``video_fps``. Each frame is a JPEG that
carries its camera and its time: a COM segment right after the SOI marker holds
``fred3:{"cam", "n", "t_s", "t_epoch", "w", "h"}``
(``with_meta`` / ``split_meta``), so a reader lines it up with the rows; image
viewers ignore COM segments.

Where rows may go is not up to the caller: only the ORION servers this bridge
knows, this computer itself, and hosts the operator listed in the device's
``stream_hosts``.
"""
from __future__ import annotations

import json
import queue
import struct
import threading
import time
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit

from . import protocol

KIND = "rows"
CONNECT_TIMEOUT_S = 10.0
MIN_RATE_HZ = 0.2
MAX_RATE_HZ = protocol.ROW_RATE_HZ      # the machine samples at 10 Hz; asking for more gets 10
MAX_SECONDS = 3600.0
QUEUE_ROWS = 50                         # rows waiting for a slow relay before the oldest is dropped
LOOPBACK = ("localhost", "127.0.0.1", "::1")
VIDEO_FPS = 5.0                         # default frames per second sent with the rows (device config video_fps)
MAX_VIDEO_FPS = 15.0
META_TAG = b"fred3:"


def with_meta(jpeg: bytes, meta: dict) -> bytes:
    """The JPEG with a COM segment ``fred3:<json meta>`` right after its SOI marker."""
    if jpeg[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    body = META_TAG + json.dumps(meta, separators=(",", ":")).encode("utf-8")
    return jpeg[:2] + b"\xff\xfe" + struct.pack(">H", len(body) + 2) + body + jpeg[2:]


def split_meta(data: bytes):
    """(meta or None, data) of a frame written by with_meta."""
    if data[:4] == b"\xff\xd8\xff\xfe" and len(data) > 6:
        size = struct.unpack(">H", data[4:6])[0]
        body = data[6:4 + size]
        if body.startswith(META_TAG):
            try:
                return json.loads(body[len(META_TAG):].decode("utf-8")), data
            except ValueError:
                pass
    return None, data


def known_hosts(extra: Iterable[str] = ()) -> set:
    """Hosts this device may publish to."""
    hosts = set(LOOPBACK)
    try:
        from orion_bridge.servers import SERVERS
        for info in SERVERS.values():
            host = urlsplit(info.get("url") or "").hostname
            if host:
                hosts.add(host.lower())
    except Exception:  # noqa: BLE001 — an old bridge without that table: loopback + configured only
        pass
    hosts.update(h.strip().lower() for h in extra if h and h.strip())
    return hosts


def check_url(url: Any, extra_hosts: Iterable[str] = ()) -> str:
    """Return the url if this device may publish there, else raise ValueError."""
    parts = urlsplit(str(url or ""))
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("ws", "wss") or not host:
        raise ValueError("the publish address must be a ws:// or wss:// URL")
    if host not in known_hosts(extra_hosts):
        raise ValueError(f"this device does not publish to '{host}' (not an ORION server of this "
                         f"bridge; add it to the device's stream_hosts to allow it)")
    if parts.scheme == "ws" and host not in LOOPBACK:
        raise ValueError("rows to another computer must use wss:// (encrypted)")
    return str(url)


class RowPublisher(threading.Thread):
    """One outgoing stream of rows. ``link`` is the TwinLinkClient that reads the machine."""

    def __init__(self, link: Any, *, url: str, stream_id: str, token: str, rate_hz: float,
                 max_seconds: float, max_message_bytes: int, video_fps: float = 0.0,
                 max_frame_bytes: int = 400_000):
        super().__init__(daemon=True, name=f"fred3-rows-{stream_id[:6]}")
        self.link = link
        self.url, self.stream_id, self._token = url, stream_id, token
        self.rate_hz = float(rate_hz)
        self.max_seconds, self.max_message_bytes = float(max_seconds), int(max_message_bytes)
        self.connected = threading.Event()
        self.finished = threading.Event()
        self._halt = threading.Event()
        self._queue: "queue.Queue[tuple]" = queue.Queue(maxsize=QUEUE_ROWS)
        self.error = ""
        self.messages = 0
        self.rows = 0
        self.bytes = 0
        self.dropped = 0
        self.video_fps = float(video_fps)
        self.max_frame_bytes = int(max_frame_bytes)
        self._frame: dict = {}                 # cam -> the newest frame not sent yet
        self._frame_at: dict = {}              # cam -> when one was last sent
        self.frames = 0
        self.frames_skipped = 0
        self.started = time.monotonic()
        self.ended_because = ""

    # ── link side (called from the link's reader thread) ─────────────────────
    def _listen(self, kind: str, payload: Any) -> None:
        if kind == "frame":
            cam = str((payload.get("meta") or {}).get("cam") or "microscope")
            if self._frame.get(cam) is not None:
                self.frames_skipped += 1
            self._frame[cam] = payload           # the newest replaces one of that camera not sent yet
            return
        item = (kind, payload)
        try:
            self._queue.put_nowait(item)
            return
        except queue.Full:
            pass
        try:
            self._queue.get_nowait()            # the oldest waiting row goes, the newest stays
            self.dropped += 1
        except queue.Empty:
            pass
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    # ── control ──────────────────────────────────────────────────────────────
    def stop(self, reason: str = "stopped") -> None:
        if not self.ended_because:
            self.ended_because = reason
        self._halt.set()

    def status(self) -> dict:
        elapsed = max(0.001, time.monotonic() - self.started)
        return {"stream_id": self.stream_id, "kind": KIND,
                "active": self.is_alive() and not self.finished.is_set(),
                "rate_hz": self.rate_hz, "rows": self.rows, "rows_per_s": round(self.rows / elapsed, 1),
                "kbps": round(self.bytes * 8 / 1000 / elapsed, 1), "dropped": self.dropped,
                "seconds": round(elapsed, 1), "video_fps": self.video_fps, "frames": self.frames,
                "frames_skipped": self.frames_skipped,
                "error": self.error or None, "ended_because": self.ended_because or None}

    # ── publishing ───────────────────────────────────────────────────────────
    def _send(self, ws: Any, obj: dict) -> bool:
        data = json.dumps(obj, separators=(",", ":"), default=str)
        if len(data) > self.max_message_bytes:
            self.dropped += 1
            return False
        ws.send(data)
        self.messages += 1
        self.bytes += len(data)
        return True

    def _send_frames(self, ws: Any) -> None:
        """The newest frame of each camera, if one is waiting and that camera's video rate allows it."""
        for cam in list(self._frame):
            frame = self._frame.get(cam)
            now = time.monotonic()
            if frame is None or now - self._frame_at.get(cam, -float("inf")) < 1.0 / self.video_fps:
                continue
            self._frame[cam] = None
            try:
                data = with_meta(frame["jpeg"], frame["meta"])
            except (KeyError, TypeError, ValueError):
                continue
            self._frame_at[cam] = now
            if len(data) > self.max_frame_bytes:
                self.frames_skipped += 1
                continue
            ws.send(data)
            self.frames += 1
            self.bytes += len(data)

    def run(self) -> None:
        try:
            from websockets.sync.client import connect
        except Exception as exc:  # noqa: BLE001
            self.error = f"live rows need the 'websockets' package (>= 12): {exc}"
            self.finished.set()
            return
        self.link.add_listener(self._listen)
        video = self.video_fps > 0
        if video:
            self.link.want_video(True)
        try:
            with connect(self.url, open_timeout=CONNECT_TIMEOUT_S, close_timeout=2.0,
                         max_size=65536) as ws:
                ws.send(json.dumps({"stream_id": self.stream_id, "token": self._token}))
                self.connected.set()
                meta, stamp = self.link.meta()
                if meta or stamp:
                    self._send(ws, {"meta": meta, "stamp": stamp})
                every_row = self.rate_hz >= protocol.ROW_RATE_HZ - 1e-9
                period = 1.0 / self.rate_hz
                last_row_at = -float("inf")
                while not self._halt.is_set():
                    if time.monotonic() - self.started > self.max_seconds:
                        self.stop("time limit reached")
                        break
                    try:
                        kind, payload = self._queue.get(timeout=0.05 if video else 1.0)
                    except queue.Empty:
                        kind, payload = None, None
                    if kind == "meta":
                        self._send(ws, payload)              # a new session: its header
                    elif kind == "row":
                        now = time.monotonic()
                        if every_row or now - last_row_at >= period:     # else thinned to the requested rate
                            last_row_at = now
                            if self._send(ws, {"row": payload}):
                                self.rows += 1
                    if video:
                        self._send_frames(ws)
        except Exception as exc:  # noqa: BLE001 — closed by the server, network gone
            name = type(exc).__name__
            if "ConnectionClosed" in name:
                self.ended_because = self.ended_because or "closed by the server"
            else:
                self.error = f"{name}: {exc}"[:300]
        finally:
            self.link.remove_listener(self._listen)
            if video:
                self.link.want_video(False)
            self.ended_because = self.ended_because or ("error" if self.error else "finished")
            self.finished.set()


def start(link: Any, params: dict, extra_hosts: Iterable[str] = (), video_fps: float = VIDEO_FPS) -> RowPublisher:
    """Validate the request and start publishing. Raises ValueError on a bad request."""
    kind = str(params.get("kind") or KIND)
    if kind != KIND:
        raise ValueError(f"this device streams rows, not {kind}")
    url = check_url(params.get("url"), extra_hosts)
    stream_id, token = str(params.get("stream_id") or ""), str(params.get("token") or "")
    if not stream_id or not token:
        raise ValueError("stream_id and token are required")

    def num(key: str, default: float, low: float, high: float) -> float:
        try:
            return min(max(float(params.get(key) or default), low), high)
        except (TypeError, ValueError):
            return default

    pub = RowPublisher(
        link, url=url, stream_id=stream_id, token=token,
        rate_hz=num("rate_hz", protocol.ROW_RATE_HZ, MIN_RATE_HZ, MAX_RATE_HZ),
        max_seconds=num("max_seconds", 1800, 5, MAX_SECONDS),
        max_message_bytes=int(num("max_message_bytes", 64_000, 4_000, 1_000_000)),
        video_fps=min(max(float(video_fps or 0.0), 0.0), MAX_VIDEO_FPS),
        max_frame_bytes=int(num("max_frame_bytes", 400_000, 10_000, 4_000_000)))
    pub.start()
    return pub
