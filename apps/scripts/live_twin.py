"""Backend of the Digital Twin tab: runs the twin at wall-clock pace and applies operator changes live.

Protocol, one JSON object per line.
  stdin  (first line) {"cmd": "start", ...request of simulate_json.run_twin..., "speed": 1}
         then         {"cmd": "set", "set": {"temperature_setpoint": 99, ...}}   -> FrEDTwin.apply(), takes effect at the next row
                      {"cmd": "pause"} / {"cmd": "resume"} / {"cmd": "stop"}
  stdout {"ok": true, "t_end": ..., "groups": {...}}                               once, after start
         {"t": 12.3, "row": {replay column: value, ...}, "label": "..."}          one per logged row (every 0.1 s of twin time)
         {"end": true, "fail_t": null, "rows": 1234, "setpoints": {...}, "schedule": [...]}

Row columns match data_retrieval.py. speed > 1 runs faster than real time.
"""
import json
import math
import os
import queue
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin import FrEDTwin
from twin.pipeline.twin import SETTABLE
from apps.scripts.replay_json import GROUPS
from apps.scripts.simulate_json import TWIN_COLUMNS, _num, initial_set


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def reader(commands):
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            commands.put(json.loads(line))
        except ValueError:
            emit({"warning": "bad command line: %s" % line[:80]})
    commands.put({"cmd": "stop"})   # stdin closed: the app is gone


def num(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else (round(v, 5) if isinstance(v, float) else v)


def to_replay_row(row):
    out = {}
    for col, name in TWIN_COLUMNS.items():
        if col in row:
            out[name] = num(float(row[col]))
    hm, mm = row.get("heater_mode"), row.get("motor_mode")
    out["device_started"] = 1 if hm == "closed" else 0
    out["heater_open_loop_enabled"] = 1 if hm == "open" else 0
    out["dc_motor_close_loop_enabled"] = 1 if mm == "closed" else 0
    out["dc_motor_open_loop_enabled"] = 1 if mm == "open" else 0
    out["camera_feedback_enabled"] = 1
    return out


def main():
    first = sys.stdin.readline()
    try:
        req = json.loads(first)
    except ValueError:
        emit({"ok": False, "error": "first line must be the start request"})
        return
    if req.get("cmd", "start") != "start":
        emit({"ok": False, "error": "expected cmd 'start'"})
        return
    try:
        t_end = float(req.get("t_end") or 600.0)
        speed = max(0.1, float(req.get("speed") or 1.0))
        schedule = [dict(e) for e in req.get("schedule", [])]
        head = initial_set(req)
        if head:
            schedule.insert(0, {"t": 0.0, "set": head})
        twin = FrEDTwin(seed=int(req.get("seed") or 1), t_end=t_end, fail_hold=float("inf"), machine=req.get("machine") or "mit",
                        first_dt=_num(req.get("first_dt")) or None, schedule=schedule)
    except Exception as exc:
        emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        return
    known = {c for cols in GROUPS.values() for c in cols}
    names = list(TWIN_COLUMNS.values()) + ["device_started", "heater_open_loop_enabled", "dc_motor_close_loop_enabled",
                                           "dc_motor_open_loop_enabled", "camera_feedback_enabled", "n_diameter"]
    groups = {g: [c for c in cols if c in names] for g, cols in GROUPS.items()}
    groups["other"] = [c for c in names if c not in known]
    emit({"ok": True, "t_end": t_end, "speed": speed, "groups": groups, "machine": twin.machine})

    commands = queue.Queue()
    threading.Thread(target=reader, args=(commands,), daemon=True).start()

    period = twin.dt * twin.log_every / speed       # wall seconds per logged row
    paused, stopped = False, False
    n_rows, n_diameter, last_measured = 0, 0, None
    rows = twin.iter_rows()
    next_tick = time.monotonic()
    while not stopped:
        # operator commands, applied between rows like a schedule entry
        while True:
            try:
                cmd = commands.get_nowait()
            except queue.Empty:
                break
            what = cmd.get("cmd")
            if what == "set":
                changes = {k: v for k, v in (cmd.get("set") or {}).items() if k in SETTABLE}
                try:
                    twin.apply(changes)
                    emit({"applied": changes, "t": round(n_rows * twin.dt * twin.log_every, 3)})
                except (KeyError, ValueError) as exc:
                    emit({"warning": str(exc)})
            elif what == "pause":
                paused = True
            elif what == "resume":
                paused = False
                next_tick = time.monotonic()
            elif what == "stop":
                stopped = True
        if stopped:
            break
        if paused:
            time.sleep(0.05)
            continue
        try:
            row = next(rows)
        except StopIteration:
            break
        measured = row.get("measured_diameter")
        if measured != last_measured:
            n_diameter += 1
            last_measured = measured
        out = to_replay_row(row)
        out["n_diameter"] = n_diameter
        n_rows += 1
        emit({"t": num(float(row["t"])), "row": out, "label": row.get("label", "")})
        next_tick += period
        delay = next_tick - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        elif delay < -2.0:          # far behind (slow machine): drop the backlog instead of racing
            next_tick = time.monotonic()
    emit({"end": True, "fail_t": getattr(twin, "fail_t", None), "rows": n_rows, "setpoints": dict(twin.setpoints), "schedule": twin.schedule,
          "stopped": stopped})


if __name__ == "__main__":
    main()
