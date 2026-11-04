"""Reads a device CSV on stdin (or {"path": "..."} to read a file on disk), its time series as JSON on stdout.

Accepts the two formats produced on the device:
  - the wide CSV of data_retrieval.py (one row per 0.1 s, columns t_s, t_epoch, event, label, ...), returned as is;
  - the sectioned CSV of the GUI's "Download CSV File" (TEMPERATURE DATA, ...), merged on a 0.1 s grid by validation.real_data.
Numeric columns become series (null where missing); event and label columns become jump points.
"""
import io
import json
import math
import os
import sys
import tempfile

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from validation import real_data

GROUPS = {
    "mode": ["device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled", "dc_motor_close_loop_enabled",
             "camera_feedback_enabled"],
    "setpoints": ["target_temperature_C", "temperature_setpoint", "target_diameter_mm", "diameter_setpoint",
                  "motor_setpoint_rpm", "rpm_setpoint", "extrusion_motor_rpm", "feed_rpm", "fan_duty_pct", "fan_duty",
                  "heater_open_loop_pwm_pct", "dc_motor_open_loop_pwm_pct"],
    "gains": ["temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd"],
    "temperature": ["temperature_raw_C", "temperature_filtered_C", "temperature_raw", "measured_temperature",
                    "temperature_setpoint_logged_C", "heater_duty_pct", "heater_duty", "temperature_loop_dt_s",
                    "temperature_loop_time_s"],
    "spooler": ["spooler_rpm", "spooler_rpm_open_loop", "spooler_setpoint_rpm", "spooler_duty_pct", "measured_rpm",
                "motor_duty", "spooler_loop_dt_s", "spooler_loop_time_s"],
    "diameter": ["diameter_mm", "diameter_px", "diameter_setpoint_logged_mm", "diameter_time_s", "measured_diameter",
                 "diameter_coefficient_mm_per_px"],
    "camera": ["cam_erode", "cam_dilate", "cam_gaussian", "cam_binary", "cam_canny_lower", "cam_canny_upper",
               "cam_hough_threshold"],
    "logged": ["extruder_rpm_logged", "fan_duty_logged_pct", "hw_time_s"],
    "counters": ["n_temperature", "n_diameter", "n_spooler", "n_spooler_open_loop", "n_fan"],
}


def clean(values):
    out = []
    for v in values:
        out.append(None if v is None or (isinstance(v, float) and math.isnan(v)) else (round(v, 5) if isinstance(v, float) else v))
    return out


def wide(df):
    t = df["t_s"].astype(float).tolist()
    series, events, labels = {}, [], []
    for col in df.columns:
        if col in ("t_s", "event", "label"):
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if values.notna().any():
            series[col] = clean(values.tolist())
    if "event" in df:
        for k, text in df["event"].items():
            if isinstance(text, str) and text.strip():
                events.append({"t": round(float(df["t_s"][k]), 3), "text": text})
    if "label" in df:
        last = None
        for k, text in df["label"].items():
            text = text if isinstance(text, str) else ""
            if text != last:
                labels.append({"t": round(float(df["t_s"][k]), 3), "label": text})
                last = text
    started = None
    if "t_epoch" in df and df["t_epoch"].notna().any():
        started = float(df["t_epoch"].iloc[0]) - float(df["t_s"].iloc[0])
    return {"format": "retrieval", "t": t, "series": series, "events": events, "labels": labels, "epoch_start": started}


def sectioned(text):
    fd, tmp = tempfile.mkstemp(prefix="fred_replay_", suffix=".csv")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        tables = real_data.load(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    info = real_data.summary(tables)
    df = real_data.merge(tables, dt=0.1)
    series = {col: clean(df[col].tolist()) for col in df.columns if col != "t"}
    return {"format": "gui", "t": df["t"].round(3).tolist(), "series": series, "events": [], "labels": [], "epoch_start": None,
            "tables": info}


def add_groups(result):
    result["groups"] = {g: [c for c in cols if c in result["series"]] for g, cols in GROUPS.items()}
    known = {c for cols in result["groups"].values() for c in cols}
    result["groups"]["other"] = [c for c in result["series"] if c not in known]
    result["ok"] = True
    result["rows"] = len(result["t"])
    result["duration"] = round(result["t"][-1] - result["t"][0], 3) if result["t"] else 0.0
    return result


def parse_text(text):
    """Replay data of a CSV text in either device format."""
    head = text[:200]
    if "TEMPERATURE DATA" in head or "COOLING DATA" in head:
        return add_groups(sectioned(text))
    return add_groups(wide(pd.read_csv(io.StringIO(text), low_memory=False)))


def read_request(text):
    """stdin is either the CSV itself or {"path": ...} / {"csv": ...}; returns (csv text, request dict)."""
    if text.lstrip().startswith("{"):
        request = json.loads(text)
        if "csv" in request:
            return request["csv"], request
        with open(request["path"], encoding="utf-8") as fh:
            return fh.read(), request
    return text, {}


def main():
    text, _ = read_request(sys.stdin.read())
    try:
        result = parse_text(text)
    except Exception as exc:
        json.dump({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, sys.stdout)
        return
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
