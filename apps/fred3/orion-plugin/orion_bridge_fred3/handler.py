"""handler.py — ORION handler for the FrED 3.0 filament-extrusion machine.

FrED 3.0 is a desktop fiber-extrusion machine: a heated nozzle, an extruder
stepper that feeds material, a DC spooler that draws the fiber, cooling fans, a
camera that measures the fiber diameter and (optionally) a Keyence IG-028 laser
gauge. Its control loops run on an ESP32; a GUI on a Raspberry Pi owns the
machine and opens the "twin link" this plugin connects to (TCP port 5555, one
JSON object per line — see ``protocol.py``).

What the remote side can and cannot do is decided by the machine, not here:
it can read everything the session logs at 10 Hz, change five setpoints, label
the fiber phase and inject one bounded physical fault at a time. It cannot
start or stop a loop. Two operator checkboxes at the machine gate setpoints and
faults. This handler adds only what an agent needs on top of that:

* range checks against the real GUI spin-box limits, rejecting instead of
  clamping, so a refused value never looks like a success;
* a machine ``refused`` reply surfaced as an error carrying the machine's reason;
* the fault heartbeat (the machine drops a fault after 6 s of silence);
* an ``emergency_stop`` that says plainly when it could not stop anything.

``host = "mock"`` runs against a built-in stand-in (``mock.py``), no hardware.
"""

from __future__ import annotations

import dataclasses
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from orion_bridge import capability_cards as cc
from orion_bridge.card_schema import assert_valid_card
from orion_bridge.handlers.base import DeviceHandler, HandlerError
from orion_bridge.handlers.registry import register_handler

from . import privacy, protocol, streaming
from .link import LinkError, LinkTimeout, TwinLinkClient
from .launcher import GuiLauncher, LauncherError, default_log_path
from .scenario import FaultScenario

DEVICE_TYPE = "fred3"

STALE_AFTER_S = 2.0               # rows come every 0.1 s; 2 s without one is a dead stream
REQUEST_TIMEOUT_S = 3.0
STOP_TIMEOUT_S = 2.0              # how long emergency_stop waits for stop_ack before falling back
STATUS_TIMEOUT_S = 1.0
STATUS_RETRY_S = 30.0             # how often to re-probe a server that ignored "status"
CONFIRM_S = 2.0                   # wait for a telemetry row to confirm a fault change
TELEMETRY_PERIOD_S = 1.0

WAIT_DEFAULT_TIMEOUT_S = 120.0
WAIT_MAX_TIMEOUT_S = 300.0
WAIT_DEFAULT_TOLERANCE_C = 2.0
FAULT_DEFAULT_S = 60.0
FAULT_MIN_S = 5.0
HISTORY_DEFAULT_S = 30.0
HISTORY_DEFAULT_POINTS = 60
HISTORY_MAX_POINTS = 200
HISTORY_MAX_FIELDS = 16

# In declaration order, so the card is the same whichever way it is emitted.
READ_ONLY_ACTIONS = ("get_status", "get_history", "get_machine_info", "wait_for_temperature",
                     "list_faults", "fault_scenario_status")
MOVEMENT_ACTIONS = frozenset({"set_setpoints", "inject_fault", "clear_fault", "emergency_stop",
                              "launch_gui", "close_gui", "set_permissions", "start_loops", "stop_loops",
                              "start_fault_scenario", "stop_fault_scenario"})
GUI_START_DEFAULT_S = 40.0
GUI_START_MAX_S = 90.0
SCENARIO_BASELINE_DEFAULT_S = 15.0
SCENARIO_RECOVERY_DEFAULT_S = 20.0
SCENARIO_SIDE_MAX_S = 120.0
# Zeroed by the emergency_stop fallback. The fan is left alone on purpose
# (cooling is the safe direction) and so is the diameter target (it is not an
# actuator command).
FALLBACK_ZERO = ("target_temperature_C", "extrusion_motor_rpm", "motor_setpoint_rpm")


# ── Card ──────────────────────────────────────────────────────────────────────

def _range_text(name: str) -> str:
    s = protocol.SETPOINTS[name]
    step = "integer" if s["decimals"] == 0 else "resolution %g" % (10 ** -s["decimals"])
    return "float, optional — %s, %g to %g %s (%s)" % (s["what"], s["min"], s["max"], s["unit"], step)


# Action(read_only=...) only exists on newer bridges (the 3.13 tree has it, the
# installed 3.11.0 does not). On an older bridge the
# same declaration goes out through the card's extra= as a plain key, which the
# schema passes untouched, so the emitted card is identical on both.
_ACTION_HAS_READ_ONLY = any(f.name == "read_only" for f in dataclasses.fields(cc.Action))


def _action(name: str, params: Dict[str, str], note: str) -> "cc.Action":
    kwargs: Dict[str, Any] = {}
    if _ACTION_HAS_READ_ONLY and name in READ_ONLY_ACTIONS:
        kwargs["read_only"] = True
    return cc.Action(name, params=params, note=note, **kwargs)


_ACTIONS = [
    _action("get_status", {},
            "Latest telemetry row condensed (units in the key names), its age, which loops "
            "are running, the phase, and the operator permission state when "
            "the machine reports it. Read-only."),
    _action("get_history", {
        "seconds": "float, optional (default 30, 1 to the configured history window, 600 by "
                   "default) — window ending now",
        "max_points": "int, optional (default 60, 2-200) — evenly downsampled, newest row always kept",
        "fields": "list of str, optional (max 16) — get_status field names (e.g. temperature_C, "
                  "spooler_rpm, diameter_camera_mm, phase) or raw session CSV columns "
                  "(e.g. temperature_raw_C, fan_duty_applied_pct, heater_duty_applied_pct)",
    }, "Column-oriented time series of recent telemetry plus the machine's event log for the "
       "window. Read-only."),
    _action("get_machine_info", {
        "include_columns": "bool, optional (default false) — also list every session CSV column name",
    }, "Session metadata sent by the machine, link state, setpoint limits and which optional "
       "messages (stop, status) this machine's GUI answers. Read-only."),
    _action("set_setpoints", {name: _range_text(name) for name in protocol.SETPOINTS},
            "Change one or more setpoints in one request (all or nothing). Out-of-range values "
            "are rejected, never clamped. Returns the values the machine says it applied; "
            "'machine_adjusted' lists any that differ from the request (rounding). Needs the "
            "teleop permission: set_permissions, or the button at the machine."),
    _action("wait_for_temperature", {
        "target_C": "float, optional (0-130) — default: the current temperature setpoint",
        "tolerance_C": "float, optional (default 2.0, 0.2-20) — band around the target",
        "timeout_s": "float, optional (default 120, 1-300)",
        "hold_s": "float, optional (default 0, 0-60) — temperature must stay inside the band this long",
    }, "Blocks until temperature_C is inside the band or the timeout passes. Returns "
       "reached=true/false; a timeout is a normal result, not an error. Changes nothing. Read-only."),
    _action("set_phase", {
        "phase": "str — one of: " + ", ".join(protocol.PHASES),
        "note": "str, optional (max 120 chars; the machine replaces commas and newlines)",
    }, "Label the fiber phase in the session log. A label only: it changes nothing on the machine. "
       "Does not need the teleop checkbox, but the bridge PC must be an allowed host."),
    _action("list_faults", {},
            "The physical faults the machine can reproduce, what each does and the safety rules. "
            "Read-only."),
    _action("inject_fault", {
        "fault": "str — one of: " + ", ".join(protocol.FAULTS),
        "max_s": "float, optional (default 60, 5-300) — the fault clears itself after this long",
    }, "Make the real machine reproduce a fault. One fault at a time: refused while another is "
       "active. The bridge keeps the machine's heartbeat alive until max_s, clear_fault, "
       "emergency_stop or a lost connection. Needs the fault-injection permission: "
       "set_permissions, or the button at the machine. For a whole experiment use "
       "start_fault_scenario."),
    _action("clear_fault", {},
            "End the active fault now. Safe to call when no fault is active."),
    _action("set_permissions", {
        "teleop": "bool, optional — the 'Allow teleop / twin control' button (set_setpoints needs it)",
        "fault_injection": "bool, optional — the 'Allow fault injection' button (inject_fault needs it)",
    }, "Switch the machine's two permission buttons from here; they move on its screen as if "
       "pressed and the session log records it. Refused with operator_locked when a person "
       "switched that button OFF at the machine (only they can switch it back on), and with "
       "remote_permit_disabled when the machine was set up to allow the buttons only locally. "
       "Turning fault_injection off ends any active fault."),
    _action("start_loops", {
        "loops": "list of str — any of: " + ", ".join(protocol.REMOTE_LOOPS),
        "max_s": "float, optional (default 1800, 30-7200) — what you started stops by itself after this "
                 "long unless you call start_loops again",
    }, "Press play from here: start the closed-loop temperature, the closed-loop spooler, the "
       "extruder and/or the fans, with the setpoints the machine has now (set them first with "
       "set_setpoints). All or nothing. Needs the teleop permission. The extruder is refused "
       "(nozzle_cold) until the temperature loop runs and the nozzle is within 10 C of its "
       "setpoint: start temperature, wait_for_temperature, then start the extruder. A loop the "
       "operator is running in open loop is refused, never switched. THIS HEATS A REAL NOZZLE "
       "AND TURNS REAL MOTORS."),
    _action("stop_loops", {
        "loops": "list of str, optional — any of: " + ", ".join(protocol.REMOTE_LOOPS)
                 + " (default: extruder, spooler, temperature; the fans keep cooling)",
    }, "Stop loops one by one, without the permission button (stopping is always safe). For "
       "everything at once use emergency_stop."),
    _action("start_fault_scenario", {
        "fault": "str — one of: " + ", ".join(protocol.FAULTS),
        "fault_s": "float, optional (default 60, 5-300) — how long the fault stays on",
        "baseline_s": "float, optional (default 15, 0-120) — normal operation recorded before the fault",
        "recovery_s": "float, optional (default 20, 0-120) — recorded after the fault is cleared",
        "enable_permission": "bool, optional (default true) — switch 'Allow fault injection' on for "
                             "the run if it is off, and back off at the end",
    }, "Run a whole fault experiment in the background: baseline, inject, hold, clear, recovery. "
       "Returns at once; read progress and the result with fault_scenario_status. The result "
       "compares the mean of each signal (temperature, duties, speeds, diameters) across the "
       "three windows. One scenario at a time. The machine must already be running a process: "
       "a fault on a stopped machine shows nothing."),
    _action("fault_scenario_status", {},
            "Progress of the running fault scenario, or the result of the last one: state "
            "(running, done, ended_early, aborted, failed), current step, seconds left, the three "
            "windows and what changed against the baseline. Read-only."),
    _action("stop_fault_scenario", {},
            "Abort the running fault scenario: the fault is cleared at once. Safe to call when "
            "none is running."),
    _action("launch_gui", {
        "wait_s": "float, optional (default 40, 5-90) — how long to wait for the machine link to come up",
    }, "Start the FrED program on the machine's computer when it is not running, with the command "
       "the bridge owner configured (gui_command); you cannot choose what is started. Returns "
       "when the machine link is up, or with the end of the program's log when it did not come "
       "up. Starting the program moves nothing: every loop is stopped and both permissions are "
       "off until changed."),
    _action("close_gui", {
        "force": "bool, optional (default false) — close even though a loop is running",
    }, "Close the FrED program this bridge started. It stops every actuator and saves the "
       "session first. Refused while a loop is running unless force=true, and for a program "
       "somebody started by hand."),
    _action("emergency_stop", {},
            "Ask the machine to stop every actuator and clear any fault; allowed even with the "
            "teleop checkbox off. Check 'stopped' in the result: on a machine whose GUI does not "
            "support remote stop this returns an error with stopped=false after only zeroing the "
            "setpoints it was allowed to, and the operator must press stop at the machine."),
]

_EXTRA: Dict[str, Any] = {
    "device_class": "process_machine",
    "setpoint_limits": {
        name: {"min": s["min"], "max": s["max"], "unit": s["unit"],
               "resolution": 10 ** -s["decimals"], "gui_default": s["gui_default"]}
        for name, s in protocol.SETPOINTS.items()
    },
    "faults": list(protocol.FAULTS),
    "fault_limits": {"max_s": protocol.FAULT_MAX_S, "one_at_a_time": True,
                     "heartbeat_timeout_s": protocol.FAULT_HEARTBEAT_S,
                     "auto_clear_above_true_temperature_C": protocol.FAULT_T_MAX_C},
    "phases": list(protocol.PHASES),
    "telemetry_rate_hz": protocol.ROW_RATE_HZ,
    "status_fields": dict(protocol.NUMERIC_FIELDS),
    "live_rows": {"how": "not an action: a reader calls POST /api/devices/{id}/rows on ORION and the relay "
                         "asks this device to publish every telemetry row as it is logged",
                  "rate_hz_max": protocol.ROW_RATE_HZ},
}
if not _ACTION_HAS_READ_ONLY:
    _EXTRA["read_only_actions"] = list(READ_ONLY_ACTIONS)

CARD = cc.CapabilityCard(
    device_type=DEVICE_TYPE,
    model="FrED 3.0 (Raspberry Pi GUI + ESP32 control loops)",
    description=(
        "FrED 3.0 desktop fiber-extrusion machine: heated nozzle (temperature loop), extruder "
        "stepper (material feed), DC spooler (draws the fiber), cooling fans, a camera that "
        "measures fiber diameter. Through this bridge "
        "you can read 10 Hz telemetry, change five setpoints, label the fiber phase, switch the two "
        "permission buttons, inject one bounded physical fault at a time or run a whole fault "
        "experiment, start or close the machine's program, and press play or stop on four loops "
        "(temperature, spooler, extruder, fans). The open-loop PWM plays, the diameter loop, the "
        "loop modes and the PID gains stay with the operator at the machine."
    ),
    config={
        "host": cc.Config(str, required=True, placeholder="Raspberry Pi IP, or 'mock'"),
        "port": cc.Config(int, default=protocol.DEFAULT_PORT),
        "connect_timeout_s": cc.Config(float, default=5.0),
        "history_s": cc.Config(float, default=600.0),
        "gui_command": cc.Config(str, default="", placeholder="e.g. /home/pi/fred-venv/bin/python main.py"),
        "gui_cwd": cc.Config(str, default="", placeholder="folder of the FrED program"),
        "mock_time_scale": cc.Config(float, default=1.0),
        "mock_control_enabled": cc.Config(bool, default=True),
        "mock_faults_enabled": cc.Config(bool, default=True),
        "mock_legacy_server": cc.Config(bool, default=False),
        "stream_hosts": cc.Config(str, default="", placeholder="extra hosts that may receive live rows, comma-separated"),
        "video_fps": cc.Config(float, default=streaming.VIDEO_FPS,
                               placeholder="camera frames per second sent with the live rows while the camera feed runs; 0 = none"),
        "hidden_fields": cc.Config(str, default=privacy.DEFAULT,
                                   placeholder="withheld from the agent: 'ig' (laser gauge) and 'fault' (the machine's fault state), "
                                              "both by default; glob patterns; '' for none"),
    },
    actions=_ACTIONS,
    notes_for_agent=[
        "Remote control is limited to five setpoints: target_temperature_C, extrusion_motor_rpm, "
        "motor_setpoint_rpm (spooler), fan_duty_pct, target_diameter_mm. You cannot press "
        "play/stop, change loop modes, open-loop PWM values or PID gains; the operator does that "
        "at the machine. A setpoint only acts on a loop that is running: read loops_running in "
        "get_status, and expect set_setpoints to return a warning when the loop is stopped.",
        "Permissions are two buttons on the machine's screen, both OFF every time its program "
        "starts: 'Allow teleop / twin control' (needed by set_setpoints) and 'Allow fault "
        "injection' (needed by inject_fault). set_permissions switches them from here. A person "
        "at the machine has the last word: if they switch a button OFF, set_permissions is "
        "refused with operator_locked until they switch it on again; do not retry, tell the "
        "user. The machine also only obeys PCs on its allow-list (host_not_allowed). Leave the "
        "permissions as you found them when you finish.",
        "launch_gui starts the machine's program when get_status says the machine link is down. "
        "After a launch every loop is stopped and both permissions are off.",
        "To run a process yourself: set_permissions teleop=true, set_setpoints, start_loops "
        "['fans', 'temperature'], wait_for_temperature, then start_loops ['spooler', 'extruder']. "
        "The machine refuses the extruder while the nozzle is cold (nozzle_cold). What you start "
        "stops by itself after max_s (default 30 minutes) unless you call start_loops again, so "
        "a run you forget does not heat forever; get_status shows remote_stop_in_s. When you "
        "finish: stop_loops, and leave the fans on until the nozzle has cooled. Tell the user "
        "before you start heating: a person should know the machine is hot.",
        "For a fault experiment prefer start_fault_scenario over inject_fault plus polling: it "
        "records a baseline, holds the fault, clears it, records the recovery and returns the "
        "comparison. Poll fault_scenario_status no more than every few seconds.",
        "Setpoint values outside the ranges in 'restrictions' are rejected, not clamped. The "
        "machine rounds target_temperature_C and fan_duty_pct to integers and the other three to "
        "0.01; set_setpoints returns the values the machine applied.",
        "motor_setpoint_rpm is refused while the diameter loop is running, because the ESP32 then "
        "sets the spooler speed itself; change target_diameter_mm instead.",
        "Faults are real: inject_fault changes what the machine physically does. One fault at a "
        "time, at most 300 s. A fault ends when max_s passes, on clear_fault or emergency_stop, "
        "when the operator unticks the checkbox, when the bridge loses its connection to the "
        "machine, or when the real nozzle temperature passes 160 C. get_status shows the fault "
        "the machine reports ('fault') and why the last one ended ('last_fault_ended').",
        "During a fault, get_status shows the readings as the machine's controller sees them "
        "(thermistor_drift shifts temperature_C, encoder_missed shifts spooler_rpm). The unaltered "
        "values are logged as temperature_true_C and spooler_rpm_true, available through "
        "get_history 'fields'.",
        "The nozzle setpoint goes up to 130 C and the heater is slow (minutes, not seconds): set "
        "the temperature, then use wait_for_temperature instead of polling. Extruding through a "
        "cold nozzle jams the machine: do not raise extrusion_motor_rpm until the temperature is "
        "on target. The nozzle and fresh fiber burn; never tell anyone they are safe to touch.",
        "Telemetry is 10 Hz. Every reading carries data_age_s; when data_stale is true do not act "
        "on the numbers. null means no measurement (no fiber in view, sensor absent). "
        "diameter_camera_mm is the camera's fiber diameter; null when no fiber is in view.",
        "heater_duty_pct, spooler_duty_pct and fan_duty_pct are percent of full PWM. The "
        "closed-loop heater is capped at 15/255, about 5.9 %, so a small heater_duty_pct is normal.",
        "emergency_stop asks the machine to stop every actuator. After a successful stop the "
        "loops stay stopped until the operator presses play. If the result says stopped=false, "
        "nothing was stopped: tell the operator to press stop at the machine immediately.",
    ],
    restrictions=(
        [cc.Restriction.range("set_setpoints", name, s["min"], s["max"])
         for name, s in protocol.SETPOINTS.items()]
        + [
            cc.Restriction.range("wait_for_temperature", "timeout_s", 1, WAIT_MAX_TIMEOUT_S),
            cc.Restriction.range("wait_for_temperature", "target_C", 0, 130),
            cc.Restriction.range("inject_fault", "max_s", FAULT_MIN_S, protocol.FAULT_MAX_S),
            cc.Restriction.range("get_history", "max_points", 2, HISTORY_MAX_POINTS),
            cc.Restriction.forbid(
                "inject_fault",
                reason="inject_fault is refused while a fault is already active: one fault at a "
                       "time, call clear_fault first"),
            cc.Restriction.forbid(
                "set_setpoints", when={"motor_setpoint_rpm": "diameter loop running"},
                reason="motor_setpoint_rpm is refused by the machine while the diameter loop runs"),
            cc.Restriction.note(
                "set_setpoints needs the teleop permission and inject_fault the fault-injection "
                "permission; both are off at start. set_permissions can switch them, unless a "
                "person switched one off at the machine (operator_locked)."),
            cc.Restriction.range("start_fault_scenario", "fault_s", FAULT_MIN_S, protocol.FAULT_MAX_S),
            cc.Restriction.range("start_fault_scenario", "baseline_s", 0, SCENARIO_SIDE_MAX_S),
            cc.Restriction.range("start_fault_scenario", "recovery_s", 0, SCENARIO_SIDE_MAX_S),
            cc.Restriction.range("launch_gui", "wait_s", 5, GUI_START_MAX_S),
            cc.Restriction.note(
                "launch_gui runs only the command in this device's configuration; no action "
                "accepts a command, a path or arguments."),
            cc.Restriction.range("start_loops", "max_s", protocol.REMOTE_LOOPS_MIN_S,
                                 protocol.REMOTE_LOOPS_MAX_S),
            cc.Restriction.forbid(
                "start_loops", when={"loops": "extruder, with the nozzle more than 10 C under its setpoint"},
                reason="extruding through a cold nozzle jams the machine; the machine refuses it"),
            cc.Restriction.note(
                "start_loops covers the closed-loop temperature, the closed-loop spooler, the "
                "extruder and the fans. Open-loop PWM, the diameter loop, loop modes and PID gains "
                "are only at the machine."),
            cc.Restriction.note(
                "The nozzle works at up to 130 C and stays hot long after the setpoint is "
                "lowered or the machine is stopped."),
        ]
    ),
    extra=_EXTRA,
)

# Fail at import, where the plugin author sees it, not in front of the agent.
assert_valid_card(CARD.build(), source="card %r" % DEVICE_TYPE, expect_device_type=DEVICE_TYPE)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _bad(message: str) -> HandlerError:
    return HandlerError("invalid_params", message)


def _number(params: Dict[str, Any], key: str, lo: float, hi: float,
            default: Optional[float] = None, unit: str = "") -> Optional[float]:
    """One bounded numeric parameter. Out of range is an error, never a clamp."""
    raw = params.get(key)
    if raw is None:
        return default
    if isinstance(raw, bool):
        raise _bad("'%s' must be a number, got %r" % (key, raw))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise _bad("'%s' must be a number, got %r" % (key, raw)) from None
    if not math.isfinite(value):
        raise _bad("'%s' must be a finite number, got %r" % (key, raw))
    if not lo <= value <= hi:
        raise HandlerError(
            "out_of_range",
            "'%s' = %g is outside the allowed range [%g, %g]%s; nothing was sent to the machine"
            % (key, value, lo, hi, (" " + unit) if unit else ""))
    return value


_REFUSALS = (
    ("the operator turned", "operator_locked",
     "A person switched it off at the machine, so only they can switch it back on. Do not retry."),
    ("remote permission changes are disabled", "remote_permit_disabled",
     "This machine only accepts the buttons pressed at its screen."),
    ("remote play is disabled", "remote_loops_disabled",
     "This machine only accepts play pressed at its screen."),
    ("jams the machine", "nozzle_cold",
     "Start the temperature loop, use wait_for_temperature, then start the extruder."),
    ("the machine is not ready", "machine_not_ready",
     "The ESP32 or the camera is not connected at the machine; a person has to look."),
    ("at the machine; stop it there first", "operator_mode_conflict",
     "The operator is running that loop in open loop. It is not switched from here."),
    ("owns the spooler", "operator_mode_conflict",
     "The operator put the diameter section in closed loop, which drives the spooler."),
    ("control is off", "teleop_disabled",
     "Call set_permissions with teleop=true, or have the operator press 'Allow teleop / twin control'."),
    ("fault injection is off", "fault_injection_disabled",
     "Call set_permissions with fault_injection=true, or have the operator press 'Allow fault injection'."),
    ("is not allowed", "host_not_allowed",
     "The bridge PC's IP is not in TWIN_CONTROL_FROM on the machine's Raspberry Pi; the operator must add it."),
    ("diameter loop is running", "blocked_by_diameter_loop",
     "The ESP32 owns the spooler speed while the diameter loop runs; change target_diameter_mm instead."),
    ("not available on this fred", "unsupported_by_machine", ""),
)


def _refusal(what: str, reason: Any) -> HandlerError:
    reason = str(reason)
    code, hint = "refused_by_machine", ""
    for needle, c, h in _REFUSALS:
        if needle in reason.lower():
            code, hint = c, h
            break
    return HandlerError(code, ("The machine refused %s: %s. %s" % (what, reason, hint)).strip())


# ── Handler ───────────────────────────────────────────────────────────────────

@register_handler(DEVICE_TYPE)
class Fred3Handler(DeviceHandler):
    device_type = DEVICE_TYPE

    def __init__(self, config: Dict[str, Any]):
        self.config: Dict[str, Any] = dict(config)
        self._is_mock = str(self.config.get("host", "")).strip().lower() == "mock"
        self._link: Optional[TwinLinkClient] = None
        self._mock = None
        self._state_lock = threading.Lock()
        self._status_supported: Optional[bool] = None
        self._status_retry_at = 0.0
        self._stop_supported: Optional[bool] = None
        self._seen_connection = 0
        self._last_refusal: Optional[Dict[str, Any]] = None
        self._telemetry_at = 0.0
        self._recent_temperature_setpoint: Optional[Tuple[float, float]] = None
        self._launcher = GuiLauncher(
            "" if self._is_mock else str(self.config.get("gui_command") or ""),
            str(self.config.get("gui_cwd") or ""),
            default_log_path(str(self.config.get("id", "fred3"))))
        self._scenario: Optional[FaultScenario] = None
        self._scenario_lock = threading.Lock()
        self.stream_hosts = [h.strip() for h in str(self.config.get("stream_hosts") or "").replace(";", ",").split(",")
                             if h.strip()]
        self._stream: Optional[streaming.RowPublisher] = None
        self._stream_lock = threading.Lock()
        # What the agent never sees (privacy.py): the laser gauge by default.
        self._hidden = privacy.Hidden.from_config(self.config.get("hidden_fields", privacy.DEFAULT))
        self._actions = {
            "get_status": self._get_status,
            "get_history": self._get_history,
            "get_machine_info": self._get_machine_info,
            "set_setpoints": self._set_setpoints,
            "wait_for_temperature": self._wait_for_temperature,
            "set_phase": self._set_phase,
            "list_faults": self._list_faults,
            "inject_fault": self._inject_fault,
            "clear_fault": self._clear_fault,
            "emergency_stop": self._emergency_stop,
            "set_permissions": self._set_permissions,
            "start_loops": self._start_loops,
            "stop_loops": self._stop_loops,
            "start_fault_scenario": self._start_fault_scenario,
            "fault_scenario_status": self._fault_scenario_status,
            "stop_fault_scenario": self._stop_fault_scenario,
            "launch_gui": self._launch_gui,
            "close_gui": self._close_gui,
            # internal, not in the card: the ORION relay starts and stops live rows (streaming.py)
            "_stream_start": self._stream_start,
            "_stream_stop": self._stream_stop,
        }

    # ── construction ──────────────────────────────────────────────────────────

    @classmethod
    def from_device_config(cls, dev: dict, **kwargs):
        resolved: Dict[str, Any] = {}
        for key, spec in CARD.config.items():
            if key in dev and dev[key] is not None:
                resolved[key] = spec.coerce(dev[key])
            elif spec.default is not None:
                resolved[key] = spec.default
            elif spec.required:
                raise ValueError("%s: device config is missing required field %r "
                                 "(the Raspberry Pi's IP, or 'mock')" % (cls.__name__, key))
        resolved["id"] = dev.get("id", "fred3")
        return cls(resolved)

    @classmethod
    def config_schema(cls) -> Dict[str, Dict[str, Any]]:
        return CARD.config_schema()

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def connect(self) -> bool:
        """Open the link. Bounded: returns or raises within connect_timeout_s + ~3 s.

        On failure it raises, but the reader thread keeps retrying in the
        background, so the device comes up by itself when the machine's GUI is
        started later (``is_connected`` is what the dispatcher polls).
        """
        self.disconnect()
        host, port = str(self.config["host"]).strip(), int(self.config.get("port", protocol.DEFAULT_PORT))
        timeout = float(self.config.get("connect_timeout_s", 5.0))
        if self._is_mock:
            from .mock import MockFred3Server
            self._mock = MockFred3Server(
                control_enabled=bool(self.config.get("mock_control_enabled", True)),
                faults_enabled=bool(self.config.get("mock_faults_enabled", True)),
                legacy=bool(self.config.get("mock_legacy_server", False)),
                time_scale=float(self.config.get("mock_time_scale", 1.0)),
            ).start()
            host, port = "127.0.0.1", self._mock.port
        self._link = TwinLinkClient(host, port, connect_timeout_s=timeout,
                                    history_s=float(self.config.get("history_s", 600.0)))
        self._status_supported = self._stop_supported = None
        self._link.start()
        if not self._link.wait_connected(timeout + 0.5):
            detail = self._link.info().get("last_link_error") or "no answer"
            if self._launcher.configured:
                # The device is the bridge-side of the machine: it can start the
                # program, so it is usable (launch_gui) before the link is up.
                return True
            raise ConnectionError(
                "FrED 3.0 twin link not reachable at %s:%s within %.1f s (%s). Is the FrED GUI "
                "running on the Raspberry Pi? Still retrying in the background."
                % (host, port, timeout, detail))
        self._link.wait_first_row(2.0)      # nice to have, not required
        return True

    def disconnect(self) -> None:
        with self._stream_lock:
            pub, self._stream = self._stream, None
        if pub is not None:
            pub.stop("the bridge disconnected the device")
        with self._scenario_lock:
            scenario = self._scenario
        if scenario is not None and scenario.running():
            scenario.abort("the bridge disconnected")
            scenario.join(3.0)
        link, self._link = self._link, None
        if link is not None:
            if link.held_fault() is not None:
                try:
                    link.send({"fault": ""})        # do not leave a fault to the 6 s watchdog
                except LinkError:
                    pass
            link.stop()
        mock, self._mock = self._mock, None
        if mock is not None:
            mock.stop()

    @property
    def is_connected(self) -> bool:
        link = self._link
        if link is None:
            return False
        # With a launch command the bridge must keep dispatching while the
        # program is closed, or nobody could ask for it to be started. Every
        # other action then answers link_down by itself.
        return link.connected or self._launcher.configured

    # ── dispatch ──────────────────────────────────────────────────────────────

    def handle(self, action: str, params: Optional[dict] = None) -> dict:
        fn = self._actions.get(action)
        if fn is None:
            raise ValueError("fred3: unknown action %r; available: %s"
                             % (action, ", ".join(self._actions)))
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise _bad("params must be an object, got %s" % type(params).__name__)
        return self._hidden.strip(fn(params))

    def is_movement_action(self, action: str) -> bool:
        return action in MOVEMENT_ACTIONS

    def get_telemetry(self) -> Optional[Dict[str, Any]]:
        """Small live snapshot for the bridge UI. Polled at ~10 Hz, answers at 1 Hz."""
        link = self._link
        if link is None or not link.connected:
            return None
        now = time.monotonic()
        if now - self._telemetry_at < TELEMETRY_PERIOD_S:
            return None
        row, age = link.latest()
        if row is None:
            return None
        self._telemetry_at = now
        keys = self._hidden.names(("temperature_C", "temperature_setpoint_C", "spooler_rpm", "extruder_rpm",
                                   "fan_duty_pct", "diameter_camera_mm", "diameter_ig_mm", "fault", "phase"))
        out = {k: protocol.field_value(row, k) for k in keys}
        out["data_age_s"] = round(age, 2)
        return self._hidden.strip(out)

    def device_identity(self) -> Dict[str, Any]:
        link = self._link
        if link is None:
            return {}
        meta, stamp = link.meta()
        out = {k: meta[k] for k in ("machine", "gui", "controller") if isinstance(meta.get(k), str)}
        if stamp:
            out["session_stamp"] = stamp
        return out

    def capability_card(self) -> dict:
        context: Dict[str, Any] = {"connected": False}
        try:
            context = {"connected": self.is_connected, "host": str(self.config.get("host", "")),
                       "port": int(self.config.get("port", protocol.DEFAULT_PORT)),
                       "id": str(self.config.get("id", "")), "mock": self._is_mock}
            card = self._hidden.strip(CARD.build(context))
            notes = card.get("notes_for_agent")
            if isinstance(notes, list):
                if not self._hidden.is_hidden("diameter_ig_mm"):
                    notes.append("diameter_ig_mm is the Keyence IG-028 laser gauge's fiber diameter, only when "
                                 "ig_connected; ig_age_s is the age of that reading.")
                if self._hidden.fault:
                    card["notes_for_agent"] = self._notes_without_fault_state(notes)
            return card
        except Exception:                       # must never raise (HANDLERS.md 4.4)
            return {"device_type": DEVICE_TYPE, "actions": [a for a in self._actions if not a.startswith("_")],
                    "action_schemas": {}, **context}

    @staticmethod
    def _notes_without_fault_state(notes: List[str]) -> List[str]:
        """The static notes promise 'fault', 'last_fault_ended' and the *_true columns; when the
        fault state is hidden, say instead that the machine's fault state is not reported."""
        out: List[str] = []
        for note in notes:
            if "get_status shows the fault" in note:
                note = note.split(" get_status shows the fault")[0] + (
                    " This device does not report the machine's fault state (no 'fault' field, no "
                    "fault events): judge the process from the measurements.")
            elif note.startswith("During a fault, get_status shows the readings"):
                note = note.split(" The unaltered")[0]
            out.append(note)
        return out

    # ── plumbing ──────────────────────────────────────────────────────────────

    def _require_link(self) -> TwinLinkClient:
        link = self._link
        if link is None or not link.connected:
            hint = (" The machine's program is not running: call launch_gui to start it."
                    if self._launcher.configured else "")
            raise HandlerError("link_down", "Not connected to the FrED 3.0 twin link; nothing was sent." + hint)
        with self._state_lock:
            made = link.info()["connections_made"]
            if made != self._seen_connection:       # new connection: the GUI may be a new version
                self._seen_connection = made
                self._status_supported = self._stop_supported = None
        return link

    def _request(self, link: TwinLinkClient, payload: Dict[str, Any], what: str,
                 timeout: float = REQUEST_TIMEOUT_S) -> Dict[str, Any]:
        """Send a request; a refusal, a timeout and a dropped link are all errors."""
        try:
            reply = link.request(payload, timeout)
        except LinkTimeout:
            raise HandlerError(
                "machine_timeout",
                "The machine did not answer %s within %.1f s. It is unknown whether it was applied; "
                "check get_status." % (what, timeout)) from None
        except LinkError as exc:
            raise HandlerError("link_down", "Could not complete %s: %s" % (what, exc)) from None
        if "refused" in reply:
            with self._state_lock:
                self._last_refusal = {"what": what, "reason": str(reply["refused"]),
                                      "mono": time.monotonic()}
            raise _refusal(what, reply["refused"])
        return reply

    def _fresh_row(self, link: TwinLinkClient) -> Tuple[Dict[str, Any], float]:
        row, age = link.latest()
        if row is None:
            raise HandlerError("no_telemetry", "Connected, but the machine has not sent a telemetry "
                                               "row yet. Try again in a second.")
        return row, age

    def _wait_row(self, link: TwinLinkClient, predicate, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            row, age = link.latest()
            if row is not None and age < STALE_AFTER_S and predicate(row):
                return True
            time.sleep(0.05)
        return False

    def _permissions(self, link: TwinLinkClient) -> Dict[str, Any]:
        """Operator toggles, when the machine's GUI answers ``status``."""
        now = time.monotonic()
        ack: Optional[Dict[str, Any]] = None
        if self._status_supported is not False or now >= self._status_retry_at:
            try:
                reply = link.request({"status": True}, STATUS_TIMEOUT_S)
                if isinstance(reply.get("status_ack"), dict):
                    ack = reply["status_ack"]
                    self._status_supported = True
            except LinkTimeout:
                self._status_supported = False
                self._status_retry_at = now + STATUS_RETRY_S
            except LinkError:
                pass
        if ack is not None:
            out: Dict[str, Any] = {
                "teleop_enabled": ack.get("control_enabled"),
                "fault_injection_enabled": ack.get("faults_enabled"),
                "source": "reported by the machine",
            }
            if "remote_permit" in ack:              # GUI builds that accept set_permissions
                out["can_be_set_remotely"] = bool(ack.get("remote_permit"))
                locked = ack.get("operator_locked") or []
                out["operator_locked"] = [{"control": "teleop", "faults": "fault_injection"}.get(k, k)
                                          for k in locked]
            if "remote_loops" in ack:               # GUI builds that accept start_loops
                out["can_start_loops_remotely"] = bool(ack.get("remote_loops"))
                out["loops_started_remotely"] = list(ack.get("remote_started") or [])
                out["remote_stop_in_s"] = ack.get("remote_stop_in_s")
        else:
            out = {
                "teleop_enabled": None, "fault_injection_enabled": None,
                "source": "unknown: this machine's GUI does not answer 'status'. The only way to "
                          "find out is to try the command; a refusal names the missing permission.",
            }
        with self._state_lock:
            last = self._last_refusal
        if last is not None:
            out["last_refusal"] = {"what": last["what"], "reason": last["reason"],
                                   "s_ago": round(now - last["mono"], 1)}
        out["_ack"] = ack
        return out

    # ── observe ───────────────────────────────────────────────────────────────

    def _get_status(self, params: Dict[str, Any]) -> Dict[str, Any]:
        if self._launcher.configured and not (self._link is not None and self._link.connected):
            return {"status": "ok", "machine_link": "down", "program": self._launcher.info(),
                    "warnings": ["The machine's program is not running, so there is no telemetry and "
                                 "nothing can be commanded. Call launch_gui to start it."]}
        link = self._require_link()
        permissions = self._permissions(link)
        ack = permissions.pop("_ack")
        row, age = self._fresh_row(link)        # after the status round trip: newest row
        out: Dict[str, Any] = {"status": "ok", "data_age_s": round(age, 2),
                               "data_stale": age > STALE_AFTER_S}
        out.update(protocol.condense(row))
        if self._hidden.fault:                  # the machine's fault state is not for the agent
            out.pop("fault", None)
        out["permissions"] = permissions
        if ack is not None and isinstance(ack.get("loops"), dict):
            out["loops_reported_by_machine"] = ack["loops"]
        out["fault_held_by_bridge"] = self._hidden.without_name(link.held_fault())
        if not self._hidden.fault:
            out["last_fault_ended"] = link.last_fault_end()
        with self._scenario_lock:
            scenario = self._scenario
        if scenario is not None and scenario.running():
            snap = scenario.snapshot()
            out["fault_scenario"] = self._hidden.without_name(
                {k: snap.get(k) for k in ("state", "fault", "step", "remaining_s")})
        if self._launcher.configured:
            out["program"] = self._launcher.info()
        meta, stamp = link.meta()
        out["session_stamp"] = stamp
        if self._is_mock:
            out["mock"] = True
        warnings: List[str] = []
        if out["data_stale"]:
            warnings.append("Telemetry is %.1f s old: the machine stopped streaming. Do not act on "
                            "these values." % age)
        if out["esp32_connected"] is False:
            warnings.append("The machine reports its ESP32 controller is NOT connected: readings "
                            "are frozen and setpoints do not reach the actuators.")
        if out["esp32_comm_fault"]:
            warnings.append("The ESP32 reports a communication fault (it is in its safe state).")
        if all(v is False for v in out["loops_running"].values()):
            warnings.append("No loop is running: setpoints have no effect until a loop is started "
                            "(start_loops, or play at the machine).")
        if warnings:
            out["warnings"] = warnings
        return out

    def _get_history(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        window = float(link.history_s)
        seconds = _number(params, "seconds", 1.0, window, HISTORY_DEFAULT_S, "s")
        max_points = int(_number(params, "max_points", 2, HISTORY_MAX_POINTS, HISTORY_DEFAULT_POINTS))
        fields = params.get("fields")
        if fields is None:
            fields = self._hidden.names(protocol.HISTORY_DEFAULT_FIELDS)
        if (not isinstance(fields, (list, tuple)) or not fields
                or not all(isinstance(f, str) and f for f in fields)):
            raise _bad("'fields' must be a non-empty list of field names")
        fields = list(dict.fromkeys(fields))
        if len(fields) > HISTORY_MAX_FIELDS:
            raise _bad("'fields' has %d names; the limit is %d" % (len(fields), HISTORY_MAX_FIELDS))
        self._fresh_row(link)
        samples = [(age, row) for age, row in link.history(seconds)
                   if not protocol.text(row.get("event"))]      # event rows duplicate a sample
        available = len(samples)
        if available > max_points:
            step = (available - 1) / float(max_points - 1)
            picked = sorted({int(round(i * step)) for i in range(max_points)} | {available - 1})
            samples = [samples[i] for i in picked]
        latest_row, _ = link.latest()
        unknown = [f for f in fields
                   if self._hidden.is_hidden(f)
                   or (f not in protocol.NUMERIC_FIELDS and f not in protocol.LOOP_FLAGS
                       and f not in protocol.TEXT_FIELDS and f not in (latest_row or {}))]
        out: Dict[str, Any] = {
            "status": "ok",
            "seconds_requested": seconds,
            "seconds_covered": round(samples[0][0] - samples[-1][0], 1) if samples else 0.0,
            "rows_available": available,
            "points": len(samples),
            "seconds_ago": [round(age, 2) for age, _ in samples],
            "series": {f: [None if f in unknown else protocol.field_value(row, f) for _, row in samples]
                       for f in fields},
            "events": self._hidden.events(link.events(seconds))[-30:],
        }
        if unknown:
            out["unknown_fields"] = unknown
            out["warnings"] = ["These fields are not available from this device and came back as null: "
                               + ", ".join(unknown)]
        return out

    def _get_machine_info(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        meta, stamp = link.meta()
        columns = meta.pop("columns", None)
        if isinstance(columns, list):
            columns = self._hidden.names(columns)
            meta["column_count"] = len(columns)
            if params.get("include_columns"):
                meta["columns"] = columns

        def feature(flag: Optional[bool]) -> str:
            return "unknown (not tried yet)" if flag is None else ("yes" if flag else "no (timed out)")

        return {
            "status": "ok",
            "session_stamp": stamp,
            "machine_meta": meta,
            "link": dict(link.info(), host=str(self.config.get("host")),
                         port=int(self.config.get("port", protocol.DEFAULT_PORT)), mock=self._is_mock),
            "machine_answers": {"stop": feature(self._stop_supported),
                                "status": feature(self._status_supported)},
            "setpoint_limits": _EXTRA["setpoint_limits"],
            "telemetry_rate_hz": protocol.ROW_RATE_HZ,
            "live_rows": self._live_rows_status(),
            "hidden_fields": self._hidden.describe(),
        }

    def _wait_for_temperature(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        row, _ = self._fresh_row(link)
        target = _number(params, "target_C", 0.0, 130.0, None, "C")
        tolerance = _number(params, "tolerance_C", 0.2, 20.0, WAIT_DEFAULT_TOLERANCE_C, "C")
        timeout = _number(params, "timeout_s", 1.0, WAIT_MAX_TIMEOUT_S, WAIT_DEFAULT_TIMEOUT_S, "s")
        hold = _number(params, "hold_s", 0.0, 60.0, 0.0, "s")
        target_source = "target_C parameter"
        if target is None:
            # A row sent just before a set_setpoints ack still carries the old
            # setpoint, so a value this bridge applied moments ago wins.
            with self._state_lock:
                recent = self._recent_temperature_setpoint
            if recent is not None and time.monotonic() - recent[1] < 3.0:
                target = recent[0]
            else:
                target = protocol.num(row.get("target_temperature_C"))
            target_source = "current temperature setpoint"
            if target is None:
                raise _bad("no 'target_C' given and the machine reports no temperature setpoint")

        start = time.monotonic()
        in_band_since: Optional[float] = None
        reached, reason, temperature = False, "timeout", None
        while True:
            now = time.monotonic()
            if not link.connected:
                reason = "link to the machine lost while waiting"
                break
            row, age = link.latest()
            temperature = protocol.num((row or {}).get("temperature_filtered_C"))
            if row is None or age > STALE_AFTER_S or temperature is None:
                in_band_since = None
                if now - start > 5.0 and (row is None or age > 5.0):
                    reason = "the machine stopped sending telemetry"
                    break
            elif abs(temperature - target) <= tolerance:
                in_band_since = in_band_since if in_band_since is not None else now
                if now - in_band_since >= hold:
                    reached, reason = True, "in band"
                    break
            else:
                in_band_since = None
            if now - start >= timeout:
                break
            time.sleep(0.1)

        out: Dict[str, Any] = {
            "status": "ok", "reached": reached, "reason": reason,
            "temperature_C": temperature, "target_C": target, "target_source": target_source,
            "tolerance_C": tolerance, "hold_s": hold, "timeout_s": timeout,
            "elapsed_s": round(time.monotonic() - start, 1),
        }
        row, _ = link.latest()
        if row is not None:
            if not self._hidden.fault:
                out["fault"] = protocol.text(row.get("fault"))
            if not reached and protocol.flag(row.get("device_started")) is False:
                out["warnings"] = ["The temperature closed loop is not running, so the heater is "
                                   "not following the setpoint. The operator must press play."]
        return out

    # ── act ───────────────────────────────────────────────────────────────────

    def _set_setpoints(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        if isinstance(params.get("setpoints"), dict):       # tolerate {"setpoints": {...}}
            params = params["setpoints"]
        unknown = [k for k in params if k not in protocol.SETPOINTS]
        if unknown:
            raise _bad("%s cannot be set remotely. Settable: %s. Loop start/stop, PID gains and "
                       "open-loop PWM are operator-only." % (", ".join(map(str, unknown)),
                                                             ", ".join(protocol.SETPOINTS)))
        requested: Dict[str, float] = {}
        for name, spec in protocol.SETPOINTS.items():
            value = _number(params, name, spec["min"], spec["max"], None, spec["unit"])
            if value is not None:
                requested[name] = value
        if not requested:
            raise _bad("nothing to set: give at least one of " + ", ".join(protocol.SETPOINTS))

        reply = self._request(link, {"set": requested}, "the setpoint change")
        applied = reply.get("ack")
        if not isinstance(applied, dict):
            raise HandlerError("protocol_error", "Unexpected reply to the setpoint change: %r" % (reply,))
        out: Dict[str, Any] = {"status": "ok", "requested": requested, "applied": applied}
        got_t = protocol.num(applied.get("target_temperature_C"))
        if got_t is not None:
            with self._state_lock:
                self._recent_temperature_setpoint = (got_t, time.monotonic())
        adjusted = {}
        for name, value in requested.items():
            got = protocol.num(applied.get(name))
            if got is None or abs(got - value) > 1e-9:
                adjusted[name] = {"requested": value, "applied": applied.get(name)}
        if adjusted:
            out["machine_adjusted"] = adjusted
        warnings: List[str] = []
        row, age = link.latest()
        if row is not None and age < STALE_AFTER_S:
            for name in requested:
                spec = protocol.SETPOINTS[name]
                if protocol.flag(row.get(spec["loop_flag"])) is False:
                    warnings.append("%s was stored, but the %s is not running, so it has no effect "
                                    "until the operator presses play at the machine."
                                    % (name, spec["loop_name"]))
        if warnings:
            out["warnings"] = warnings
        return out

    def _set_phase(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        phase = params.get("phase")
        if phase not in protocol.PHASES:
            raise _bad("'phase' must be one of: %s (got %r)" % (", ".join(protocol.PHASES), phase))
        note = params.get("note") or ""
        if not isinstance(note, str):
            raise _bad("'note' must be a string")
        if len(note) > protocol.PHASE_NOTE_MAX_CHARS:
            raise _bad("'note' is %d characters; the machine keeps at most %d"
                       % (len(note), protocol.PHASE_NOTE_MAX_CHARS))
        reply = self._request(link, {"phase": phase, "note": note}, "the phase label")
        if reply.get("phase_ack") != phase:
            raise HandlerError("protocol_error", "Unexpected reply to the phase label: %r" % (reply,))
        return {"status": "ok", "phase": reply["phase_ack"], "note": reply.get("note", "")}

    def _list_faults(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._link
        active = None
        held = None
        if link is not None and link.connected:
            row, age = link.latest()
            if row is not None and age < STALE_AFTER_S:
                active = protocol.text(row.get("fault"))
            held = link.held_fault()
        out: Dict[str, Any] = {
            "status": "ok",
            "faults": [dict(name=name, **spec) for name, spec in protocol.FAULTS.items()],
            "rules": {
                "one_at_a_time": True,
                "max_s": protocol.FAULT_MAX_S,
                "default_s": FAULT_DEFAULT_S,
                "needs": "operator checkbox 'Allow fault injection' at the machine",
                "clears_when": [
                    "max_s has passed",
                    "clear_fault or emergency_stop is called",
                    "the operator unticks 'Allow fault injection'",
                    "the bridge loses its connection to the machine (or stops its %g s heartbeat)"
                    % protocol.FAULT_HEARTBEAT_S,
                    "the real nozzle temperature passes %g C" % protocol.FAULT_T_MAX_C,
                ],
            },
            "held_by_bridge": self._hidden.without_name(held),
        }
        if not self._hidden.fault:
            out["active_on_machine"] = active
        return out

    def _inject_fault(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        name = params.get("fault")
        if name not in protocol.FAULTS:
            raise _bad("'fault' must be one of: %s (got %r)" % (", ".join(protocol.FAULTS), name))
        max_s = _number(params, "max_s", FAULT_MIN_S, protocol.FAULT_MAX_S, FAULT_DEFAULT_S, "s")
        row, age = link.latest()
        active = protocol.text(row.get("fault")) if row is not None and age < STALE_AFTER_S else None
        held = link.held_fault()
        if active or held:
            raise HandlerError(
                "fault_already_active",
                "Fault %r is already active on the machine; only one at a time. Call clear_fault "
                "first. Nothing was sent." % (active or held["name"]))
        reply = self._request(link, {"fault": name, "max_s": max_s}, "the fault injection")
        if reply.get("fault_ack") != name:
            raise HandlerError("protocol_error", "Unexpected reply to the fault injection: %r" % (reply,))
        link.hold_fault(name, max_s)
        confirmed = self._wait_row(link, lambda r: protocol.text(r.get("fault")) == name, CONFIRM_S)
        out: Dict[str, Any] = {
            "status": "ok", "fault": name, "max_s": max_s,
            "confirmed_in_telemetry": confirmed,
            "effect": protocol.FAULTS[name]["effect"],
            "expect": protocol.FAULTS[name]["expect"],
            "note": "The fault is physically active now and clears itself after max_s. Call "
                    "clear_fault to end it sooner.",
        }
        if not confirmed:
            out["warnings"] = ["The machine acknowledged the fault but its telemetry does not show "
                               "it yet; check %s in get_status."
                               % ("fault_held_by_bridge" if self._hidden.fault else "'fault'")]
        return out

    def _clear_fault(self, params: Dict[str, Any]) -> Dict[str, Any]:
        self._abort_scenario("clear_fault was called")
        link = self._require_link()
        row, age = link.latest()
        before = protocol.text(row.get("fault")) if row is not None else None
        held = link.held_fault()
        try:
            reply = self._request(link, {"fault": ""}, "clearing the fault")
        except HandlerError as exc:
            # Stop the heartbeat regardless, so the machine's own watchdog ends the fault.
            link.release_fault("clear_fault failed; heartbeat stopped")
            raise HandlerError(
                exc.error_code,
                "%s The bridge stopped its heartbeat, so the machine drops the fault by itself "
                "within about %g s." % (exc, protocol.FAULT_HEARTBEAT_S)) from None
        link.release_fault("cleared by clear_fault")
        if reply.get("fault_ack") != "":
            raise HandlerError("protocol_error", "Unexpected reply to clearing the fault: %r" % (reply,))
        confirmed = self._wait_row(link, lambda r: not protocol.text(r.get("fault")), CONFIRM_S)
        return {"status": "ok", "cleared": before or (held or {}).get("name"),
                "was_active": bool(before or held), "confirmed_in_telemetry": confirmed}

    def _emergency_stop(self, params: Dict[str, Any]) -> Dict[str, Any]:
        self._abort_scenario("emergency_stop was called")
        link = self._require_link()
        why_fallback = ""
        try:
            reply = link.request({"stop": True}, STOP_TIMEOUT_S)
            if reply.get("stop_ack"):
                self._stop_supported = True
                link.release_fault("emergency_stop")
                loops: Dict[str, Any] = {}
                # Rows already in flight still show the old state; look for a stopped one.
                stopped_seen = self._wait_row(
                    link, lambda r: all(protocol.flag(r.get(c)) is False
                                        for c in protocol.LOOP_FLAGS.values())
                    and not protocol.text(r.get("fault")), CONFIRM_S)
                row, _ = link.latest()
                if row is not None:
                    loops = {k: protocol.flag(row.get(c)) for k, c in protocol.LOOP_FLAGS.items()}
                out: Dict[str, Any] = {
                    "status": "ok", "stopped": True, "method": "machine stop command",
                    "confirmed_in_telemetry": stopped_seen, "loops_running": loops,
                    "note": "The machine acknowledged the stop: every actuator off, faults cleared. "
                            "Loops stay stopped until the operator presses play at the machine. "
                            "The nozzle is still hot.",
                }
                if not stopped_seen:
                    out["warnings"] = ["The machine acknowledged the stop, but telemetry still shows "
                                       "a loop running or a fault active. Ask the operator to check."]
                return out
            why_fallback = "the machine refused the stop command: %s" % reply.get("refused", reply)
        except LinkTimeout:
            self._stop_supported = False
            why_fallback = ("the machine did not answer the stop command within %.1f s (its GUI "
                            "version does not support remote stop)" % STOP_TIMEOUT_S)
        except LinkError as exc:
            raise HandlerError(
                "link_down",
                "ACTUATORS WERE NOT STOPPED: the link to the machine is down (%s). The operator "
                "must press stop at the machine." % exc) from None

        # Fallback: no real stop available. Do what the protocol allows and say so.
        link.release_fault("emergency_stop (fallback)")
        fault_cleared = False
        try:
            fault_cleared = link.request({"fault": ""}, REQUEST_TIMEOUT_S).get("fault_ack") == ""
        except LinkError:
            pass
        zeroed: Dict[str, Any] = {}
        not_zeroed: Dict[str, str] = {}
        for name in FALLBACK_ZERO:             # one request each: a refusal must not block the others
            try:
                reply = link.request({"set": {name: 0}}, REQUEST_TIMEOUT_S)
            except LinkTimeout:
                not_zeroed[name] = "no reply from the machine"
                continue
            except LinkError as exc:
                not_zeroed[name] = str(exc)
                continue
            if isinstance(reply.get("ack"), dict) and name in reply["ack"]:
                zeroed[name] = reply["ack"][name]
            else:
                not_zeroed[name] = str(reply.get("refused", reply))
        message = (
            "ACTUATORS WERE NOT STOPPED: %s. The operator must press stop at the machine now. "
            "Fallback done: %s; %s. A zero setpoint is not a stop: loops keep running, any "
            "open-loop PWM is unchanged, the fans were left as they were and the nozzle is hot."
            % (why_fallback,
               ("setpoints zeroed: " + ", ".join(zeroed)) if zeroed else "no setpoint could be zeroed",
               "fault cleared" if fault_cleared else "fault clear not confirmed"))
        return {
            "status": "error", "error_code": "stop_not_performed", "error": message,
            "stopped": False, "operator_action_required": "press stop at the machine",
            "fallback": {"fault_cleared": fault_cleared, "setpoints_zeroed": zeroed,
                         "setpoints_not_zeroed": not_zeroed},
        }

    # ── permissions ───────────────────────────────────────────────────────────

    def _send_permit(self, link: TwinLinkClient, wanted: Dict[str, bool]) -> Dict[str, Any]:
        try:
            reply = link.request({"permit": wanted}, REQUEST_TIMEOUT_S)
        except LinkTimeout:
            raise HandlerError(
                "unsupported_by_machine",
                "The machine did not answer the permission request: its program is a version "
                "without remote permissions. The operator must press the button at the machine.") from None
        except LinkError as exc:
            raise HandlerError("link_down", "Could not change the permissions: %s" % exc) from None
        if "refused" in reply:
            with self._state_lock:
                self._last_refusal = {"what": "the permission change", "reason": str(reply["refused"]),
                                      "mono": time.monotonic()}
            raise _refusal("the permission change", reply["refused"])
        ack = reply.get("permit_ack")
        if not isinstance(ack, dict):
            raise HandlerError("protocol_error", "Unexpected reply to the permission change: %r" % (reply,))
        return ack

    def _set_permissions(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        unknown = sorted(set(params) - {"teleop", "fault_injection"})
        if unknown:
            raise _bad("unknown parameter(s): %s. Use teleop and/or fault_injection." % ", ".join(unknown))
        wanted: Dict[str, bool] = {}
        for name, key in (("teleop", "control"), ("fault_injection", "faults")):
            if params.get(name) is not None:
                if not isinstance(params[name], bool):
                    raise _bad("'%s' must be true or false (got %r)" % (name, params[name]))
                wanted[key] = params[name]
        if not wanted:
            raise _bad("give teleop and/or fault_injection (true or false)")
        if wanted.get("faults") is False:
            self._abort_scenario("fault injection was switched off")
            link.release_fault("fault injection switched off")
        ack = self._send_permit(link, wanted)
        return {"status": "ok", "teleop_enabled": ack.get("control_enabled"),
                "fault_injection_enabled": ack.get("faults_enabled"),
                "note": "The buttons on the machine's screen show the same state. A person at the "
                        "machine can switch them off at any time."}

    # ── fault scenario ────────────────────────────────────────────────────────

    def _abort_scenario(self, reason: str) -> bool:
        with self._scenario_lock:
            scenario = self._scenario
        if scenario is None or not scenario.running():
            return False
        scenario.abort(reason)
        scenario.join(3.0)
        return True

    def _start_fault_scenario(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        name = params.get("fault")
        if name not in protocol.FAULTS:
            raise _bad("'fault' must be one of: %s (got %r)" % (", ".join(protocol.FAULTS), name))
        fault_s = _number(params, "fault_s", FAULT_MIN_S, protocol.FAULT_MAX_S, FAULT_DEFAULT_S, "s")
        baseline_s = _number(params, "baseline_s", 0, SCENARIO_SIDE_MAX_S, SCENARIO_BASELINE_DEFAULT_S, "s")
        recovery_s = _number(params, "recovery_s", 0, SCENARIO_SIDE_MAX_S, SCENARIO_RECOVERY_DEFAULT_S, "s")
        enable = params.get("enable_permission", True)
        if not isinstance(enable, bool):
            raise _bad("'enable_permission' must be true or false")
        row, age = self._fresh_row(link)
        if age > STALE_AFTER_S:
            raise HandlerError("no_telemetry", "Telemetry is %.1f s old; a scenario would record nothing." % age)
        active = protocol.text(row.get("fault"))
        held = link.held_fault()
        if active or held:
            raise HandlerError("fault_already_active",
                               "Fault %r is active; call clear_fault first. Nothing was started."
                               % (active or held["name"]))
        switched_on = {"value": False}

        def before() -> Dict[str, Any]:
            permissions = self._permissions(link)
            if permissions.get("fault_injection_enabled") is False and enable:
                self._send_permit(link, {"faults": True})
                switched_on["value"] = True
                return {"fault_injection": "switched on for this run"}
            return {"fault_injection": "left as it was"}

        def after() -> None:
            if switched_on["value"]:
                self._send_permit(link, {"faults": False})

        def inject(max_s: float) -> Dict[str, Any]:
            out = self._inject_fault({"fault": name, "max_s": min(max_s, protocol.FAULT_MAX_S)})
            return {"confirmed_in_telemetry": out.get("confirmed_in_telemetry"), "expect": out.get("expect")}

        def clear() -> None:
            reply = link.request({"fault": ""}, REQUEST_TIMEOUT_S)
            link.release_fault("fault scenario step ended")
            if "refused" in reply:
                raise HandlerError("refused_by_machine", str(reply["refused"]))

        def active_fault() -> Optional[str]:
            latest, latest_age = link.latest()
            if latest is None or latest_age > STALE_AFTER_S:
                return None
            return protocol.text(latest.get("fault"))

        with self._scenario_lock:
            if self._scenario is not None and self._scenario.running():
                raise HandlerError("scenario_running",
                                   "A fault scenario is already running (%s). Read fault_scenario_status "
                                   "or call stop_fault_scenario." % self._scenario.fault)
            self._scenario = FaultScenario(
                fault=name, baseline_s=baseline_s, fault_s=fault_s, recovery_s=recovery_s,
                inject=inject, clear=clear, before=before, after=after,
                rows_since=lambda seconds: [r for _, r in link.history(seconds)],
                field_value=protocol.field_value, active_fault=active_fault).start()
        loops = {k: protocol.flag(row.get(c)) for k, c in protocol.LOOP_FLAGS.items()}
        out: Dict[str, Any] = {
            "status": "ok", "started": True, "fault": name,
            "plan_s": {"baseline": baseline_s, "fault": fault_s, "recovery": recovery_s},
            "total_s": baseline_s + fault_s + recovery_s,
            "expect": protocol.FAULTS[name]["expect"],
            "note": "Running in the background. Read fault_scenario_status every few seconds; "
                    "stop_fault_scenario, clear_fault or emergency_stop end it.",
        }
        if all(v is False for v in loops.values()):
            out["warnings"] = ["No loop is running on the machine: the fault will be injected but "
                               "nothing will change in the readings. An operator must press play first."]
        return out

    def _fault_scenario_status(self, params: Dict[str, Any]) -> Dict[str, Any]:
        with self._scenario_lock:
            scenario = self._scenario
        if scenario is None:
            return {"status": "ok", "state": "none",
                    "note": "No fault scenario has run since the bridge connected to this machine."}
        out = scenario.snapshot()
        out["status"] = "ok"
        return out

    def _stop_fault_scenario(self, params: Dict[str, Any]) -> Dict[str, Any]:
        stopped = self._abort_scenario("stop_fault_scenario was called")
        with self._scenario_lock:
            scenario = self._scenario
        out: Dict[str, Any] = {"status": "ok", "was_running": stopped}
        if scenario is not None:
            snap = scenario.snapshot()
            out["scenario"] = {k: snap.get(k) for k in ("state", "fault", "notes")}
        return out

    # ── the machine's program ─────────────────────────────────────────────────

    def _launch_gui(self, params: Dict[str, Any]) -> Dict[str, Any]:
        wait_s = _number(params, "wait_s", 5, GUI_START_MAX_S, GUI_START_DEFAULT_S, "s")
        link = self._link
        if link is None:
            raise HandlerError("link_down", "The device is not started on the bridge.")
        if link.connected:
            return {"status": "ok", "already_running": True, "connected": True,
                    "program": self._launcher.info(),
                    "note": "The machine's program is already running; nothing was started."}
        if not self._launcher.configured:
            raise HandlerError(
                "not_configured",
                "This device has no gui_command, so the bridge cannot start the machine's program. "
                "Start it at the machine, or have the bridge owner add gui_command and gui_cwd to "
                "the device configuration.")
        try:
            started = self._launcher.start()
        except LauncherError as exc:
            raise HandlerError("launch_failed", "The machine's program could not be started: %s" % exc) from None
        began = time.monotonic()
        while time.monotonic() - began < wait_s:
            if link.wait_connected(0.5):
                break
            if self._launcher.exit_code() is not None:
                break
        waited = round(time.monotonic() - began, 1)
        out: Dict[str, Any] = {"status": "ok", "started": bool(started.get("started")),
                               "connected": link.connected, "waited_s": waited,
                               "program": self._launcher.info()}
        if link.connected:
            link.wait_first_row(3.0)
            out["note"] = ("The machine's program is up. Every loop is stopped and both permissions "
                           "are off; an operator presses play at the machine to start a process.")
            return out
        code = self._launcher.exit_code()
        reason = ("the program exited with code %s" % code) if code is not None else (
            "the machine link did not come up within %.0f s (the program is still starting, or it "
            "is running without its twin link)" % wait_s)
        return {**out, "status": "error", "error_code": "launch_failed",
                "error": "The machine's program was started but is not usable: %s." % reason,
                "log_tail": self._launcher.log_tail()}

    def _close_gui(self, params: Dict[str, Any]) -> Dict[str, Any]:
        force = params.get("force", False)
        if not isinstance(force, bool):
            raise _bad("'force' must be true or false")
        if not self._launcher.configured:
            raise HandlerError("not_configured", "This device has no gui_command; the bridge does not "
                                                 "manage the machine's program.")
        link = self._link
        if link is not None and link.connected and not force:
            row, age = link.latest()
            if row is not None and age < STALE_AFTER_S:
                running = [k for k, c in protocol.LOOP_FLAGS.items() if protocol.flag(row.get(c))]
                if running:
                    raise HandlerError(
                        "loops_running",
                        "Not closed: these loops are running: %s. Closing the program stops them "
                        "all. Call emergency_stop first, or close_gui with force=true."
                        % ", ".join(running))
        self._abort_scenario("the machine's program is being closed")
        try:
            result = self._launcher.stop()
        except LauncherError as exc:
            raise HandlerError("not_started_by_bridge", "%s. Close it at the machine." % exc) from None
        return {"status": "ok", **result,
                "note": "The program stops every actuator and saves the session as it closes. "
                        "The nozzle stays hot."}

    # ── play / stop ───────────────────────────────────────────────────────────

    # ── live rows (see streaming.py) ─────────────────────────────────────────

    def _live_rows_status(self) -> Optional[Dict[str, Any]]:
        with self._stream_lock:
            pub = self._stream
        return pub.status() if pub is not None else None

    def _stream_start(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Internal: the ORION relay asks this device to publish its rows there. Not in the card."""
        link = self._require_link()
        with self._stream_lock:
            old, self._stream = self._stream, None
        if old is not None:
            old.stop("replaced by a new stream")
        try:
            pub = streaming.start(link, params, self.stream_hosts, self._video_fps())
        except ValueError as exc:
            raise HandlerError("stream_refused", str(exc)) from None
        # Answer only once the relay accepted the connection, or say why not.
        deadline = time.monotonic() + streaming.CONNECT_TIMEOUT_S + 2.0
        while time.monotonic() < deadline and not pub.connected.is_set() and not pub.finished.is_set():
            time.sleep(0.05)
        if not pub.connected.is_set():
            pub.stop("could not connect")
            raise HandlerError("stream_failed", "could not open the rows channel: %s"
                               % (pub.error or "no answer from the server"))
        with self._stream_lock:
            self._stream = pub
        return {"status": "ok", "streaming": True, **pub.status()}

    def _video_fps(self) -> float:
        try:
            return float(self.config.get("video_fps", streaming.VIDEO_FPS))
        except (TypeError, ValueError):
            return streaming.VIDEO_FPS

    def _stream_stop(self, params: Dict[str, Any]) -> Dict[str, Any]:
        wanted = str(params.get("stream_id") or "")
        with self._stream_lock:
            pub = self._stream
            if pub is not None and (not wanted or wanted == pub.stream_id):
                self._stream = None
            else:
                pub = None
        if pub is None:
            return {"status": "ok", "streaming": False, "note": "no such stream was running"}
        pub.stop("stopped by the server")
        pub.finished.wait(3.0)
        return {"status": "ok", "streaming": False, **pub.status()}

    def _loop_names(self, params: Dict[str, Any], default: Optional[List[str]]) -> List[str]:
        names = params.get("loops", default)
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, (list, tuple)) or not names:
            raise _bad("'loops' must be a list with any of: %s" % ", ".join(protocol.REMOTE_LOOPS))
        out: List[str] = []
        for name in names:
            if name not in protocol.REMOTE_LOOPS:
                raise _bad("%r cannot be started or stopped from here. Choose from: %s. Open-loop PWM "
                           "and the diameter loop are only at the machine."
                           % (name, ", ".join(protocol.REMOTE_LOOPS)))
            if name not in out:
                out.append(name)
        return out

    def _send_loops(self, link: TwinLinkClient, wanted: Dict[str, bool], max_s: Optional[float],
                    what: str) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"loops": wanted}
        if max_s is not None:
            payload["max_s"] = max_s
        try:
            reply = link.request(payload, REQUEST_TIMEOUT_S)
        except LinkTimeout:
            raise HandlerError(
                "unsupported_by_machine",
                "The machine did not answer %s: its program is a version without remote play. "
                "Press play at the machine, or check get_status: it may have been applied." % what) from None
        except LinkError as exc:
            raise HandlerError("link_down", "Could not complete %s: %s" % (what, exc)) from None
        if "refused" in reply:
            with self._state_lock:
                self._last_refusal = {"what": what, "reason": str(reply["refused"]), "mono": time.monotonic()}
            raise _refusal(what, reply["refused"])
        ack = reply.get("loops_ack")
        if not isinstance(ack, dict):
            raise HandlerError("protocol_error", "Unexpected reply to %s: %r" % (what, reply))
        return ack

    def _loops_seen(self, link: TwinLinkClient, wanted: Dict[str, bool]) -> Tuple[bool, Dict[str, Any]]:
        columns = {name: protocol.LOOP_FLAGS[protocol.REMOTE_LOOPS[name]] for name in wanted}
        seen = self._wait_row(
            link, lambda r: all(protocol.flag(r.get(columns[n])) is on for n, on in wanted.items()), CONFIRM_S)
        row, _ = link.latest()
        running = {k: protocol.flag((row or {}).get(c)) for k, c in protocol.LOOP_FLAGS.items()}
        return seen, running

    def _start_loops(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        names = self._loop_names(params, None)
        max_s = _number(params, "max_s", protocol.REMOTE_LOOPS_MIN_S, protocol.REMOTE_LOOPS_MAX_S,
                        protocol.REMOTE_LOOPS_DEFAULT_S, "s")
        ack = self._send_loops(link, {name: True for name in names}, max_s, "starting the loops")
        seen, running = self._loops_seen(link, {name: True for name in names})
        out: Dict[str, Any] = {
            "status": "ok", "started": ack.get("started", []), "already_running": ack.get("already", []),
            "loops_running": running, "confirmed_in_telemetry": seen,
            "loops_started_remotely": ack.get("remote_started", []),
            "remote_stop_in_s": ack.get("remote_stop_in_s"),
            "note": "These loops stop by themselves when remote_stop_in_s reaches 0 (the fans keep "
                    "running). Call start_loops again with the same loops to keep them going. The "
                    "nozzle is hot or heating: say so to anyone near the machine.",
        }
        if not seen:
            out["warnings"] = ["The machine acknowledged, but its telemetry does not show every loop "
                               "running yet; check loops_running in get_status."]
        return out

    def _stop_loops(self, params: Dict[str, Any]) -> Dict[str, Any]:
        link = self._require_link()
        names = self._loop_names(params, ["extruder", "spooler", "temperature"])
        if "extruder" in names or "temperature" in names:
            self._abort_scenario("stop_loops was called")
        ack = self._send_loops(link, {name: False for name in names}, None, "stopping the loops")
        seen, running = self._loops_seen(link, {name: False for name in names})
        out: Dict[str, Any] = {
            "status": "ok", "stopped": ack.get("stopped", []), "already_stopped": ack.get("already", []),
            "loops_running": running, "confirmed_in_telemetry": seen,
            "note": "The nozzle stays hot for minutes after the temperature loop stops; leave the "
                    "fans on while it cools.",
        }
        if not seen:
            out["warnings"] = ["The machine acknowledged, but its telemetry still shows a loop running; "
                               "check get_status, and use emergency_stop if it does not stop."]
        return out
