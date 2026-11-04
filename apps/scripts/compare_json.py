"""Real session vs twin: reads a device CSV, extracts its run inputs, runs the twin with them and returns both.

    {"path": "validation/data/retrieval/session_20261007_224026.csv", "mode": "closed", "machine": "mit"}
    {"csv": "<file text>", "mode": "plant"}

mode "closed": the twin runs its own controllers with the setpoints, gains and loop modes recorded in the session
(windup replica included: first_dt is the time the closed loop was started). mode "plant": the recorded heater and
motor duty cycles are applied directly to the plant, bypassing the controllers (physics-only comparison).
The twin starts warm at the first measured temperature. The answer is the replay data of the session plus the twin
columns with the suffix "_twin" on the same time grid (zero-order hold, so no interpolated values appear at the
jumps), the inferred schedule and error metrics.
Typing a number in a GUI spinbox applies every intermediate value (feed 0.4 -> 0 -> 0.3 -> ...), each held for a
fraction of a second. "debounce" (default 2 s) drops numeric settings held shorter than that, keeping the previous
value until the final one; loop modes are never debounced. Pass "debounce": 0 to replay the log literally.
"""
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin import FrEDTwin
from apps.scripts.replay_json import parse_text, read_request, add_groups

# twin log column -> replay column (same names as the device, suffixed _twin)
TWIN_OUT = {
    "measured_temperature": "temperature_filtered_C", "hot_end_temperature": "hot_end_temperature_C",
    "heater_pwm": "heater_duty_pct", "measured_rpm": "spooler_rpm", "rpm": "spooler_rpm_true",
    "motor_pwm": "spooler_duty_pct", "measured_diameter": "diameter_mm", "fiber_diameter": "fiber_diameter_mm",
    "filament_temperature": "filament_temperature_C", "target_rpm": "motor_setpoint_rpm",
    "feed_rpm": "extrusion_motor_rpm", "fan_pwm": "fan_duty_pct", "feed_speed": "feed_speed_mm_s", "flow_rate": "flow_rate_mm3_s",
}
NUMERIC = ("temperature_setpoint", "rpm_setpoint", "diameter_setpoint", "feed_rpm", "fan_pwm", "heater_pwm", "motor_pwm",
           "temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd")
COMPARE = [("temperature_filtered_C", "temperature"), ("heater_duty_pct", "heater duty"), ("spooler_rpm", "spooler rpm"),
           ("spooler_duty_pct", "motor duty"), ("diameter_mm", "diameter")]


def col(S, *names):
    for n in names:
        if n in S:
            return np.array([np.nan if v is None else v for v in S[n]], dtype=float)
    return None


def hold(values, fallback=0.0):
    out, last = [], fallback
    for v in values:
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            last = v
        out.append(last)
    return out


def derive(data):
    """Run inputs along the session: schedule entries (closed mode), command drive (plant mode), warm start, first_dt."""
    S, t = data["series"], data["t"]
    n = len(t)
    fmt = data["format"]
    started = col(S, "device_started"); heater_open = col(S, "heater_open_loop_enabled")
    motor_closed = col(S, "dc_motor_close_loop_enabled"); motor_open = col(S, "dc_motor_open_loop_enabled")
    heater_pwm_open = col(S, "heater_open_loop_pwm_pct"); motor_pwm_open = col(S, "dc_motor_open_loop_pwm_pct")
    T_sp = col(S, "target_temperature_C", "temperature_setpoint"); rpm_sp = col(S, "motor_setpoint_rpm", "rpm_setpoint")
    d_sp = col(S, "target_diameter_mm", "diameter_setpoint"); feed = col(S, "extrusion_motor_rpm", "feed_rpm")
    fan = col(S, "fan_duty_pct", "fan_duty"); gains = {g: col(S, g) for g in ("temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd")}
    heater_duty = col(S, "heater_duty_pct", "heater_duty"); motor_duty = col(S, "spooler_duty_pct", "motor_duty")
    T_meas = col(S, "temperature_filtered_C", "measured_temperature")

    def at(arr, i, default=None):
        if arr is None:
            return default
        v = arr[i]
        return default if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v)

    schedule, current, first_closed = [], {}, None
    drive = {"t": [], "heater_pwm": [], "motor_pwm": []}
    for i in range(n):
        if fmt == "retrieval":
            h_mode = "closed" if at(started, i, 0) else ("open" if at(heater_open, i, 0) else "off")
            m_mode = "closed" if at(motor_closed, i, 0) else ("open" if at(motor_open, i, 0) else "off")
        else:  # GUI download: closed loop logged with its gains, open loop logs Kp = 0
            kp = at(gains["temperature_kp"], i)
            h_mode = "off" if at(heater_duty, i) is None else ("open" if kp == 0 else "closed")
            m_mode = "closed" if at(motor_duty, i) is not None else "off"
        want = {"heater_mode": h_mode, "motor_mode": m_mode}
        if h_mode == "open":
            want["heater_pwm"] = at(heater_pwm_open, i, at(heater_duty, i, 0.0))
        if m_mode == "open":
            want["motor_pwm"] = at(motor_pwm_open, i, 0.0)
        for key, arr in (("temperature_setpoint", T_sp), ("rpm_setpoint", rpm_sp), ("diameter_setpoint", d_sp), ("feed_rpm", feed), ("fan_pwm", fan)):
            v = at(arr, i)
            if v is not None:
                want[key] = v
        for key, arr in gains.items():
            v = at(arr, i)
            if v is not None and v > 0:
                want[key] = v
        changed = {k: v for k, v in want.items() if current.get(k) != v}
        if changed:
            schedule.append({"t": round(t[i] - t[0], 3), "set": changed})
            current.update(changed)
        if first_closed is None and h_mode == "closed":
            first_closed = t[i]
        h_cmd = at(heater_duty, i, 0.0) if h_mode in ("closed", "open") else 0.0
        m_cmd = at(motor_duty, i, 0.0) if m_mode == "closed" else (at(motor_pwm_open, i, 0.0) if m_mode == "open" else 0.0)
        drive["t"].append(round(t[i] - t[0], 3)); drive["heater_pwm"].append(h_cmd); drive["motor_pwm"].append(m_cmd)
    T0 = next((at(T_meas, i) for i in range(n) if at(T_meas, i) is not None and at(T_meas, i) > 5.0), None)
    first_dt = (first_closed - t[0]) if first_closed is not None else None
    return schedule, drive, T0, first_dt


def debounce(schedule, hold=2.0, keys=NUMERIC):
    """Drop numeric settings that were replaced within `hold` seconds (spinbox typing transients).
    The first entry (initial state) is always kept. Returns (schedule, number of dropped settings)."""
    if not schedule or hold <= 0:
        return schedule, 0
    t_first = schedule[0]["t"]
    changes = {}
    for e in schedule:
        for k, v in e["set"].items():
            changes.setdefault(k, []).append(e["t"])
    drop = set()
    for k, times in changes.items():
        if k not in keys:
            continue
        for i in range(len(times) - 1):
            if times[i] > t_first and times[i + 1] - times[i] < hold:
                drop.add((k, times[i]))
    out = []
    for e in schedule:
        kept = {k: v for k, v in e["set"].items() if (k, e["t"]) not in drop}
        if kept:
            out.append({"t": e["t"], "set": kept})
    return out, len(drop)


def hold_resample(grid, tt, values):
    """Value of the twin log at each grid time, last sample held (no interpolation across jumps)."""
    idx = np.searchsorted(tt, grid, side="right") - 1
    return values[np.clip(idx, 0, len(values) - 1)]


def real_signal(S, name):
    """Measured signal to compare; the spooler rpm is logged in two columns depending on the loop mode."""
    if name == "spooler_rpm" and ("spooler_rpm" in S or "spooler_rpm_open_loop" in S):
        closed, open_ = S.get("spooler_rpm"), S.get("spooler_rpm_open_loop")
        n = len(closed or open_)
        return [(closed[i] if closed and closed[i] is not None else (open_[i] if open_ else None)) for i in range(n)]
    return S.get(name)


def metrics(real, twin, t, name):
    r, w = np.array(real, dtype=float), np.array(twin, dtype=float)
    m = np.isfinite(r) & np.isfinite(w)
    if name == "diameter_mm":
        m &= r > 0
    if m.sum() < 5:
        return None
    e = w[m] - r[m]
    return {"rmse": float(np.sqrt(np.mean(e ** 2))), "mae": float(np.mean(np.abs(e))), "max_abs": float(np.max(np.abs(e))),
            "bias": float(np.mean(e)), "samples": int(m.sum())}


def main():
    raw = sys.stdin.read()
    text, request = read_request(raw)
    mode = request.get("mode", "closed")
    machine = request.get("machine", "mit")
    hold = float(request.get("debounce", 2.0))
    t0 = time.time()
    try:
        data = parse_text(text)
        schedule, drive, T0, first_dt = derive(data)
        schedule, dropped = debounce(schedule, hold)
        t = data["t"]
        duration = t[-1] - t[0]
        kwargs = {"seed": int(request.get("seed", 1)), "t_end": duration, "fail_hold": float("inf"), "machine": machine,
                  "initial_temperature": T0, "schedule": schedule}
        if mode == "plant":
            kwargs["drive"] = drive
        else:
            kwargs["first_dt"] = first_dt
        twin = FrEDTwin(**kwargs)
        df = twin.run()
        tt = (df["t"].to_numpy() + t[0])
        grid = np.array(t, dtype=float)
        for src, name in TWIN_OUT.items():
            if src in df:
                data["series"][f"{name}_twin"] = [round(float(v), 5) for v in hold_resample(grid, tt, df[src].to_numpy(dtype=float))]
        add_groups(data)
        data["twin"] = {
            "mode": mode, "machine": machine, "initial_temperature": T0, "first_dt": first_dt,
            "schedule": schedule[:200], "schedule_entries": len(schedule), "debounce_s": hold, "transients_dropped": dropped,
            "metrics": {label: metrics(real_signal(data["series"], name), data["series"].get(f"{name}_twin"), t, name)
                        for name, label in COMPARE if real_signal(data["series"], name) is not None and f"{name}_twin" in data["series"]},
            "elapsed": round(time.time() - t0, 2),
        }
    except Exception as exc:
        json.dump({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, sys.stdout)
        return
    json.dump(data, sys.stdout)


if __name__ == "__main__":
    main()
