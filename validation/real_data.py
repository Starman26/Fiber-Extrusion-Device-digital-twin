"""Reader for the CSV exported by the MIT FrED GUI ("Download CSV File", database.py).

The file holds five tables separated by blank lines, each with its own timestamps and sampling:
TEMPERATURE DATA, EXTRUDER MOTOR DATA, COOLING DATA, DIAMETER DATA, SPOOLER DATA.
load() returns one DataFrame per table with the twin's signal names; merge() puts them on a common time grid.
Commands are duty cycles in percent (heater, spooler motor, fans); the feed rpm is the GUI setpoint, not a measurement.
"""
import io

import numpy as np
import pandas as pd

SECTIONS = {
    "TEMPERATURE DATA": ("temperature", {
        "Timestamp (s)": "t", "dt (s)": "dt", "Temperature (C)": "temperature_raw",
        "Temperature filtered (C)": "measured_temperature", "Temperature setpoint (C)": "temperature_setpoint",
        "Temperature Duty Cycle %": "heater_duty", "Temperature Kp": "temperature_kp",
        "Temperature Ki": "temperature_ki", "Temperature Kd": "temperature_kd"}),
    "EXTRUDER MOTOR DATA": ("extruder", {"Timestamp (s)": "t", "Extruder RPM": "feed_rpm"}),
    "COOLING DATA": ("cooling", {"Timestamp (s)": "t", "dt (s)": "dt", "Fan Duty Cycle %": "fan_duty"}),
    "DIAMETER DATA": ("diameter", {
        "Timestamp (s)": "t", "dt (s)": "dt", "Diameter (mm)": "measured_diameter",
        "Diameter setpoint (mm)": "diameter_setpoint"}),
    "SPOOLER DATA": ("spooler", {
        "Timestamp (s)": "t", "dt (s)": "dt", "Spooler RPM": "measured_rpm", "Spooler setpoint (RPM)": "rpm_setpoint",
        "Spooler Duty Cycle %": "motor_duty", "Spooler Kp": "motor_kp", "Spooler Ki": "motor_ki", "Spooler Kd": "motor_kd"}),
}

COMMANDS = ("heater_duty", "feed_rpm", "fan_duty", "motor_duty", "temperature_setpoint", "diameter_setpoint", "rpm_setpoint",
            "temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd")


def load(path: str) -> dict:
    """{"temperature": DataFrame, "extruder": ..., "cooling": ..., "diameter": ..., "spooler": ...}; empty tables give empty frames."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    raw, name, buffer = {}, None, []
    for line in lines:
        if line.strip() in SECTIONS:
            if name:
                raw[name] = buffer
            name, buffer = line.strip(), []
        elif name and line.strip():
            buffer.append(line)
    if name:
        raw[name] = buffer
    tables = {}
    for header, (key, columns) in SECTIONS.items():
        text = "\n".join(raw.get(header, []))
        df = pd.read_csv(io.StringIO(text)) if text.count("\n") >= 1 else pd.DataFrame(columns=list(columns))
        df = df.rename(columns=columns)
        for c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        tables[key] = df.reset_index(drop=True)
    return tables


def merge(tables: dict, dt: float = 0.1, start: float = None, end: float = None) -> pd.DataFrame:
    """One frame on a uniform grid. Commands and setpoints are held (zero-order), measurements are interpolated.

    The grid spans the temperature table by default, which is where the heater command lives.
    Tables with no rows contribute nothing.
    """
    ref = tables["temperature"] if len(tables["temperature"]) else next(df for df in tables.values() if len(df))
    t0 = ref["t"].iloc[0] if start is None else start
    t1 = ref["t"].iloc[-1] if end is None else end
    grid = np.arange(t0, t1 + 1e-9, dt)
    out = pd.DataFrame({"t": grid})
    for key, df in tables.items():
        if len(df) == 0:
            continue
        df = df.sort_values("t")
        for col in df.columns:
            if col in ("t", "dt"):
                continue
            values = df[col].to_numpy(dtype=float)
            if col in COMMANDS:
                idx = np.searchsorted(df["t"].to_numpy(), grid, side="right") - 1
                held = np.where(idx >= 0, values[np.clip(idx, 0, len(values) - 1)], np.nan)
                out[col] = held
            else:
                out[col] = np.interp(grid, df["t"].to_numpy(), values, left=np.nan, right=np.nan)
    return out


def summary(tables: dict) -> dict:
    """Rows, time span and median sampling of each table."""
    info = {}
    for key, df in tables.items():
        if len(df) == 0:
            info[key] = {"rows": 0}
            continue
        t = df["t"]
        info[key] = {"rows": int(len(df)), "t_start": float(t.iloc[0]), "t_end": float(t.iloc[-1]),
                     "median_dt": float(t.diff().median()) if len(df) > 1 else None}
    return info
