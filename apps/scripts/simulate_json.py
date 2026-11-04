"""Runs the twin from a JSON request on stdin and prints the time series as JSON (used by live_twin.py).

    {"model": "twin", "machine": "mit", "t_end": 600, "seed": 1, "first_dt": 0,
     "schedule": [{"t": 0, "set": {"temperature_setpoint": 93, "temperature_kp": 1.5, "temperature_ki": 0.01, "temperature_kd": 0.05,
                                    "heater_mode": "closed", "rpm_setpoint": 30, "motor_mode": "closed", "feed_rpm": 0.2, "fan_pwm": 30,
                                    "diameter_setpoint": 0.35, "label": "start"}},
                  {"t": 300, "set": {"rpm_setpoint": 40, "label": "spooler 40 rpm"}}]}
    {"model": "reference", "t_end": 300, "u_m": null, "u_h": 1.0, "u_f": 0.3, "u_a": 0.3}

Flat keys (temperature_setpoint, rpm_setpoint, ...) become the t = 0 entry of the schedule. The output uses the
column names of data_retrieval.py: t, series, labels, groups, rows, duration, format "twin" | "reference".
"""
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin import FrEDTwin
from twin.pipeline.twin import SETTABLE
from twin.physics import fred_model
from apps.scripts.replay_json import GROUPS

# twin log column -> replay column (names of data_retrieval.py where the quantity exists on the device)
TWIN_COLUMNS = {
    "measured_temperature": "temperature_filtered_C", "hot_end_temperature": "hot_end_temperature_C",
    "temperature_setpoint": "target_temperature_C", "heater_pwm": "heater_duty_pct",
    "temperature_kp": "temperature_kp", "temperature_ki": "temperature_ki", "temperature_kd": "temperature_kd",
    "heater_pwm_open": "heater_open_loop_pwm_pct",
    "measured_rpm": "spooler_rpm", "rpm": "spooler_rpm_true", "target_rpm": "motor_setpoint_rpm", "rpm_setpoint": "rpm_setpoint_input",
    "motor_pwm": "spooler_duty_pct", "motor_kp": "motor_kp", "motor_ki": "motor_ki", "motor_kd": "motor_kd",
    "motor_pwm_open": "dc_motor_open_loop_pwm_pct",
    "feed_rpm": "extrusion_motor_rpm", "fan_pwm": "fan_duty_pct", "diameter_setpoint": "target_diameter_mm",
    "measured_diameter": "diameter_mm", "fiber_diameter": "fiber_diameter_mm",
    "filament_temperature": "filament_temperature_C", "feed_speed": "feed_speed_mm_s", "flow_rate": "flow_rate_mm3_s",
    "take_up_speed": "take_up_speed_mm_s", "spool_radius": "spool_radius_mm", "melt_efficiency": "melt_efficiency",
    "m_diameter": "m_diameter", "m_temperature": "m_temperature", "m_heater": "m_heater", "m_motor": "m_motor", "HI": "HI",
}


def _num(value):
    return None if value is None or value == "" else float(value)


def initial_set(req):
    """Flat request keys -> t = 0 schedule entry."""
    out = {}
    for key in SETTABLE:
        if key in req and req[key] not in (None, ""):
            out[key] = req[key] if key in ("heater_mode", "motor_mode", "label") else float(req[key])
    return out


def clean(values):
    return [None if (isinstance(v, float) and math.isnan(v)) else (round(v, 5) if isinstance(v, float) else v) for v in values]


def to_replay(t, series, labels, fmt, extra):
    known = {c for cols in GROUPS.values() for c in cols}
    groups = {g: [c for c in cols if c in series] for g, cols in GROUPS.items()}
    groups["other"] = [c for c in series if c not in known]
    return {"ok": True, "format": fmt, "t": t, "series": series, "events": [], "labels": labels, "epoch_start": None,
            "groups": groups, "rows": len(t), "duration": round(t[-1] - t[0], 3) if t else 0.0, **extra}


def run_twin(req):
    t_end = float(req.get("t_end", 300.0))
    machine = req.get("machine") or "mit"
    schedule = [dict(e) for e in req.get("schedule", [])]
    first = initial_set(req)
    if first:
        schedule.insert(0, {"t": 0.0, "set": first})
    twin = FrEDTwin(seed=int(req.get("seed") or 1), t_end=t_end, fail_hold=float("inf"), machine=machine,
                    first_dt=_num(req.get("first_dt")) or None, schedule=schedule)
    df = twin.run()
    stride = max(1, math.ceil(len(df) / int(req.get("max_points", 6000))))
    df = df.iloc[::stride]
    t = clean(df["t"].astype(float).tolist())
    series = {}
    for col, name in TWIN_COLUMNS.items():
        if col in df:
            series[name] = clean(df[col].astype(float).tolist())
    modes = df["heater_mode"].tolist()
    series["device_started"] = [1 if m == "closed" else 0 for m in modes]
    series["heater_open_loop_enabled"] = [1 if m == "open" else 0 for m in modes]

    mmodes = df["motor_mode"].tolist()
    series["dc_motor_close_loop_enabled"] = [1 if m == "closed" else 0 for m in mmodes]
    series["dc_motor_open_loop_enabled"] = [1 if m == "open" else 0 for m in mmodes]

    series["camera_feedback_enabled"] = [1] * len(t)
    fresh = df["measured_diameter"].ne(df["measured_diameter"].shift()).astype(int)
    series["n_diameter"] = fresh.cumsum().tolist()
    labels, last = [], None
    for tt, lab in zip(t, df["label"].tolist()):
        if lab != last:
            labels.append({"t": tt, "label": lab})
            last = lab
    extra = {"model": "twin", "machine": machine, "setpoints": dict(twin.setpoints), "fail_t": df.attrs.get("fail_t"),
             "schedule": twin.schedule}
    return to_replay(t, series, labels, "twin", extra)


def run_reference(req):
    t_end = float(req.get("t_end", 300.0))
    u_f, u_h, u_a = (float(req.get(k, d)) for k, d in (("u_f", 0.3), ("u_h", 1.0), ("u_a", 0.3)))
    if req.get("u_m") is None or req.get("u_m") == "":
        inputs = lambda t: (fred_model.matlab_inputs(t)[0], u_f, u_h, u_a)
    else:
        inputs = fred_model.constant_inputs(float(req["u_m"]), u_f, u_h, u_a)
    dt = float(req.get("dt", 1e-3))
    out = fred_model.simulate(inputs, t_end=t_end, dt=dt, log_every=max(1, int(round(0.1 / dt))))
    series = {
        "diameter_mm": [v * 1e3 for v in out["d"]],
        "filament_temperature_C": [v - 273.15 for v in out["T_f"]],
        "temperature_filtered_C": [v - 273.15 for v in out["T"]],
        "spooler_rpm": [v * 60.0 / (2.0 * math.pi) for v in out["omega"]],
        "motor_current_A": out["i"],
        "motor_voltage_V": out["u_m"], "heater_duty_pct": [v * 100.0 for v in out["u_h"]],
        "extrusion_motor_rpm": out["u_f"], "fan_duty_pct": [v * 100.0 for v in out["u_a"]],
    }
    series = {k: clean(v) for k, v in series.items()}
    return to_replay(clean(out["t"]), series, [], "reference", {"model": "reference", "setpoints": {}})


def main():
    req = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    model = req.get("model", "twin")
    t0 = time.time()
    try:
        result = run_twin(req) if model == "twin" else run_reference(req)
    except Exception as exc:  # the app shows the message
        json.dump({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, sys.stdout)
        return
    result["elapsed"] = round(time.time() - t0, 2)
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
