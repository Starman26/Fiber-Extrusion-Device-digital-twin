"""Lets the digital twin on the PC change the FrED 3.0 setpoints, through link.py (same TCP connection, port 5555).

  - Off until the operator presses "Allow teleop / twin control" on the main page (it starts off every run).
  - Only from the PCs in TWIN_CONTROL_FROM (comma separated IPs). Default: this Pi, the PC on the Ethernet cable
    (Windows connection sharing, 192.168.137.1) and the lab laptop on Tailscale (100.87.152.32).
  - Only setpoints: temperature, extrusion rpm, spooler rpm, fan duty, target diameter. Never play/stop buttons, loop
    modes, open-loop PWMs or PID gains: the operator starts everything at the machine.
  - Values go into the GUI spin boxes, so their limits apply and the GUI sends them to the ESP32 as if typed (only the
    loops that are running receive them). The reply says what was really applied.
  - The spooler setpoint is refused while the diameter loop runs (the ESP32 owns it then).
  - Every change is an event row of the session CSV ("twin_set ...").

Request:  {"set": {"target_temperature_C": 100, "extrusion_motor_rpm": 0.3}, "id": 7}
Reply:    {"ack": {...applied...}, "id": 7}  or  {"refused": "reason", "id": 7}
Fiber phase (label only, allowed PCs, no button): {"phase": "extrusion_ok", "note": "", "id": 8} -> {"phase_ack": ...}

Remote stop (allowed PCs, works with the button OFF because stopping is always safe):
    {"stop": true, "id": 9} -> {"stop_ack": true, "id": 9}
  Same as closing every loop at the machine: MainPageController.stop_all_controls() (STOP_ALL to the ESP32, every play
  button back to stopped), any injected fault cleared, event row "remote_stop".
Status (allowed PCs):
    {"status": true, "id": 10} -> {"status_ack": {"control_enabled": bool, "faults_enabled": bool, "fault": str|null,
                                   "phase": str|null, "esp32_connected": bool, "loops": {...}}, "id": 10}
  loops: extruder, fans, temperature_closed, temperature_pwm, spooler_closed, spooler_pwm, diameter (true = playing).
  Also "remote_permit" (bool) and "operator_locked" (list of "control" / "faults").

Remote permissions (allowed PCs): the two buttons can be switched from the PC, so an agent can run a whole
experiment without somebody walking to the machine.
    {"permit": {"control": true, "faults": true}, "id": 11} -> {"permit_ack": {"control_enabled": bool,
                                                                "faults_enabled": bool}, "id": 11}
  - The button moves on the screen exactly as if pressed, and an event row says which PC did it.
  - A person at the machine has the last word: when the operator switches a button OFF by hand, the PC cannot switch
    it back on ("operator_locked") until the operator switches it on again or the program restarts.
  - TWIN_REMOTE_PERMIT=0 turns this off: then the buttons can only be pressed at the machine, as before.

Remote play (allowed PCs, teleop button ON): start and stop four loops, so an agent can run a process end to end.
    {"loops": {"fans": true, "temperature": true}, "max_s": 1800, "id": 12}
        -> {"loops_ack": {"started": [...], "stopped": [...], "already": [...], "loops": {...},
                          "remote_started": [...], "remote_stop_in_s": 1800}, "id": 12}
  - Loops: temperature (closed loop at the temperature setpoint), spooler (closed loop at the rpm setpoint),
    extruder, fans. Never the open-loop PWM plays (a raw heater duty has no target to stop at), nor the diameter
    loop, nor modes chosen by the operator: a loop the operator is running in open loop is refused, not switched.
  - It is the same code path as pressing play (the page's own toggle methods), with the GUI's own values.
  - All or nothing, checked before anything moves: the machine must be ready (no dialog is ever opened), and the
    extruder only starts with the closed-loop temperature running and the nozzle within TWIN_EXTRUDE_MARGIN_C
    (default 10 C) of its setpoint, because extruding through a cold nozzle jams the machine.
  - Dead man: what the PC started stops by itself after max_s (default 1800 s, at most 7200 s) unless the PC asks
    again. The fans are left running: cooling is the safe direction.
  - Stopping needs no teleop button (stopping is always safe). {"stop": true} still stops everything.
  - TWIN_REMOTE_LOOPS=0 turns this off: then only a person at the machine presses play, as before.
"""
import math
import os
import threading
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QSpinBox

DEFAULT_FROM = "127.0.0.1,192.168.137.1,100.87.152.32"

# session column -> FrED 3.0 GUI widget (ui attribute)
SETPOINTS = {
    "target_temperature_C": "Temp_SpinBox",
    "extrusion_motor_rpm": "Extruder_DoubleSpinBox",
    "motor_setpoint_rpm": "Spooler_DoubleSpinBox",
    "fan_duty_pct": "Fans_SpinBox",
    "target_diameter_mm": "Diameter_DoubleSpinBox",
}

PHASES = ("waiting", "extrusion_ok", "fiber_broke", "insufficient_material", "other")

# status_ack "loops" key -> MainPageState attribute
LOOPS = {
    "extruder": "extruder_motor_active",
    "fans": "fans_active",
    "temperature_closed": "temperature_play_active",
    "temperature_pwm": "temperature_pwm_active",
    "spooler_closed": "spooler_play_active",
    "spooler_pwm": "spooler_pwm_active",
    "diameter": "diameter_control_active",
}


def allowed_hosts():
    return {h.strip() for h in os.environ.get("TWIN_CONTROL_FROM", DEFAULT_FROM).split(",") if h.strip()}


def remote_permit_allowed():
    return os.environ.get("TWIN_REMOTE_PERMIT", "1") != "0"


PERMITS = ("control", "faults")     # keys of a "permit" request: the teleop button, the fault-injection button


def remote_loops_allowed():
    return os.environ.get("TWIN_REMOTE_LOOPS", "1") != "0"


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


# "loops" request key -> (MainPageState attribute that says it is playing, page method that toggles it)
REMOTE_LOOPS = {
    "temperature": ("temperature_play_active", "toggle_temperature_control"),
    "spooler": ("spooler_play_active", "toggle_spooler_control"),
    "extruder": ("extruder_motor_active", "toggle_extruder_motor"),
    "fans": ("fans_active", "toggle_fans"),
}
START_ORDER = ("fans", "temperature", "spooler", "extruder")     # heat before feeding
STOP_ORDER = ("extruder", "spooler", "temperature", "fans")      # stop feeding before the heat goes
LOOPS_DEFAULT_S = 1800.0
LOOPS_MIN_S = 30.0
LOOPS_MAX_S = 7200.0


def _mode(value):
    """'OPEN_LOOP' / 'CLOSED_LOOP' from a pages.main_page mode enum."""
    return getattr(value, "name", "")


class TwinControl(QObject):
    """Create it in the GUI thread (after FrEDWindow). The request methods can be called from any thread."""
    _apply = Signal(object)
    _stop = Signal(object)
    _permit = Signal(object)
    _loops = Signal(object)
    _expire = Signal()

    def __init__(self, window, recorder, button):
        super().__init__()
        self.window, self.recorder = window, recorder
        self.hosts = allowed_hosts()
        self.remote_permit = remote_permit_allowed()
        self.remote_loops = remote_loops_allowed()
        self.extrude_margin_c = _env_float("TWIN_EXTRUDE_MARGIN_C", 10.0)
        self.remote_started = set()    # loops the PC started and that are still its responsibility
        self.remote_until = 0.0        # time.time() after which they are stopped
        self._watchdog = None
        self._loops.connect(self._on_loops)
        self._expire.connect(self._on_expire)
        self.enabled = False
        self.faults = None             # faults.PhysicalFaults, set by runtime.py
        self.button = button
        self.fault_button = None       # set by watch_fault_button()
        self._remote = False           # True while a button is being moved by a "permit" request
        self.operator_off = {name: False for name in PERMITS}    # the operator switched it off by hand
        button.setChecked(False)
        button.toggled.connect(self._toggled)
        self._apply.connect(self._on_apply)
        self._stop.connect(self._on_stop)
        self._permit.connect(self._on_permit)

    def watch_fault_button(self, button):
        """runtime.py: the fault button belongs to faults.py; here we only note who moved it."""
        self.fault_button = button
        button.toggled.connect(lambda on: self._note_operator("faults", on))

    def _note_operator(self, name, on):
        if not self._remote:           # a click at the machine: OFF locks it, ON unlocks it
            self.operator_off[name] = not on

    def _toggled(self, on):
        self.enabled = bool(on)
        self._note_operator("control", on)
        print("[twin_control] teleop / twin control %s" % ("ALLOWED" if self.enabled else "off"))
        if self.recorder is not None:
            self.recorder.event("twin_control_%s" % ("on" if self.enabled else "off"))

    # ---- the two buttons, from the PC ----------------------------------------------------------------------------
    def permit(self, what, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to change permissions on this FrED (TWIN_CONTROL_FROM)" % host,
                   "id": req_id})
            return
        if not self.remote_permit:
            reply({"refused": "remote permission changes are disabled on this FrED (TWIN_REMOTE_PERMIT=0): "
                              "press the button at the machine", "id": req_id})
            return
        if not isinstance(what, dict) or not what:
            reply({"refused": "nothing to permit", "id": req_id})
            return
        clean = {}
        for key, value in what.items():
            if key not in PERMITS:
                reply({"refused": "unknown permission %s" % key, "id": req_id})
                return
            if not isinstance(value, bool):
                reply({"refused": "%s must be true or false" % key, "id": req_id})
                return
            clean[key] = value
        self._permit.emit((clean, req_id, host, reply))

    def _on_permit(self, job):
        """GUI thread. All or nothing: a locked button refuses the whole request."""
        clean, req_id, host, reply = job
        buttons = {"control": self.button, "faults": self.fault_button}
        for key, on in clean.items():
            if buttons[key] is None:
                reply({"refused": "%s is not available on this FrED" % key, "id": req_id})
                return
            if on and self.operator_off[key]:
                reply({"refused": "the operator turned %s off at the machine; it stays off until the operator "
                                  "turns it on there" % ("teleop" if key == "control" else "fault injection"),
                       "id": req_id})
                return
        self._remote = True
        try:
            for key, on in clean.items():
                buttons[key].setChecked(on)        # same path as a click: text, colour, events, fault cleared on OFF
        finally:
            self._remote = False
        text = " ".join("%s=%s" % (k, "on" if v else "off") for k, v in clean.items())
        print("[twin_control] %s permit %s" % (host, text))
        if self.recorder is not None:
            self.recorder.event("remote_permit %s from %s" % (text, host))
        reply({"permit_ack": {"control_enabled": bool(self.enabled),
                              "faults_enabled": bool(self.faults is not None and self.faults.enabled)},
               "id": req_id})

    # ---- play / stop, from the PC ------------------------------------------------------------------------------
    def loops(self, what, max_s, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to start or stop loops on this FrED (TWIN_CONTROL_FROM)" % host,
                   "id": req_id})
            return
        if not self.remote_loops:
            reply({"refused": "remote play is disabled on this FrED (TWIN_REMOTE_LOOPS=0): press play at the machine",
                   "id": req_id})
            return
        if not isinstance(what, dict) or not what:
            reply({"refused": "nothing to start or stop", "id": req_id})
            return
        clean = {}
        for key, value in what.items():
            if key not in REMOTE_LOOPS:
                reply({"refused": "%s cannot be started or stopped remotely (only: %s)"
                                  % (key, ", ".join(REMOTE_LOOPS)), "id": req_id})
                return
            if not isinstance(value, bool):
                reply({"refused": "%s must be true or false" % key, "id": req_id})
                return
            clean[key] = value
        try:
            max_s = LOOPS_DEFAULT_S if max_s is None else float(max_s)
        except (TypeError, ValueError):
            reply({"refused": "max_s is not a number", "id": req_id})
            return
        if not math.isfinite(max_s):
            reply({"refused": "max_s is not a number", "id": req_id})
            return
        max_s = min(max(max_s, LOOPS_MIN_S), LOOPS_MAX_S)
        self._loops.emit((clean, max_s, req_id, host, reply))

    def _start_problem(self, page, starts):
        """Why these loops cannot be started now, or None. Looks, touches nothing."""
        st = page.state
        if not self.enabled:
            return "control is off: press 'Allow teleop / twin control' in the FrED window"
        if not bool(getattr(page.system_status, "SystemReady", False)):
            return "the machine is not ready (ESP32 or camera not connected): nothing was started"
        if "temperature" in starts and st.temperature_pwm_active:
            return "temperature: the heater is running in open loop (PWM) at the machine; stop it there first"
        if "spooler" in starts:
            if st.spooler_pwm_active:
                return "spooler: the spooler is running in open loop (PWM) at the machine; stop it there first"
            if _mode(st.diameter_mode) == "CLOSED_LOOP":
                return "spooler: the diameter section is in closed loop at the machine and owns the spooler"
        if "extruder" in starts and not st.extruder_motor_active:
            if not st.temperature_play_active:
                return ("extruder: the closed-loop temperature is not running. Start temperature first and wait "
                        "for it to reach the setpoint; extruding through a cold nozzle jams the machine")
            from . import hooks
            reading = (hooks.STATE.raw or {}).get("temperature")
            if reading is None:
                return "extruder: there is no temperature reading from the ESP32 yet"
            setpoint = float(page.ui.Temp_SpinBox.value())
            if float(reading) < setpoint - self.extrude_margin_c:
                return ("extruder: the nozzle is at %.0f C and the setpoint is %.0f C. It starts within %.0f C of "
                        "the setpoint; extruding through a cold nozzle jams the machine"
                        % (float(reading), setpoint, self.extrude_margin_c))
        return None

    def _play(self, page, name, on):
        """Bring one loop to `on` through the page's own toggle. Returns 'started', 'stopped' or 'already'."""
        attr, method = REMOTE_LOOPS[name]
        if bool(getattr(page.state, attr)) == on:
            return "already"
        if on and name == "temperature" and _mode(page.state.temperature_mode) != "CLOSED_LOOP":
            page.ui.TempClosed_RadioButton.setChecked(True)      # the radio's own handler sets the mode
        if on and name == "spooler" and _mode(page.state.spooler_mode) != "CLOSED_LOOP":
            page.ui.SpoolerClosed_RadioButton.setChecked(True)
        getattr(page, method)()
        if bool(getattr(page.state, attr)) != on:
            raise RuntimeError("%s did not %s" % (name, "start" if on else "stop"))
        return "started" if on else "stopped"

    def _on_loops(self, job):
        """GUI thread. Checks first, then stops, then starts."""
        clean, max_s, req_id, host, reply = job
        page = self.window.main_page
        starts = [name for name in START_ORDER if clean.get(name) is True]
        stops = [name for name in STOP_ORDER if clean.get(name) is False]
        if starts:
            problem = self._start_problem(page, starts)
            if problem:
                reply({"refused": problem, "id": req_id})
                return
        done = {"started": [], "stopped": [], "already": []}
        try:
            for name in stops:
                done[self._play(page, name, False)].append(name)
                self.remote_started.discard(name)
            for name in starts:
                done[self._play(page, name, True)].append(name)
                self.remote_started.add(name)          # also one already running: the PC now answers for it
        except Exception as exc:
            reply({"refused": "error after %s: %s" % (done, exc), "id": req_id})
            return
        if starts:
            self.remote_until = time.time() + max_s
            self._ensure_watchdog()
        text = " ".join("%s=%s" % (k, "on" if v else "off") for k, v in clean.items())
        print("[twin_control] %s loops %s" % (host, text))
        if self.recorder is not None:
            self.recorder.event("remote_loops %s from %s" % (text, host))
        snap = self.snapshot()
        reply({"loops_ack": dict(done, loops=snap["loops"], remote_started=snap["remote_started"],
                                 remote_stop_in_s=snap["remote_stop_in_s"]), "id": req_id})

    def _ensure_watchdog(self):
        if self._watchdog is None:
            self._watchdog = threading.Thread(target=self._watch, daemon=True)
            self._watchdog.start()

    def _watch(self):
        """Not the GUI thread: only reads flags and emits a signal."""
        while True:
            time.sleep(1.0)
            state = self.window.main_page.state
            for name in list(self.remote_started):     # the operator stopped it: no longer the PC's
                if not getattr(state, REMOTE_LOOPS[name][0]):
                    self.remote_started.discard(name)
            if self.remote_started and time.time() > self.remote_until:
                self._expire.emit()

    def _on_expire(self):
        """GUI thread: the PC did not ask again in time. What it started stops; the fans keep cooling."""
        page = self.window.main_page
        stopped = []
        for name in STOP_ORDER:
            if name in self.remote_started and name != "fans":
                try:
                    if self._play(page, name, False) == "stopped":
                        stopped.append(name)
                except Exception as exc:
                    print("[twin_control] could not stop %s: %s" % (name, exc))
        self.remote_started.clear()
        if stopped:
            print("[twin_control] remote loops expired: stopped %s" % ", ".join(stopped))
            if self.recorder is not None:
                self.recorder.event("remote_loops_expired %s" % " ".join(stopped))

    # ---- setpoints ---------------------------------------------------------------------------------------------
    def submit(self, values, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to control this FrED (TWIN_CONTROL_FROM)" % host, "id": req_id})
            return
        if not self.enabled:
            reply({"refused": "control is off: press 'Allow teleop / twin control' in the FrED window", "id": req_id})
            return
        if not isinstance(values, dict):
            reply({"refused": "nothing to set", "id": req_id})
            return
        clean = {}
        for key, value in values.items():
            if key not in SETPOINTS:
                reply({"refused": "%s cannot be set remotely" % key, "id": req_id})
                return
            try:
                clean[key] = float(value)
            except (TypeError, ValueError):
                reply({"refused": "%s is not a number" % key, "id": req_id})
                return
            if not math.isfinite(clean[key]):
                reply({"refused": "%s is not a number" % key, "id": req_id})
                return
        if not clean:
            reply({"refused": "nothing to set", "id": req_id})
            return
        self._apply.emit((clean, req_id, host, reply))

    def _on_apply(self, job):
        clean, req_id, host, reply = job
        if not self.enabled:
            reply({"refused": "control is off", "id": req_id})
            return
        page = self.window.main_page
        if "motor_setpoint_rpm" in clean and page.state.diameter_control_active:
            reply({"refused": "motor_setpoint_rpm: the diameter loop is running (the ESP32 sets the spooler rpm)",
                   "id": req_id})
            return
        applied = {}
        for key, value in clean.items():
            widget = getattr(page.ui, SETPOINTS[key])
            widget.setValue(int(round(value)) if isinstance(widget, QSpinBox) else value)
            applied[key] = widget.value()
        text = " ".join("%s=%s" % kv for kv in applied.items())
        print("[twin_control] %s set %s" % (host, text))
        if self.recorder is not None:
            self.recorder.event("twin_set %s" % text)
        reply({"ack": applied, "id": req_id})

    # ---- fiber phase -------------------------------------------------------------------------------------------
    def phase(self, phase, note, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to label this FrED (TWIN_CONTROL_FROM)" % host, "id": req_id})
            return
        if phase not in PHASES:
            reply({"refused": "unknown phase %s" % phase, "id": req_id})
            return
        note = str(note or "").replace(",", ";").replace("\n", " ")[:120]
        if self.recorder is not None:
            self.recorder.phase = phase
            self.recorder.event("phase %s%s" % (phase, (" " + note) if note else ""))
        print("[twin_control] %s phase %s %s" % (host, phase, note))
        reply({"phase_ack": phase, "note": note, "id": req_id})

    # ---- remote stop -------------------------------------------------------------------------------------------
    def stop(self, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to stop this FrED (TWIN_CONTROL_FROM)" % host, "id": req_id})
            return
        self._stop.emit((req_id, host, reply))

    def _on_stop(self, job):
        """GUI thread: the same call as closing the window makes, then the fault is cleared."""
        req_id, host, reply = job
        try:
            self.window.main_page.stop_all_controls()
        finally:
            self.remote_started.clear()
            if self.faults is not None:
                self.faults.clear("remote stop")
            if self.recorder is not None:
                self.recorder.event("remote_stop")
            print("[twin_control] %s remote stop" % host)
        reply({"stop_ack": True, "id": req_id})

    # ---- status ------------------------------------------------------------------------------------------------
    def status(self, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to query this FrED (TWIN_CONTROL_FROM)" % host, "id": req_id})
            return
        reply({"status_ack": self.snapshot(), "id": req_id})

    def snapshot(self):
        state = self.window.main_page.state
        fault = self.faults.current() if self.faults is not None else ""
        phase = getattr(self.recorder, "phase", "") if self.recorder is not None else ""
        return {"control_enabled": bool(self.enabled),
                "faults_enabled": bool(self.faults is not None and self.faults.enabled),
                "fault": fault or None,
                "phase": phase or None,
                "esp32_connected": bool(getattr(self.window.serial_manager, "connected", False)),
                "remote_permit": bool(self.remote_permit),
                "operator_locked": [name for name in PERMITS if self.operator_off[name]],
                "remote_loops": bool(self.remote_loops),
                "remote_started": sorted(self.remote_started),
                "remote_stop_in_s": (max(0, int(round(self.remote_until - time.time())))
                                     if self.remote_started else None),
                "loops": {name: bool(getattr(state, attr)) for name, attr in LOOPS.items()}}
