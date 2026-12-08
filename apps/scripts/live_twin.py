"""Digital Twin tab backend: runs the twin at wall-clock pace and applies live setpoint changes.

JSON lines protocol:
  stdin   {"cmd": "start", <simulate_json request>, "speed": 1}   first line; no "t_end": runs until "stop"
          {"cmd": "set", "set": {"temperature_setpoint": 99, ...}}
          {"cmd": "pause"} | {"cmd": "resume"} | {"cmd": "stop"}
          {"cmd": "fault", "kind": <twin/faults/catalog.py>} | {"cmd": "fault_cancel", "fault_id": n} | {"cmd": "fault_now", "fault_id": n}
  stdout  {"ok": true, "t_end": ..., "speed": ..., "groups": {...}, "machine": ...}
          {"t": 12.3, "row": {column: value, ...}, "label": "..."}   every 0.1 s twin time
          {"applied": {...}, "t": ...} | {"warning": "..."} | {"faults": [...]}   queue, like the shadow twin
          {"end": true, "fail_t": ..., "rows": n, "setpoints": {...}, "schedule": [...], "stopped": ...}

Row columns match data_retrieval.py, plus "fault" and the *_healthy columns: a second twin with the same inputs and
noise but no failures, to see what a failure changes even when a loop hides it.
"""
import json
import math
import os
import queue
import random
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401

from twin import FrEDTwin
from twin.faults.catalog import TwinFaults
from twin.shadow import cancel_fault, fault_tick, queue_fault, start_fault_now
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
    commands.put({"cmd": "stop"})   # stdin closed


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


HEALTHY = ("temperature_filtered_C", "heater_duty_pct", "spooler_rpm", "spooler_duty_pct", "diameter_mm")


class Stream:
    """A twin's rows with its own random state, so the twin and its healthy copy see the same noise."""

    def __init__(self, twin):
        self.twin = twin
        self.state = random.getstate()
        self.rows = twin.iter_rows()

    def next(self):
        random.setstate(self.state)
        row = next(self.rows)
        self.state = random.getstate()
        return row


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
        t_end = float(req.get("t_end") or "inf")   # no t_end: runs until stopped
        if not t_end > 0:
            raise ValueError("t_end must be positive, or left out to run until stopped")
        speed = max(0.1, float(req.get("speed") or 1.0))
        schedule = [dict(e) for e in req.get("schedule", [])]
        head = initial_set(req)
        if head:
            schedule.insert(0, {"t": 0.0, "set": head})
        def build():
            return Stream(FrEDTwin(seed=int(req.get("seed") or 1), t_end=t_end, fail_hold=float("inf"),
                                   machine=req.get("machine") or "mit", first_dt=_num(req.get("first_dt")) or None,
                                   schedule=[dict(e) for e in schedule]))
        stream, healthy = build(), build()
        twin = stream.twin
        injector = TwinFaults([twin])
    except Exception as exc:
        emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        return
    known = {c for cols in GROUPS.values() for c in cols}
    names = list(TWIN_COLUMNS.values()) + ["device_started", "heater_open_loop_enabled", "dc_motor_close_loop_enabled",
                                           "dc_motor_open_loop_enabled", "camera_feedback_enabled", "n_diameter", "fault"]
    names += [name + "_healthy" for name in HEALTHY]
    groups = {g: [c for c in cols if c in names] for g, cols in GROUPS.items()}
    groups["other"] = [c for c in names if c not in known]
    emit({"ok": True, "t_end": None if math.isinf(t_end) else t_end, "speed": speed, "groups": groups, "machine": twin.machine})

    commands = queue.Queue()
    threading.Thread(target=reader, args=(commands,), daemon=True).start()

    period = twin.dt * twin.log_every / speed       # wall s per row
    paused, stopped = False, False
    n_rows, n_diameter, last_measured = 0, 0, None
    next_tick = time.monotonic()
    while not stopped:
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
                    healthy.twin.apply(changes)
                    emit({"applied": changes, "t": round(n_rows * twin.dt * twin.log_every, 3)})
                except (KeyError, ValueError) as exc:
                    emit({"warning": str(exc)})
            elif what == "fault" and isinstance(cmd.get("kind"), str):
                queue_fault(cmd["kind"], duration_s=cmd.get("duration_s"))
            elif what == "fault_cancel":
                cancel_fault(cmd.get("fault_id", cmd.get("id")))
            elif what == "fault_now":
                start_fault_now(cmd.get("fault_id", cmd.get("id")))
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
        active = fault_tick(round(n_rows * twin.dt * twin.log_every, 3))
        kind = active["kind"] if active else ""
        injector.set(kind)
        try:
            row, reference = stream.next(), healthy.next()
        except StopIteration:
            break
        measured = row.get("measured_diameter")
        if measured != last_measured:
            n_diameter += 1
            last_measured = measured
        out = to_replay_row(row)
        out["n_diameter"] = n_diameter
        out["fault"] = kind or None
        reference = to_replay_row(reference)
        out.update({name + "_healthy": reference.get(name) for name in HEALTHY})
        n_rows += 1
        emit({"t": num(float(row["t"])), "row": out, "label": " · ".join(x for x in (row.get("label", ""), kind) if x)})
        next_tick += period
        delay = next_tick - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        elif delay < -2.0:          # too far behind, drop the backlog
            next_tick = time.monotonic()
    emit({"end": True, "fail_t": getattr(twin, "fail_t", None), "rows": n_rows, "setpoints": dict(twin.setpoints), "schedule": twin.schedule,
          "stopped": stopped})


if __name__ == "__main__":
    main()
