"""Shadow twin of the real FrED: runs the twin next to the machine, one device row at a time.

    python apps/scripts/shadow_twin.py --host 192.168.1.50                 rows from the Pi (twin_link.py, port 5555)
    python apps/scripts/shadow_twin.py --replay <session.csv> --speed 10   replay a recorded session
    ... --save outputs/shadow_<stamp>.csv                                  also write output rows to CSV

Twin columns (twin/sync.py ShadowTwin; --measure picks camera or IG-028, the other goes to residual_extra_mm):
    <column>_twin   free twin, inputs only      residual_mm = measured - free twin
    <column>_sync   synced to the measurement   k_sync = level correction, innovation_mm = measured - synced
Diameter is predicted only in phase extrusion_ok (fiber_ok).

JSON lines protocol (same as live_twin.py):
  stdout  {"ok": true, "source": ..., "groups": {...}, "machine": ..., "live": true}
          {"session": stamp, "meta": {...}}
          {"t": t_s, "row": {device + twin columns}, "label": ...}   one per device row (10 Hz)
          {"applied": {...}, "t": t_s}
          {"warning": "..."}
          {"actuate_sent": {...}, "id": n} | {"actuated": {...}, "id": n} | {"refused": "...", "id": n}
          {"phase_ack": ..., "note": ...} | {"fiber_lost": t, "after_s": s} | {"fiber_back": t}
          {"faults": [...]} | {"fault_ack": ..., "id": n}
          {"end": true, "rows": n}
  stdin   {"cmd": "stop"}   (or stdin closed; ignored with --no-stdin)
          {"cmd": "actuate", "set": {"target_temperature_C": 100, ...}}   --host only, needs twin_control.py enabled on the Pi
          {"cmd": "phase", "phase": "extrusion_ok|fiber_broke|insufficient_material|other|waiting", "note": "..."}
          {"cmd": "fault", "kind": <twin/faults/catalog.py>, "twin": true, "physical": false}
          {"cmd": "fault_cancel", "id": n}

Queued faults start 10-20 s after queueing (or after the previous one ends) and last 2-4 min.
Rows get "fault" (what happened), "fault_twin" (what the twin played) and "fault_id".
"""
import argparse
import csv
import json
import math
import os
import socket
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin.sync import ShadowTwin, DiameterObserver
from twin.faults.catalog import FAULTS
from apps.scripts.replay_json import GROUPS

TWIN_GROUP = ["fiber_diameter_mm_twin", "temperature_filtered_C_twin", "spooler_rpm_twin", "heater_duty_pct_twin",
              "spooler_duty_pct_twin", "flow_rate_mm3_s_twin", "take_up_speed_mm_s_twin"]
SYNC_GROUP = ["fiber_diameter_mm_sync", "k_sync", "innovation_mm", "residual_mm", "residual_extra_mm", "fiber_ok",
              "temperature_filtered_C_sync", "spooler_rpm_sync"]
MEASURE = {"camera": ("diameter_mm", "ig_mm_mean_window"), "ig": ("ig_mm_mean_window", "diameter_mm")}

stop_flag = threading.Event()
emit_lock = threading.Lock()
link = {"sock": None, "lock": threading.Lock(), "seq": 0}   # Pi connection
def _span(name, default):
    """Reads an "a,b" span in seconds from the environment."""
    try:
        lo, hi = (float(x) for x in os.environ[name].split(","))
        return lo, hi
    except (KeyError, ValueError):
        return default


FAULT_START_S = _span("TWIN_FAULT_START_S", (10.0, 20.0))    # start delay range
FAULT_LAST_S = _span("TWIN_FAULT_LAST_S", (120.0, 240.0))    # duration range
EXTRA_COLUMNS = ["phase", "fault", "fault_twin", "fault_id"]

# Automatic fiber phase from camera / IG presence.
PHASE_OK = "extrusion_ok"
BREAK_PHASES = ("fiber_broke", "insufficient_material", "other")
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
        items = [{k: v for k, v in item.items() if item["status"] != "queued" or k not in ("start_t", "duration_s")}   # hide random times until started
                 for item in state.queue]
    emit({"faults": items})


def queue_fault(kind, twin=True, physical=False):
    if kind not in FAULTS:
        emit({"refused": "unknown fault %s" % kind})
        return
    note = ""
    if physical and not FAULTS[kind]["physical"]:
        physical, note = False, "twin only: this fault cannot be reproduced on the machine"
    if physical and link["sock"] is None:
        physical, note = False, "twin only: not connected to the FrED"
    if not twin and not physical:
        twin, note = True, (note + "; " if note else "") + "played in the twin"
    with state.lock:
        state.seq += 1
        state.queue.append({"id": state.seq, "kind": kind, "label": FAULTS[kind]["label"], "group": FAULTS[kind]["group"],
                            "twin": bool(twin), "physical": bool(physical), "status": "queued", "sent_t": state.last_t,
                            "start_t": None, "end_t": None, "note": note})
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
            nxt = next((i for i in state.queue if i["status"] == "queued"), None)
            if nxt is not None:
                if nxt["start_t"] is None:
                    base = max(x for x in (nxt["sent_t"], state.last_end, t) if x is not None)
                    nxt["start_t"] = base + random.uniform(*FAULT_START_S)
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
    """Sends {"set": values} or {"phase": values, "note": note} to the Pi."""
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


def mark_phase(phase, note=""):
    """Marks the fiber phase on the Pi if it records phases, else locally."""
    if state.pi_phase and link["sock"] is not None:
        actuate(phase, kind="phase", note=note)
        with state.lock:
            state.pending = (phase, state.last_row_t)
    else:
        with state.lock:
            state.phase = phase
        emit({"phase_ack": phase, "note": note or "", "local": True})


def measuring(row):
    """True if the camera or the IG sees a fiber."""
    d, ig = row.get("diameter_mm"), row.get("ig_mm_mean_window")
    return (isinstance(d, (int, float)) and d > 0.05) or (isinstance(ig, (int, float)) and ig > 0.1)


def fiber_watch(row, t):
    """Sets fiber_broke after NO_FIBER_S without measurement, extrusion_ok after BACK_S with one. Updates row["phase"]."""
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
    elif phase in BREAK_PHASES and m:
        back_s = t - max(w["missing"] if w["missing"] is not None else w["since"], w["since"])
        if back_s >= BACK_S:
            w["sent"] = t
            mark_phase(PHASE_OK, "continue after %s (auto)" % phase)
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
            queue_fault(msg["kind"], twin=msg.get("twin", True), physical=bool(msg.get("physical")))
        if msg.get("cmd") == "fault_cancel":
            cancel_fault(msg.get("id"))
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--host", help="IP of the FrED's Raspberry Pi")
    src.add_argument("--replay", help="a session_<stamp>.csv to play as if live")
    ap.add_argument("--port", type=int, default=5555)
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed (0 = as fast as possible)")
    ap.add_argument("--machine", default="mit")
    ap.add_argument("--measure", choices=sorted(MEASURE), default="camera",
                    help="diameter the synced twin follows (default camera; the other one is reported as extra)")
    ap.add_argument("--ig-lag-s", type=float, default=0.0, help="delay of the measurement relative to the twin's fiber diameter")
    ap.add_argument("--tau-fast", type=float, default=3.0, help="observer: diameter correction time constant (s)")
    ap.add_argument("--tau-slow", type=float, default=120.0, help="observer: level (k_sync) learning time constant (s)")
    ap.add_argument("--save", help="write every output row to this CSV")
    ap.add_argument("--no-stdin", action="store_true", help="do not watch stdin for stop (terminal use, tests); Ctrl+C stops")
    args = ap.parse_args()

    if not args.no_stdin:
        threading.Thread(target=watch_stdin, daemon=True).start()
    if args.host:
        threading.Thread(target=ping_loop, daemon=True).start()
    source = tcp_rows(args.host, args.port) if args.host else csv_rows(args.replay, args.speed)
    measured, extra = MEASURE[args.measure]
    groups = {g: list(cols) for g, cols in GROUPS.items()}
    groups["twin"] = TWIN_GROUP
    groups["sync"] = SYNC_GROUP
    emit({"ok": True, "source": ("%s:%d" % (args.host, args.port)) if args.host else args.replay, "groups": groups,
          "machine": args.machine, "live": True})

    shadow, stamp, n, saver, fh = None, None, 0, None, None
    try:
        for kind, msg in source:
            if kind == "meta":
                if msg.get("stamp") != stamp:   # new session, reset the twin
                    stamp = msg.get("stamp")
                    shadow = ShadowTwin(machine=args.machine, ig_lag_s=args.ig_lag_s, measured_column=measured,
                                        extra_column=extra,
                                        observer=DiameterObserver(tau_fast=args.tau_fast, tau_slow=args.tau_slow))
                    emit({"session": stamp, "meta": msg.get("meta", {})})
                continue
            if shadow is None:
                shadow = ShadowTwin(machine=args.machine, ig_lag_s=args.ig_lag_s, measured_column=measured, extra_column=extra,
                                    observer=DiameterObserver(tau_fast=args.tau_fast, tau_slow=args.tau_slow))
            row = typed(msg)
            if row.get("event"):
                continue                        # event rows repeat the last sample
            # fiber phase: Pi column if present, else local
            t_row = row.get("t_s") or 0.0
            state.last_row_t = t_row
            if "phase" in row:
                state.pi_phase = True
            if state.phase is not None and (link["sock"] is None or "phase" not in row):
                row["phase"] = state.phase
            elif "phase" not in row:
                row["phase"] = None
            pending = state.pending
            if pending is not None:
                if row["phase"] == pending[0] or t_row - pending[1] > 5.0:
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
            n += 1
            if args.save:
                if saver is None:
                    fh = open(args.save, "w", newline="", encoding="utf-8")
                    saver = csv.DictWriter(fh, fieldnames=list(merged) + [c for c in TWIN_GROUP + SYNC_GROUP + EXTRA_COLUMNS
                                                                           if c not in merged],
                                           extrasaction="ignore")
                    saver.writeheader()
                saver.writerow(merged)
            if stop_flag.is_set():
                break
    except KeyboardInterrupt:
        pass
    finally:
        if fh:
            fh.close()
    emit({"end": True, "rows": n})


if __name__ == "__main__":
    main()
