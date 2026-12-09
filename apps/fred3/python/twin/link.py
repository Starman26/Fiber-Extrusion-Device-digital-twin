"""Streams the session rows to the digital twin on the PC, live, over the local network (TCP, one JSON object per line).

The Pi is the server: the PC (apps/scripts/shadow_twin.py, the Digital Twin tab, the Saiph/ORION bridge) connects to
<pi-ip>:5555 whenever it wants, any number of times. On connect it receives
    {"meta": {...session_<stamp>.meta.json...}, "stamp": "<stamp>"}
and then every row the Recorder writes to the session CSV, with the same columns and the Pi clock (t_s, t_epoch):
    {"row": {"t_s": 12.3, "t_epoch": ..., "temperature_filtered_C": ..., "ig_mm_mean_window": ..., ...}}

Requests from the PC on the same connection, one JSON line each ("id" is echoed in the reply):
    {"set": {"target_temperature_C": 100, ...}, "id": 7}   ->  {"ack": {...applied...}, "id": 7}        control.py
    {"phase": "extrusion_ok", "note": "", "id": 8}         ->  {"phase_ack": "extrusion_ok", "note": "", "id": 8}
    {"fault": "feed_slip", "max_s": 120, "id": 9}          ->  {"fault_ack": "feed_slip", "id": 9}      faults.py
    {"fault": "", "id": 10}                                ->  {"fault_ack": "", "id": 10}              (clear)
    {"ping": true}                                         ->  no reply (heartbeat of an active fault)
    {"stop": true, "id": 11}                               ->  {"stop_ack": true, "id": 11}             control.py
    {"status": true, "id": 12}                             ->  {"status_ack": {...}, "id": 12}          control.py
    {"permit": {"control": true, "faults": true}, "id": 13} -> {"permit_ack": {...}, "id": 13}          control.py
    {"loops": {"fans": true, "temperature": true}, "max_s": 1800, "id": 14} -> {"loops_ack": {...}}     control.py
    {"video": true, "id": 15}                              ->  {"video_ack": true, "camera": true, "cameras": [...], "id": 15}
With video on, the client also gets {"frame": {"cam", "n", "t_s", "t_epoch", "w", "h", "jpeg": "<base64>"}} lines from
each camera that runs (frame_stream.py; cam "microscope" is the measuring camera while its feed runs, "webcam" the
overview webcam of webcam.py): only the newest frame of each camera waits for a slow client, never in front of the rows.
Anything not allowed is answered with {"refused": "reason", "id": n}.

Nothing here can slow the FrED down: publish() only puts the line in a queue per client; a client that reads too slowly
loses its oldest rows (QUEUE_ROWS), and a client that disconnects is simply dropped.

Options through the environment:  TWIN_LINK=0 (off)  TWIN_LINK_PORT=5555
"""
import json
import math
import os
import queue
import socket
import threading

PORT = int(os.environ.get("TWIN_LINK_PORT", "5555"))
QUEUE_ROWS = 600   # 60 s of rows at 10 Hz per client


def enabled():
    return os.environ.get("TWIN_LINK", "1") != "0"


def _clean(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


class TwinLink:
    def __init__(self, recorder, port=PORT):
        self.recorder, self.port = recorder, port
        self.clients = []          # (socket, queue)
        self.lock = threading.Lock()
        self.running = False
        self.server = None
        self.sent = 0
        self.control = None        # control.TwinControl, set by runtime.py
        self.faults = None         # faults.PhysicalFaults, idem
        self.video = set()         # sockets of the clients that asked for video
        self.frame_slot = {}       # socket -> {cam: newest frame line not sent yet}
        self.cameras = {}          # cam -> frame_stream.FrameStream, set by runtime.py

    def _hello(self):
        meta = {}
        try:
            with open(self.recorder.meta_path, encoding="utf-8") as fh:
                meta = json.load(fh)
        except Exception:
            pass
        return json.dumps({"meta": meta, "stamp": self.recorder.stamp}) + "\n"

    def publish(self, row):
        """Called by the Recorder after every row it writes. Never blocks, never raises."""
        if not self.clients:
            return
        try:
            line = json.dumps({"row": {k: _clean(v) for k, v in row.items()}}) + "\n"
        except Exception:
            return
        with self.lock:
            clients = list(self.clients)
        for _, q in clients:
            try:
                q.put_nowait(line)
            except queue.Full:
                try:
                    q.get_nowait()          # drop the oldest row, keep the newest
                    q.put_nowait(line)
                except Exception:
                    pass
        self.sent += 1

    def wants_video(self):
        return bool(self.video)

    def publish_frame(self, frame):
        """From frame_stream.py: the newest frame of a camera replaces the one of that camera a client has not
        received yet. Never blocks."""
        try:
            line = (json.dumps({"frame": frame}) + "\n").encode("utf-8")
        except Exception:
            return
        cam = frame.get("cam", "microscope")
        with self.lock:
            for conn in self.video:
                self.frame_slot.setdefault(conn, {})[cam] = line

    def _reply(self, q, msg):
        line = json.dumps(msg) + "\n"
        try:
            q.put_nowait(line)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(line)
            except Exception:
                pass

    def _read_client(self, conn, addr, q):
        """Requests from the PC. Ends when the client disconnects."""
        buf = b""
        while self.running:
            try:
                chunk = conn.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            if len(buf) > 65536:
                buf = b""
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                req_id = msg.get("id")
                if "ping" in msg:
                    if self.faults is not None:
                        self.faults.ping()
                    continue
                if "video" in msg:
                    with self.lock:
                        if msg["video"]:
                            self.video.add(conn)
                        else:
                            self.video.discard(conn)
                            self.frame_slot.pop(conn, None)
                    self._reply(q, {"video_ack": bool(msg["video"]), "camera": bool(self.cameras),
                                    "cameras": sorted(self.cameras), "id": req_id})
                    continue
                if "fault" in msg:
                    if self.faults is None:
                        self._reply(q, {"refused": "fault injection is not available on this FrED", "id": req_id})
                    else:
                        self.faults.request(msg["fault"], msg.get("max_s"), req_id, addr[0], lambda m, q=q: self._reply(q, m))
                    continue
                if not any(k in msg for k in ("set", "phase", "stop", "status", "permit", "loops")):
                    continue
                if self.control is None:
                    self._reply(q, {"refused": "remote control is not available on this FrED", "id": req_id})
                    continue
                try:
                    if "stop" in msg:
                        self.control.stop(req_id, addr[0], lambda m, q=q: self._reply(q, m))
                    elif "status" in msg:
                        self.control.status(req_id, addr[0], lambda m, q=q: self._reply(q, m))
                    elif "permit" in msg:
                        self.control.permit(msg["permit"], req_id, addr[0], lambda m, q=q: self._reply(q, m))
                    elif "loops" in msg:
                        self.control.loops(msg["loops"], msg.get("max_s"), req_id, addr[0],
                                           lambda m, q=q: self._reply(q, m))
                    elif "phase" in msg:
                        self.control.phase(msg["phase"], msg.get("note"), req_id, addr[0], lambda m, q=q: self._reply(q, m))
                    else:
                        self.control.submit(msg["set"], req_id, addr[0], lambda m, q=q: self._reply(q, m))
                except Exception as exc:
                    self._reply(q, {"refused": "error: %s" % exc, "id": req_id})

    def _serve_client(self, conn, addr, q):
        threading.Thread(target=self._read_client, args=(conn, addr, q), daemon=True).start()
        try:
            conn.sendall(self._hello().encode("utf-8"))
            while self.running:
                try:
                    line = q.get(timeout=0.05)
                    conn.sendall(line.encode("utf-8"))
                except queue.Empty:
                    pass
                with self.lock:
                    frames = self.frame_slot.pop(conn, None)
                for frame in (frames or {}).values():
                    conn.sendall(frame)
        except Exception:
            pass
        finally:
            with self.lock:
                self.clients = [(c, qq) for c, qq in self.clients if c is not conn]
                self.video.discard(conn)
                self.frame_slot.pop(conn, None)
            try:
                conn.close()
            except Exception:
                pass
            print("[twin_link] %s:%s disconnected" % addr)
            if self.faults is not None:
                self.faults.client_gone()     # an injected fault never outlives the twin that asked for it

    def _accept(self):
        while self.running:
            try:
                conn, addr = self.server.accept()
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            q = queue.Queue(maxsize=QUEUE_ROWS)
            with self.lock:
                self.clients.append((conn, q))
            print("[twin_link] digital twin connected from %s:%s" % addr)
            threading.Thread(target=self._serve_client, args=(conn, addr, q), daemon=True).start()

    def start(self):
        try:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server.bind(("0.0.0.0", self.port))
            self.server.listen(4)
        except Exception as exc:
            print("[twin_link] not started (port %d): %s" % (self.port, exc))
            return None
        self.running = True
        threading.Thread(target=self._accept, daemon=True).start()
        print("[twin_link] waiting for the digital twin on port %d (this Pi: %s)" % (self.port, _local_ip()))
        return self

    def stop(self):
        self.running = False
        try:
            self.server.close()
        except Exception:
            pass
        with self.lock:
            for conn, _ in self.clients:
                try:
                    conn.close()
                except Exception:
                    pass
            self.clients = []
        print("[twin_link] %d rows streamed" % self.sent)


def _local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))     # no packet is sent: only picks the interface of the default route
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "unknown ip"
