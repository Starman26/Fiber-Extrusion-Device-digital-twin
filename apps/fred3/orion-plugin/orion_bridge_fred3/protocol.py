"""protocol.py — Facts about the FrED 3.0 twin link, kept free of any I/O.

The machine side is ``fred3-device-mod`` on the Raspberry Pi: ``twin_link.py``
(TCP server, one JSON object per line), ``twin_control.py`` (setpoints, fiber
phase) and ``twin_faults.py`` (physical fault injection). Everything below was
read from those files; where a number is the machine's and not ours, the
comment says which file it comes from.

Wire summary (server -> client):
    {"meta": {...}, "stamp": "<session stamp>"}        once, on connect
    {"row": {<session CSV columns>}}                   10 Hz, plus event rows
    {"ack": {<applied setpoints>}, "id": n}            reply to "set"
    {"phase_ack": "<phase>", "note": "...", "id": n}   reply to "phase"
    {"fault_ack": "<kind or ''>", "id": n}             reply to "fault"
    {"refused": "<reason>", "id": n}                   any request the machine declines
    {"stop_ack": true, "id": n}                        newer GUI only
    {"status_ack": {...}, "id": n}                     newer GUI only

Client -> server:
    {"set": {<setpoint>: value, ...}, "id": n}
    {"phase": "<phase>", "note": "...", "id": n}
    {"fault": "<kind>", "max_s": seconds, "id": n}     "" clears the fault
    {"ping": 1}                                        heartbeat, never answered
    {"stop": true, "id": n}                            newer GUI only
    {"status": true, "id": n}                          newer GUI only

A server that predates ``stop`` / ``status`` silently ignores them, so the only
way to tell is a timeout.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

DEFAULT_PORT = 5555
ROW_RATE_HZ = 10.0            # data_retrieval.SAMPLE_PERIOD = 0.1 s

# ── Setpoints ─────────────────────────────────────────────────────────────────
#
# The remote can change these five values and nothing else (twin_control.SETPOINTS).
# The machine writes them into the GUI spin boxes, so the spin-box ranges are the
# real limits. Ranges below are the ones in the FrED 3.0 GUI source
# (EduFrED_V3.0_GUI/generated/ui_fred.py); every minimum is Qt's default of 0.
# "decimals" is the spin-box resolution: the machine rounds to it and the ack
# reports the rounded value.
SETPOINTS: Dict[str, Dict[str, Any]] = {
    "target_temperature_C": {
        "min": 0.0, "max": 130.0, "decimals": 0, "unit": "C", "gui_default": 100,
        "widget": "Temp_SpinBox",
        "loop_flag": "device_started",
        "loop_name": "temperature closed loop",
        "what": "heater temperature setpoint",
    },
    "extrusion_motor_rpm": {
        "min": 0.0, "max": 10.0, "decimals": 2, "unit": "rpm", "gui_default": 0.2,
        "widget": "Extruder_DoubleSpinBox",
        "loop_flag": "extruder_active",
        "loop_name": "extruder motor",
        "what": "extruder (feed) stepper speed",
    },
    "motor_setpoint_rpm": {
        "min": 0.0, "max": 60.0, "decimals": 2, "unit": "rpm", "gui_default": 30.0,
        "widget": "Spooler_DoubleSpinBox",
        "loop_flag": "dc_motor_close_loop_enabled",
        "loop_name": "spooler closed loop",
        "what": "spooler DC motor speed setpoint",
    },
    "fan_duty_pct": {
        "min": 0.0, "max": 100.0, "decimals": 0, "unit": "%", "gui_default": 65,
        "widget": "Fans_SpinBox",
        "loop_flag": "fans_active",
        "loop_name": "fans",
        "what": "cooling fan duty",
    },
    "target_diameter_mm": {
        "min": 0.0, "max": 10.0, "decimals": 2, "unit": "mm", "gui_default": 0.4,
        "widget": "Diameter_DoubleSpinBox",
        "loop_flag": "camera_feedback_enabled",
        "loop_name": "diameter loop",
        "what": "fiber diameter setpoint (only used by the diameter loop)",
    },
}

# ── Fiber phase labels (twin_control.PHASES) ──────────────────────────────────
PHASES = ("waiting", "extrusion_ok", "fiber_broke", "insufficient_material", "other")
PHASE_NOTE_MAX_CHARS = 120

# ── Physical faults (twin_faults.py) ──────────────────────────────────────────
FAULT_MAX_S = 300.0           # twin_faults.MAX_S: the machine caps max_s here
FAULT_HEARTBEAT_S = 6.0       # twin_faults.HEARTBEAT_S: no ping for this long clears the fault
FAULT_T_MAX_C = 160.0         # twin_faults.T_MAX default (FAULT_T_MAX_C on the Pi)
PING_PERIOD_S = 2.0           # ours: three pings per heartbeat window

FAULTS: Dict[str, Dict[str, str]] = {
    "heater_degraded": {
        "effect": "heater power x0.6",
        "how": "open loop: heater duty x0.6; closed loop: temperature PID gains x0.6 "
               "(exact while the PID is not saturated at 15/255)",
        "expect": "slower heating and a weaker hold on the temperature setpoint",
    },
    "thermistor_drift": {
        "effect": "temperature reading +8 C",
        "how": "PID setpoint -8 C sent to the ESP32, +8 C added to the reported "
               "temperature and setpoint",
        "expect": "reported temperature looks on target while the real melt is about 8 C colder",
    },
    "feed_slip": {
        "effect": "extruder feed x0.7",
        "how": "extruder rpm sent to the ESP32 x0.7 (the logged setpoint stays as commanded)",
        "expect": "thinner fiber for the same commanded extruder and spooler speeds",
    },
    "bearing_wear": {
        "effect": "spooler power x0.65",
        "how": "open loop: spooler PWM x0.65; closed loop: spooler PID gains x0.65",
        "expect": "sluggish spooler response; lower speed for the same PWM in open loop",
    },
    "encoder_missed": {
        "effect": "spooler encoder counts x0.8",
        "how": "reported rpm x0.8; spooler PID setpoint /0.8 and gains x0.8 "
               "(with the diameter loop on: only the gains and the reading change)",
        "expect": "reported spooler rpm on target while the real spooler turns about 25 % faster",
    },
    "fan_degraded": {
        "effect": "fan duty x0.3",
        "how": "fan duty sent to the ESP32 x0.3",
        "expect": "less cooling of the fiber for the same commanded fan duty",
    },
    "camera_bias": {
        "effect": "camera diameter +0.05 mm",
        "how": "offset added to the camera width measurement",
        "expect": "camera diameter reads 0.05 mm above the true fiber diameter",
    },
    "camera_dropout": {
        "effect": "60 % of camera frames rejected",
        "how": "camera width measurement dropped at random",
        "expect": "gaps in the camera diameter; the diameter loop sees stale values",
    },
    # Fault library F1-F10 of the twin (twin/faults/catalog.py). With the fault layer of the _twin ESP32 firmware they
    # are played inside the ESP32; with the stock firmware the Pi emulates them, except spool_friction and
    # feed_surging, which the machine then refuses. thermistor_drift (F5) is above.
    "spool_friction": {
        "effect": "spooler PWM minus 36 counts",
        "how": "constant load taken from the motor PWM after the PID limit (needs the _twin firmware)",
        "expect": "spooler duty rises while the spooler speed holds its setpoint",
    },
    "encoder_fault": {
        "effect": "spooler encoder counts x0.8 and 2 % of the readings corrupted",
        "how": "counts dropped before the speed is computed; with the stock firmware only the x0.8",
        "expect": "reported rpm on target with isolated spikes, spooler duty higher, real spooler faster",
    },
    "supply_sag": {
        "effect": "spooler power x0.65, heater power x0.42, fans x0.65",
        "how": "outputs scaled after the PID limits; with the stock firmware gains and duties are scaled, not the fans",
        "expect": "spooler duty rises and the heater duty climbs to its limit at the same time",
    },
    "heater_power_loss": {
        "effect": "heater power x0.3",
        "how": "heater PWM scaled after the PID limit; with the stock firmware the PID gains are scaled",
        "expect": "heater duty climbs to its limit, then the temperature falls",
    },
    "feed_surging": {
        "effect": "extruder feed x0.2 for 20 s, x1.4 for 40 s, repeated",
        "how": "stepper speed changed inside the ESP32 (needs the _twin firmware)",
        "expect": "fiber diameter swings with a 60 s period around the same mean feed",
    },
    "feeder_slip": {
        "effect": "extruder feed x0.5",
        "how": "stepper speed scaled; the logged setpoint stays as commanded",
        "expect": "thinner fiber for the same commanded speeds",
    },
    "camera_degraded": {
        "effect": "all camera frames rejected",
        "how": "camera width measurement dropped",
        "expect": "the camera diameter stops updating",
    },
    "camera_wobble": {
        "effect": "camera diameter +0.15 / -0.15 mm, 20 s period",
        "how": "square wave added to the camera width measurement",
        "expect": "camera diameter swings with a constant period while the fiber does not change",
    },
    "fan_failure": {
        "effect": "fans stopped",
        "how": "fan PWM set to 0; the logged duty stays as commanded",
        "expect": "less cooling of the fiber; small change of the diameter",
    },
}

# ── Rows ──────────────────────────────────────────────────────────────────────
#
# Agent-facing name -> session CSV column (data_retrieval.COLUMNS). The agent
# name carries the unit; the CSV name is kept in the card for cross-reference.
NUMERIC_FIELDS: Dict[str, str] = {
    "temperature_C": "temperature_filtered_C",
    "temperature_raw_C": "temperature_raw_C",
    "temperature_setpoint_C": "target_temperature_C",
    "heater_duty_pct": "heater_duty_pct",
    "spooler_rpm": "spooler_rpm",
    "spooler_setpoint_rpm": "motor_setpoint_rpm",
    "spooler_duty_pct": "spooler_duty_pct",
    "extruder_rpm": "extrusion_motor_rpm",
    "extruder_setpoint_rpm": "extruder_spin_rpm",
    "fan_duty_pct": "fan_duty_pct",
    "fan_setpoint_pct": "fans_spin_pct",
    "diameter_camera_mm": "diameter_mm",
    "diameter_setpoint_mm": "target_diameter_mm",
    "diameter_ig_mm": "ig_mm_mean_window",
    "ig_age_s": "ig_age_s",
    "esp32_status_age_s": "esp32_status_age_s",
    "session_time_s": "t_s",
}

# Agent-facing loop name -> CSV flag column (0/1).
LOOP_FLAGS: Dict[str, str] = {
    "temperature_closed_loop": "device_started",
    "heater_open_loop": "heater_open_loop_enabled",
    "spooler_closed_loop": "dc_motor_close_loop_enabled",
    "spooler_open_loop": "dc_motor_open_loop_enabled",
    "diameter_loop": "camera_feedback_enabled",
    "extruder": "extruder_active",
    "fans": "fans_active",
}

# Loops an allowed PC can start and stop ("loops" request) -> agent-facing loop name above.
REMOTE_LOOPS: Dict[str, str] = {
    "temperature": "temperature_closed_loop",
    "spooler": "spooler_closed_loop",
    "extruder": "extruder",
    "fans": "fans",
}
REMOTE_LOOPS_DEFAULT_S = 1800.0
REMOTE_LOOPS_MIN_S = 30.0
REMOTE_LOOPS_MAX_S = 7200.0
EXTRUDE_MARGIN_C = 10.0        # the extruder starts within this many C of the temperature setpoint

HISTORY_DEFAULT_FIELDS = (
    "temperature_C", "temperature_setpoint_C", "heater_duty_pct",
    "spooler_rpm", "spooler_setpoint_rpm", "extruder_rpm", "fan_duty_pct",
    "diameter_camera_mm", "diameter_ig_mm", "fault",
)
TEXT_FIELDS = ("fault", "phase", "event")


def num(value: Any) -> Optional[float]:
    """A row value as a finite float, or None. Empty cells arrive as ''."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def flag(value: Any) -> Optional[bool]:
    """A 0/1 row cell as a bool, or None when the cell is empty."""
    f = num(value)
    return None if f is None else bool(f)


def text(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def field_value(row: Dict[str, Any], name: str) -> Any:
    """Value of an agent-facing field (or a raw CSV column) in one row."""
    if name in TEXT_FIELDS:
        return text(row.get(name))
    if name in NUMERIC_FIELDS:
        return num(row.get(NUMERIC_FIELDS[name]))
    if name in LOOP_FLAGS:
        return flag(row.get(LOOP_FLAGS[name]))
    raw = row.get(name)
    value = num(raw)
    return value if value is not None else text(raw)


def condense(row: Dict[str, Any]) -> Dict[str, Any]:
    """The fields of one row an agent needs, with units in the key names."""
    out: Dict[str, Any] = {k: num(row.get(col)) for k, col in NUMERIC_FIELDS.items()}
    out["ig_connected"] = flag(row.get("ig_connected"))
    out["esp32_connected"] = flag(row.get("esp32_connected"))
    out["esp32_comm_fault"] = flag(row.get("esp32_comm_fault"))
    out["loops_running"] = {k: flag(row.get(col)) for k, col in LOOP_FLAGS.items()}
    out["fault"] = text(row.get("fault"))
    out["phase"] = text(row.get("phase"))
    return out


def round_like_machine(name: str, value: float) -> float:
    """What the GUI spin box turns a requested value into (rounding only)."""
    decimals = SETPOINTS[name]["decimals"]
    return float(int(round(value))) if decimals == 0 else round(value, decimals)


def setpoint_names() -> List[str]:
    return list(SETPOINTS.keys())
