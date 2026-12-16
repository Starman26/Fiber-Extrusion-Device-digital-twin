"""Shadow twin of the real FrED: runs the twin next to the machine, one device row at a time.

    dtm shadow --host 192.168.1.50                 rows from the Pi (twin_link.py, port 5555); in a dtm project
    dtm shadow --replay <session.csv> --speed 10   replay a recorded session
    dtm shadow --saiph fred3-lab-1                 rows of a FrED on another bridge, through your ORION account
                                                   (twin/saiph.py; `orion login` first; control as ORION actions)
    ... --save outputs/shadow_<stamp>.csv          also write output rows to CSV
    python -m twin.shadow ...                      the same, from this package; apps/scripts/shadow_twin.py in the app

Column names of the device rows come from twin/contract.json (twin/contract.py).

Twin columns (twin/sync.py ShadowTwin; --measure picks camera or IG-028, the other goes to residual_extra_mm):
    <column>_twin   free twin, inputs only      residual_mm = measured - free twin
    <column>_sync   synced to the measurement   k_sync = level correction, innovation_mm = measured - synced
    heater_K2_sync, motor_K_sync   plant gains learned from the thermistor and the encoder (Luenberger observers,
                    twin/observers/plant.py); innovation_temperature_C, innovation_rpm = real - synced
Diameter is predicted only in phase extrusion_ok (fiber_ok).

JSON lines protocol (same as live_twin.py):
  stdout  {"ok": true, "source": ..., "groups": {...}, "machine": ..., "live": true}
          {"camera": true|false, "cam": cam}                      frames of that camera arrive, or none for CAMERA_IDLE_S
          {"frame": {"cam": cam, "t": t_s, "n": n, "w": w, "h": h, "jpeg": base64}}   newest frame of a camera, up to VIEW_FPS
          {"clip": {"fault_id", "kind", "folder", "frames", "video", "webcam_frames", "webcam_video", "rows"}}   a fault's clip
          cam: "microscope" (the measuring camera; frames without cam are its) or "webcam" (the overview webcam)
          {"session": stamp, "meta": {...}}
          {"t": t_s, "row": {device + twin columns}, "label": ...}   one per device row (10 Hz)
          {"applied": {...}, "t": t_s}
          {"warning": "..."}
          {"actuate_sent": {...}, "id": n} | {"actuated": {...}, "id": n} | {"refused": "...", "id": n}
          {"phase_ack": ..., "note": ...} | {"fiber_lost": t, "after_s": s} | {"fiber_back": t}
          {"faults": [...]} | {"fault_ack": ..., "id": n}
          {"end": true, "rows": n}
  stdin   {"cmd": "stop"}   (or stdin closed; ignored with --no-stdin)
          {"cmd": "actuate", "set": {"target_temperature_C": 100, ...}}   --host (twin_control.py on the Pi) or --saiph (set_setpoints)
          {"cmd": "phase", "phase": "extrusion_ok|fiber_broke|insufficient_material|other|waiting", "note": "..."}
          {"cmd": "fault", "kind": <twin/faults/catalog.py>, "twin": true, "physical": false, "duration_s": 90}
          {"cmd": "fault_cancel", "fault_id": n}
          {"cmd": "fault_now", "fault_id": n}   (a queued fault skips its random wait; it goes next if another one is active)

Camera (--host: {"video": true} to the Pi; --saiph: binary frames of the fred3 plugin >= 0.5.0): the last
twin/video.py BUFFER_S seconds of frames stay in memory and nothing is written, except for faults: from PRE_S before
a fault starts to POST_S after it ends, its clip goes to <clips>/fault_<id>_<kind>/ (frames, frames.csv, video.mp4,
rows.csv with the machine, twin and IG columns, fault.json). <clips> is --clips, else failures/ next to --save.

Queued faults start 10-20 s after queueing (or after the previous one ends) and last 2-4 min unless
"duration_s" is given.
Override with TWIN_FAULT_START_S / TWIN_FAULT_LAST_S ("lo,hi" in s).
Rows get "fault" (what happened), "fault_twin" (what the twin played) and "fault_id".
"""
import argparse
import base64
import collections
import csv
import json
import math
import os
import socket
import sys
import threading
import time

from twin.contract import CONTRACT
from twin.faults.catalog import FAULTS
from twin.sync import DiameterObserver, ShadowTwin
from twin.versioning import current as twin_version
from twin import video as videolib

__all__ = ["main", "csv_rows", "tcp_rows"]

TWIN_GROUP = ["fiber_diameter_mm_twin", "temperature_filtered_C_twin", "spooler_rpm_twin", "heater_duty_pct_twin",
              "spooler_duty_pct_twin", "flow_rate_mm3_s_twin", "take_up_speed_mm_s_twin"]
SYNC_GROUP = ["fiber_diameter_mm_sync", "k_sync", "innovation_mm", "residual_mm", "residual_extra_mm", "fiber_ok",
              "temperature_filtered_C_sync", "spooler_rpm_sync",
              "heater_K2_sync", "innovation_temperature_C", "heater_K2_learning",
              "motor_K_sync", "innovation_rpm", "motor_K_learning"]
# diameter source -> (column the synced twin follows, the other one reported as residual_extra_mm)
MEASURE = {name: (column, next((c for n, c in CONTRACT.diameter_sources.items() if n != name), None))
           for name, column in CONTRACT.diameter_sources.items()}

stop_flag = threading.Event()
emit_lock = threading.Lock()
link = {"sock": None, "lock": threading.Lock(), "seq": 0}   # Pi connection
remote = {"device": None}   # --saiph: control goes through ORION actions of that device (twin/saiph.py)
REMOTE_FAULT_MAX_S = 300.0  # the fred3 plugin caps inject_fault's max_s here
VIEW_FPS = 5.0              # camera frames per second sent on stdout (the app's Webcam view)
CAMERA_IDLE_S = 5.0         # no frame for this long: the camera is reported as not connected
ROWS_KEPT = 12000           # output rows kept for the clips (20 min at 10 Hz)


class Camera:
    """Frames of the machine's cameras (microscope, webcam): the Webcam stream on stdout, one buffer per camera and the
    fault clips (the microscope's frames in the clip folder, the webcam's in its webcam/ subfolder)."""

    def __init__(self):
        self.buffers = {"microscope": videolib.FrameBuffer()}
        self.rows = collections.deque(maxlen=ROWS_KEPT)
        self.on = {}
        self.last_wall = {}
        self.last_view = {}
        self.started = time.monotonic()
        self.clips = None          # folder of the fault clips (--clips, or failures/ next to --save)
        self.session = None
        self.source = None
        self.writing = []

    @property
    def buffer(self):
        return self.buffers["microscope"]

    def frame(self, meta, jpeg):
        cam = str(meta.get("cam") or "microscope")
        if cam not in self.buffers:
            self.buffers[cam] = videolib.FrameBuffer()
            held = self.buffer.held_from
            if held is not None:
                self.buffers[cam].hold(held)
        self.buffers[cam].add(meta, jpeg)
        now = time.monotonic()
        self.last_wall[cam] = now
        if self.on.get(cam) is not True:
            self.on[cam] = True
            emit({"camera": True, "cam": cam})
        if now - self.last_view.get(cam, 0.0) >= 1.0 / VIEW_FPS:
            self.last_view[cam] = now
            emit({"frame": {"cam": cam, "t": meta.get("t_s"), "n": meta.get("n"), "w": meta.get("w"), "h": meta.get("h"),
                            "jpeg": base64.b64encode(jpeg).decode("ascii")}})

    def row(self, t, merged):
        self.rows.append((t, merged))
        now = time.monotonic()
        for cam in self.buffers:
            idle = now - self.last_wall.get(cam, self.started)
            if self.on.get(cam) is not False and idle > CAMERA_IDLE_S:
                self.on[cam] = False
                emit({"camera": False, "cam": cam})
        self.clip_tick(t)

    def clip_tick(self, t, final=False):
        """Holds the frames of an open fault and writes its clip POST_S after it ends (or now, when final)."""
        with state.lock:
            items = [i for i in state.queue if i.get("start_t") is not None and i["status"] in ("active", "done")
                     and not i.get("clip")]
            due = [i for i in items if final or (i["status"] == "done" and t >= i["end_t"] + videolib.POST_S)]
            for item in due:
                item["clip"] = "writing"
            open_from = [i["start_t"] - videolib.PRE_S for i in items if i not in due]
        for buf in list(self.buffers.values()):
            if open_from:
                buf.hold(min(open_from))
        for item in due:
            self.write(dict(item), t)
        if not open_from:
            for buf in list(self.buffers.values()):
                buf.release()

    def write(self, item, t_now):
        if self.clips is None:
            return
        t0 = item["start_t"] - videolib.PRE_S
        t1 = min(t_now, (item["end_t"] if item["end_t"] is not None else t_now) + videolib.POST_S)
        frames = self.buffer.between(t0, t1)
        webcam = self.buffers["webcam"].between(t0, t1) if "webcam" in self.buffers else []
        rows = [r for tt, r in list(self.rows) if t0 <= tt <= t1]
        folder = os.path.join(self.clips, "fault_%02d_%s" % (item["id"], item["kind"]))

        def run():
            try:
                os.makedirs(folder, exist_ok=True)
                out = videolib.write_clip(frames, folder) if frames else {"frames": 0, "seconds": 0.0, "video": None}
                web = (videolib.write_clip(webcam, os.path.join(folder, "webcam")) if webcam
                       else {"frames": 0, "seconds": 0.0, "video": None})
                web_video = "webcam/" + web["video"] if web["video"] else None
                columns = list(dict.fromkeys(k for r in rows for k in r))
                with open(os.path.join(folder, "rows.csv"), "w", newline="", encoding="utf-8") as fh:
                    writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(rows)
                ig = any(r.get("ig_mm_latest") not in (None, "") for r in rows)
                info = {"fault_id": item["id"], "kind": item["kind"], "label": item.get("label"), "group": item.get("group"),
                        "twin": item.get("twin"), "physical": item.get("physical"), "note": item.get("note"),
                        "start_t": item["start_t"], "end_t": item["end_t"], "window": [round(t0, 3), round(t1, 3)],
                        "pre_s": videolib.PRE_S, "post_s": videolib.POST_S, "session": self.session, "source": self.source,
                        "camera_frames": out["frames"], "video": out["video"], "webcam_frames": web["frames"],
                        "webcam_video": web_video, "rows": len(rows), "ig": ig,
                        "written": time.strftime("%Y-%m-%dT%H:%M:%S")}
                with open(os.path.join(folder, "fault.json"), "w", encoding="utf-8") as fh:
                    json.dump(info, fh, indent=1, default=str)
                emit({"clip": {"fault_id": item["id"], "kind": item["kind"], "folder": folder, "frames": out["frames"],
                               "video": out["video"], "webcam_frames": web["frames"], "webcam_video": web_video,
                               "rows": len(rows)}})
            except Exception as exc:  # noqa: BLE001
                emit({"warning": "the clip of fault %s could not be written: %s" % (item["kind"], exc)})

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.writing.append(thread)

    def finish(self, t):
        self.clip_tick(t, final=True)
        for thread in self.writing:
            thread.join(timeout=60)


camera = None


def connected():
    """True when requests can reach the FrED: the Pi socket, or ORION with --saiph."""
    return link["sock"] is not None or remote["device"] is not None


def remote_action(action, params, done):
    """Runs one ORION action of the followed FrED in the background; done(ok, data or error text)."""
    def run():
        from twin.saiph import device_action
        try:
            done(True, device_action(remote["device"], action, params))
        except Exception as exc:  # noqa: BLE001
            done(False, str(exc))
    threading.Thread(target=run, daemon=True).start()


def remote_request(req):
    """send_pi over ORION: faults become inject_fault / clear_fault; pings are the bridge's job."""
    with link["lock"]:
        link["seq"] += 1
        rid = link["seq"]
    if "fault" not in req:
        return rid
    name = req["fault"]

    def done(ok, out):
        if name and not pi_answer(rid, ok, "" if ok else out):
            emit({"fault_ack": name, "id": rid} if ok else {"refused": out, "id": rid})
        if not name and not ok:
            emit({"warning": "could not clear the fault on the FrED: %s" % out})
    if name:
        max_s = min(float(req.get("max_s") or 60.0), REMOTE_FAULT_MAX_S)
        if max_s < float(req.get("max_s") or 0.0):
            emit({"warning": "over MCP the FrED plays a fault for at most %.0f s; the twin keeps it longer" % max_s})
        remote_action("inject_fault", {"fault": name, "max_s": max_s}, done)
    else:
        remote_action("clear_fault", {}, done)
    return rid
def _span(name, default):
    """Reads an "a,b" span in seconds from the environment."""
    try:
        lo, hi = (float(x) for x in os.environ[name].split(","))
        return lo, hi
    except (KeyError, ValueError):
        return default


FAULT_START_S = _span("TWIN_FAULT_START_S", (10.0, 20.0))    # start delay range
FAULT_LAST_S = _span("TWIN_FAULT_LAST_S", (120.0, 240.0))    # duration range
EXTRA_COLUMNS = [CONTRACT.phase_column, CONTRACT.fault_column, CONTRACT.fault_twin, CONTRACT.fault_id]

# Automatic fiber phase from camera / IG presence.
PHASE_OK = CONTRACT.phase_ok
BREAK_PHASES = CONTRACT.phase_broken
NO_FIBER_S = float(os.environ.get("TWIN_NO_FIBER_S", 3.0))   # s without measurement before fiber_broke
BACK_S = float(os.environ.get("TWIN_FIBER_BACK_S", 3.0))     # s with measurement before extrusion_ok


class AppState:
    """Fiber phase and fault queue shared by the stdin thread and the row loop."""

    def __init__(self):
        self.lock = threading.Lock()
        self.phase = None          # local phase when the Pi rows have no "phase" column
        self.pi_phase = False      # Pi rows have a "phase" column
        self.queue = []            # fault items
        self.seq = 0
        self.last_t = None
        self.last_end = None
        self.pending = None        # (phase, t) sent to the Pi, not yet in its rows
        self.last_row_t = 0.0


state = AppState()


def send_pi(req):
    """Sends a request to the Pi. Returns the request id, or None if not connected."""
    if remote["device"] is not None:
        return remote_request(req)
    with link["lock"]:
        sock = link["sock"]
        if sock is None:
            return None
        link["seq"] += 1
        req.setdefault("id", link["seq"])
        try:
            sock.sendall((json.dumps(req) + "\n").encode("utf-8"))
            return req["id"]
        except OSError:
            return None


def pi_answer(req_id, ok, text=""):
    """Handles the Pi answer to a fault request. A refused fault is played in the twin only."""
    with state.lock:
        item = next((i for i in state.queue if i.get("pi_req") == req_id), None)
        if item is None:
            return False
        if ok:
            item["pi"] = "playing"
        else:
            item["physical"], item["pi"] = False, "refused"
            item["twin"] = True
            item["note"] = "refused by the FrED: %s (played in the twin only)" % text
    report_faults()
    return True


def report_faults():
    with state.lock:
        items = [{k: v for k, v in item.items()   # hide random times until started
                  if item["status"] != "queued" or k == "duration_s" and item.get("fixed") or k not in ("start_t", "duration_s")}
                 for item in state.queue]
    emit({"faults": items})


FAULT_MAX_S = 3600.0


def queue_fault(kind, twin=True, physical=False, duration_s=None):
    if kind not in FAULTS:
        emit({"refused": "unknown fault %s" % kind})
        return
    if duration_s is not None:
        try:
            duration_s = float(duration_s)
        except (TypeError, ValueError):
            duration_s = float("nan")
        if not (0 < duration_s <= FAULT_MAX_S):
            emit({"refused": "fault duration must be between 0 and %.0f s" % FAULT_MAX_S})
            return
    note = ""
    if physical and not FAULTS[kind]["physical"]:
        physical, note = False, "twin only: this fault cannot be reproduced on the machine"
    if physical and not connected():
        physical, note = False, "twin only: not connected to the FrED"
    if not twin and not physical:
        twin, note = True, (note + "; " if note else "") + "played in the twin"
    with state.lock:
        state.seq += 1
        state.queue.append({"id": state.seq, "kind": kind, "label": FAULTS[kind]["label"], "group": FAULTS[kind]["group"],
                            "twin": bool(twin), "physical": bool(physical), "status": "queued", "sent_t": state.last_t,
                            "start_t": None, "end_t": None, "note": note,
                            "duration_s": duration_s, "fixed": duration_s is not None, "now": False})
    report_faults()


def cancel_fault(fid):
    with state.lock:
        for item in state.queue:
            if item["id"] == fid and item["status"] in ("queued", "active"):
                if item["status"] == "active":
                    item["end_t"] = state.last_t
                else:
                    item["status"] = "cancelled"
    report_faults()


def start_fault_now(fid):
    """A queued fault skips its random wait: it starts at the next tick, or right after the active one ends."""
    with state.lock:
        for item in state.queue:
            if item["id"] == fid and item["status"] == "queued":
                item["now"] = True
        for item in state.queue:   # the others wait again after it ends
            if item["status"] == "queued" and not item.get("now"):
                item["start_t"] = None
    report_faults()


def fault_tick(t):
    """Starts and ends queued faults at device time t. Returns the active fault or None."""
    import random
    changed = False
    with state.lock:
        state.last_t = t
        active = next((i for i in state.queue if i["status"] == "active"), None)
        if active is not None and active["end_t"] is not None and t >= active["end_t"]:
            active["status"], active["end_t"] = "done", t
            state.last_end = t
            if active["physical"]:
                send_pi({"fault": ""})
            active, changed = None, True
        if active is None:
            queued = [i for i in state.queue if i["status"] == "queued"]
            nxt = next((i for i in queued if i.get("now")), queued[0] if queued else None)
            if nxt is not None:
                if nxt.get("now"):
                    nxt["start_t"] = t
                elif nxt["start_t"] is None:
                    base = max(x for x in (nxt["sent_t"], state.last_end, t) if x is not None)
                    nxt["start_t"] = base + random.uniform(*FAULT_START_S)
                if nxt.get("duration_s") is None:
                    nxt["duration_s"] = random.uniform(*FAULT_LAST_S)
                if t >= nxt["start_t"]:
                    nxt["status"], nxt["start_t"] = "active", t
                    nxt["end_t"] = t + nxt["duration_s"]
                    if nxt["physical"]:
                        nxt["pi_req"] = send_pi({"fault": nxt["kind"], "max_s": nxt["duration_s"] + 15.0})
                        if nxt["pi_req"] is None:
                            nxt["physical"], nxt["twin"] = False, True
                            nxt["note"] = "twin only: the FrED could not be reached"
                    active, changed = nxt, True
    if changed:
        report_faults()
    return active


def ping_loop():
    """Heartbeat. The Pi clears an injected fault if the pings stop."""
    while not stop_flag.wait(2.0):
        send_pi({"ping": 1})


def emit(obj):
    line = json.dumps(obj, allow_nan=False, default=str) + "\n"
    with emit_lock:
        sys.stdout.write(line)
        sys.stdout.flush()


def clean(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return round(v, 5) if isinstance(v, float) else v


def actuate(values, kind="set", note=None):
    """Sends {"set": values} or {"phase": values, "note": note} to the Pi (or as ORION actions with --saiph)."""
    if remote["device"] is not None:
        actuate_remote(values, kind, note)
        return
    with link["lock"]:
        sock = link["sock"]
        if sock is None:
            emit({"refused": "not connected to a FrED (control works only with the Pi, not with a replayed CSV)"})
            return
        link["seq"] += 1
        req = {kind: values, "id": link["seq"]}
        if kind == "phase":
            req["note"] = note or ""
        else:
            emit({"actuate_sent": values, "id": req["id"]})   # emit before sending, the ack can arrive first
        try:
            sock.sendall((json.dumps(req) + "\n").encode("utf-8"))
        except OSError as exc:
            emit({"refused": "could not send to the FrED: %s" % exc, "id": req["id"]})


def actuate_remote(values, kind, note):
    """actuate() over ORION: set_setpoints / set_phase of the fred3 plugin, answered like the Pi does."""
    with link["lock"]:
        link["seq"] += 1
        rid = link["seq"]

    def done(ok, out):
        if not ok:
            emit({"refused": out, "id": rid})
        elif kind == "phase":
            emit({"phase_ack": out.get("phase", values), "note": out.get("note", note or ""), "id": rid})
        else:
            emit({"actuated": out.get("applied", values), "id": rid})
            for text in out.get("warnings") or []:
                emit({"warning": text})
    if kind == "phase":
        remote_action("set_phase", {"phase": values, "note": note or ""}, done)
    else:
        emit({"actuate_sent": values, "id": rid})
        remote_action("set_setpoints", dict(values), done)


def mark_phase(phase, note=""):
    """Marks the fiber phase on the Pi if it records phases, else locally."""
    if state.pi_phase and connected():
        actuate(phase, kind="phase", note=note)
        with state.lock:
            state.pending = (phase, state.last_row_t)
    else:
        with state.lock:
            state.phase = phase
        emit({"phase_ack": phase, "note": note or "", "local": True})


def measuring(row):
    """True if the camera or the IG sees a fiber."""
    d, ig = row.get(CONTRACT.diameter_sources.get("camera")), row.get(CONTRACT.diameter_sources.get("ig"))
    return (isinstance(d, (int, float)) and d > 0.05) or (isinstance(ig, (int, float)) and ig > 0.1)


def fiber_watch(row, t):
    """Sets fiber_broke after NO_FIBER_S without measurement, extrusion_ok after BACK_S with one (from a break phase, or
    from a session where no phase was marked yet). Updates row["phase"]. Other phases (waiting) are left to the user."""
    w = watch
    phase = row.get("phase")
    if phase != w["phase"]:
        w["phase"], w["since"] = phase, t
    m = measuring(row)
    if m:
        w["seen"] = t
    else:
        w["missing"] = t
    if w["sent"] is not None and t - w["sent"] < 5.0:
        return
    if phase == PHASE_OK and not m:
        gone_s = t - max(w["seen"] if w["seen"] is not None else w["since"], w["since"])
        if gone_s >= NO_FIBER_S:
            w["sent"] = t
            mark_phase("fiber_broke", "auto: no fiber measured for %.0f s" % gone_s)
            emit({"fiber_lost": t, "after_s": round(gone_s, 1)})
            row["phase"] = "fiber_broke"
    elif (phase in BREAK_PHASES or phase == "") and m:
        back_s = t - max(w["missing"] if w["missing"] is not None else w["since"], w["since"])
        if back_s >= BACK_S:
            w["sent"] = t
            mark_phase(PHASE_OK, "continue after %s (auto)" % phase if phase else "auto: fiber measured for %.0f s" % back_s)
            emit({"fiber_back": t})
            row["phase"] = PHASE_OK


watch = {"phase": None, "since": 0.0, "seen": None, "missing": None, "sent": None}


def watch_stdin():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("cmd") == "stop":
            break
        if msg.get("cmd") == "actuate" and isinstance(msg.get("set"), dict):
            actuate(msg["set"])
        if msg.get("cmd") == "phase" and isinstance(msg.get("phase"), str):
            mark_phase(msg["phase"], msg.get("note"))
        if msg.get("cmd") == "fault" and isinstance(msg.get("kind"), str):
            queue_fault(msg["kind"], twin=msg.get("twin", True), physical=bool(msg.get("physical")), duration_s=msg.get("duration_s"))
        if msg.get("cmd") == "fault_cancel":
            cancel_fault(msg.get("fault_id", msg.get("id")))
        if msg.get("cmd") == "fault_now":
            start_fault_now(msg.get("fault_id", msg.get("id")))
    stop_flag.set()


# Sources yield ("meta", dict) and ("row", dict).
STALE_S = float(os.environ.get("TWIN_STALE_S", 6.0))   # s without any byte from the Pi before reconnecting


def tcp_rows(host, port, retry_s=3.0):
    """Rows from the Pi over TCP. Reconnects until stopped."""
    while not stop_flag.is_set():
        try:
            sock = socket.create_connection((host, port), timeout=5.0)
            sock.settimeout(2.0)
            with link["lock"]:
                link["sock"] = sock
            send_pi({"video": True})            # camera frames while its feed runs (apps/fred3 frame_stream.py)
        except OSError as exc:
            emit({"warning": "cannot reach the FrED at %s:%d (%s), retrying" % (host, port, exc)})
            stop_flag.wait(retry_s)
            continue
        buf = b""
        last_data = time.monotonic()
        stale = False
        try:
            while not stop_flag.is_set():
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    # The Pi sends 10 rows/s: silence means the link died without a FIN (Wi-Fi/Tailscale drop, Pi hung)
                    if time.monotonic() - last_data > STALE_S:
                        emit({"warning": "no data from the FrED for %.0f s, reconnecting" % STALE_S})
                        stale = True
                        break
                    continue
                if not chunk:
                    break
                last_data = time.monotonic()
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if "meta" in msg:
                        yield "meta", msg
                    elif "row" in msg:
                        yield "row", msg["row"]
                    elif isinstance(msg.get("frame"), dict):
                        frame = msg["frame"]
                        try:
                            jpeg = base64.b64decode(str(frame.get("jpeg") or ""), validate=True)
                        except ValueError:
                            continue
                        yield "frame", ({k: frame.get(k) for k in ("cam", "n", "t_s", "t_epoch", "w", "h")}, jpeg)
                    elif "video_ack" in msg:
                        continue
                    elif "ack" in msg:
                        emit({"actuated": msg["ack"], "id": msg.get("id")})
                    elif "phase_ack" in msg:
                        emit({"phase_ack": msg["phase_ack"], "note": msg.get("note"), "id": msg.get("id")})
                    elif "fault_ack" in msg:
                        if msg["fault_ack"]:
                            pi_answer(msg.get("id"), True)
                        emit({"fault_ack": msg["fault_ack"], "id": msg.get("id")})
                    elif "refused" in msg:
                        if not pi_answer(msg.get("id"), False, msg["refused"]):
                            emit({"refused": msg["refused"], "id": msg.get("id")})
        except OSError as exc:
            emit({"warning": "connection lost: %s" % exc})
        finally:
            with link["lock"]:
                link["sock"] = None
            sock.close()
        if not stop_flag.is_set():
            if not stale:
                emit({"warning": "the FrED closed the stream, waiting for the next session"})
            stop_flag.wait(retry_s)


def csv_rows(path, speed):
    """Rows from a session CSV at `speed` x real time (0 = no delay)."""
    meta = {}
    meta_path = path[:-4] + ".meta.json"
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
    yield "meta", {"meta": meta, "stamp": os.path.basename(path)[8:-4]}
    start_wall, start_t = time.monotonic(), None
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if stop_flag.is_set():
                return
            try:
                t = float(row["t_s"])
            except (KeyError, TypeError, ValueError):
                continue
            if start_t is None:
                start_t = t
            if speed > 0:
                delay = (t - start_t) / speed - (time.monotonic() - start_wall)
                if delay > 0:
                    time.sleep(delay)
            yield "row", row


def typed(row):
    out = {}
    for k, v in row.items():
        if isinstance(v, str):
            try:
                v = float(v) if v != "" else None
            except ValueError:
                pass
        out[k] = clean(v)
    return out


def machine_for(forced, meta):
    """--machine if given, else the session meta (the FrED 3.0 GUI of apps/fred3 writes twin_machine "fred3"), else the MIT loops."""
    if forced:
        return forced
    m = (meta or {}).get(CONTRACT.meta_machine)
    return m if m in CONTRACT.machines else "mit"


def _reset():
    """Fresh module state, so main() can run more than once in one process (tests, dtm)."""
    stop_flag.clear()
    with link["lock"]:
        link["sock"], link["seq"] = None, 0
    state.__init__()
    watch.update({"phase": None, "since": 0.0, "seen": None, "missing": None, "sent": None})


def main(argv=None) -> int:
    _reset()
    ap = argparse.ArgumentParser(prog="dtm shadow", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--host", help="IP of the FrED's Raspberry Pi")
    src.add_argument("--replay", help="a session_<stamp>.csv to play as if live")
    src.add_argument("--saiph", metavar="DEVICE_ID",
                     help="rows of a FrED on another bridge, through your ORION account (twin/saiph.py)")
    ap.add_argument("--port", type=int, default=5555)
    ap.add_argument("--rate-hz", type=float, default=10.0, help="--saiph: rows per second asked for (max 10)")
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed (0 = as fast as possible)")
    ap.add_argument("--machine", choices=tuple(CONTRACT.machines), default=None,
                    help="control loops of the twin; default: the session meta (twin_machine, written by apps/fred3) or mit")
    ap.add_argument("--measure", choices=sorted(MEASURE), default=CONTRACT.diameter_default,
                    help="diameter the synced twin follows (default camera; the other one is reported as extra)")
    ap.add_argument("--ig-lag-s", type=float, default=0.0, help="delay of the measurement relative to the twin's fiber diameter")
    ap.add_argument("--tau-fast", type=float, default=3.0, help="observer: diameter correction time constant (s)")
    ap.add_argument("--tau-slow", type=float, default=120.0, help="observer: level (k_sync) learning time constant (s)")
    ap.add_argument("--observers", default="heater,motor,diameter",
                    help="observers of the synced twin (twin/graph.py): heater (T, K2), motor (rpm, K), diameter (d, k_sync)")
    ap.add_argument("--follow", choices=("auto", "on", "off", "heater", "motor"), default="auto",
                    help="actuators of the synced plant that run on the measured duty (needed to learn K2 / K); "
                         "auto: heater on the MIT machine, none on the others")
    ap.add_argument("--save", help="write every output row to this CSV")
    ap.add_argument("--clips", help="folder of the fault clips (default: failures/ next to --save; none without either)")
    ap.add_argument("--no-stdin", action="store_true", help="do not watch stdin for stop (terminal use, tests); Ctrl+C stops")
    args = ap.parse_args(argv)

    if not args.no_stdin:
        threading.Thread(target=watch_stdin, daemon=True).start()
    if args.host:
        threading.Thread(target=ping_loop, daemon=True).start()
    if args.host:
        source = tcp_rows(args.host, args.port)
    elif args.saiph:
        from twin.saiph import saiph_rows
        remote["device"] = args.saiph
        source = saiph_rows(args.saiph, args.rate_hz, stop=stop_flag, warn=lambda text: emit({"warning": text}))
    else:
        source = csv_rows(args.replay, args.speed)
    measured, extra = MEASURE[args.measure]
    observers = tuple(name for name in args.observers.split(",") if name)
    follow = {"auto": None, "on": True, "off": False, "heater": ("heater_pwm",), "motor": ("motor_pwm",)}[args.follow]
    groups = {g: list(cols) for g, cols in CONTRACT.groups.items()}
    groups["twin"] = TWIN_GROUP
    groups["sync"] = SYNC_GROUP
    source_name = ("%s:%d" % (args.host, args.port)) if args.host else ("saiph:%s" % args.saiph if args.saiph else args.replay)
    emit({"ok": True, "source": source_name, "groups": groups,
          "machine": args.machine or "auto", "live": True})

    global camera
    camera = Camera()
    camera.source = source_name
    camera.clips = args.clips or (os.path.join(os.path.dirname(os.path.abspath(args.save)), "failures") if args.save else None)
    shadow, stamp, n, saver, fh = None, None, 0, None, None
    # model version of this run (twin/versions.json): a constant column of the saved CSV
    version = "v" + twin_version()["version"] if args.save else None
    try:
        for kind, msg in source:
            if kind == "frame":
                camera.frame(*msg)
                continue
            if kind == "meta":
                if msg.get("stamp") != stamp:   # new session, reset the twin
                    stamp = msg.get("stamp")
                    camera.session = stamp
                    machine = machine_for(args.machine, msg.get("meta", {}))
                    shadow = ShadowTwin(machine=machine, ig_lag_s=args.ig_lag_s, measured_column=measured,
                                        extra_column=extra, observers=observers, follow=follow,
                                        observer=DiameterObserver(tau_fast=args.tau_fast, tau_slow=args.tau_slow))
                    emit({"session": stamp, "meta": msg.get("meta", {}), "machine": machine})
                continue
            if shadow is None:
                shadow = ShadowTwin(machine=args.machine or "mit", ig_lag_s=args.ig_lag_s, measured_column=measured, extra_column=extra,
                                    observers=observers, follow=follow,
                                    observer=DiameterObserver(tau_fast=args.tau_fast, tau_slow=args.tau_slow))
            row = typed(msg)
            if row.get("event"):
                continue                        # event rows repeat the last sample
            # fiber phase: Pi column if present, else local
            t_row = row.get("t_s") or 0.0
            state.last_row_t = t_row
            if CONTRACT.phase_column in row:
                state.pi_phase = True
            if state.phase is not None and (not connected() or CONTRACT.phase_column not in row):
                row[CONTRACT.phase_column] = state.phase
            # no phase column and no phase marked locally: the row keeps no phase and twin/sync.py does not gate the
            # diameter (a session recorded before the phase existed replays whole)
            pending = state.pending
            if pending is not None:
                if row.get(CONTRACT.phase_column) == pending[0] or t_row - pending[1] > 5.0:
                    state.pending = None
                else:
                    row["phase"] = pending[0]
            fiber_watch(row, t_row)
            # "fault" = what happened, "fault_twin" = what the twin played
            active = fault_tick(row.get("t_s") or 0.0)
            pi_fault = row.get("fault") if "fault" in msg else None
            row["fault"] = pi_fault or (active["kind"] if active else None)
            row["fault_twin"] = active["kind"] if active and active["twin"] else None
            row["fault_id"] = active["id"] if active else None
            out = shadow.advance(row)
            changes = out.pop("changes", None)
            if changes:
                emit({"applied": changes, "t": row.get("t_s")})
            merged = {**row, **{k: clean(v) for k, v in out.items()}}
            label = " · ".join(str(x) for x in (row.get("label"), row.get("phase"), row.get("fault")) if x)
            emit({"t": row.get("t_s"), "row": merged, "label": label})
            camera.row(row.get("t_s") or 0.0, merged)
            n += 1
            if args.save:
                if saver is None:
                    os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
                    fh = open(args.save, "w", newline="", encoding="utf-8")
                    saver = csv.DictWriter(fh, fieldnames=list(merged) + [c for c in TWIN_GROUP + SYNC_GROUP + EXTRA_COLUMNS
                                                                           if c not in merged] + ["twin_version", "twin_run"],
                                           extrasaction="ignore")
                    saver.writeheader()
                saver.writerow({**merged, "twin_version": version, "twin_run": "shadow"})
            if stop_flag.is_set():
                break
    except KeyboardInterrupt:
        pass
    finally:
        if fh:
            fh.close()
        camera.finish(state.last_t or 0.0)
    emit({"end": True, "rows": n})
    return 0


if __name__ == "__main__":
    sys.exit(main())
