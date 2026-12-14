"""Physical fault injection on the FrED 3.0: the digital twin's Failure view asks for a fault, the real machine reproduces it.

On this machine the loops run on the ESP32, so a fault is reproduced where the Pi still has a hand on the loop: the
commands it sends (hooks.COMMAND_FILTERS), the STATUS it receives (hooks.STATUS_FILTERS) and the camera
(camera_measure.fault_hook). Same faults and sizes as fred-device-mod and fred3-device-mod:

    heater_degraded   heater power x0.6     open loop: duty x0.6; closed loop: temperature PID gains x0.6
    thermistor_drift  reading +8 C          PID setpoint -8 C sent, +8 C added to the reported temperature and setpoint
    feed_slip         feed x0.7             extruder rpm x0.7
    bearing_wear      spool power x0.65     open loop: spool PWM x0.65; closed loop: motor PID gains x0.65
    encoder_missed    counts x0.8           rpm reported x0.8; spooler PID setpoint /0.8 and gains x0.8
    fan_degraded      fan x0.3              fan duty x0.3
    camera_bias       camera +0.05 mm       our width measurement
    camera_dropout    60 % frames dropped   our width measurement
    encoder_fault     counts x0.8           fault library F2, same effect as encoder_missed (the twin also adds read glitches)
    heater_power_loss heater power x0.3     fault library F4: as heater_degraded with x0.3. In closed loop the gains are
                                            scaled, not the heater: the firmware limits the PID output after the gains,
                                            so the loop can still reach full duty and recover the temperature (verify)
    supply_sag        bus at 65 %           fault library F3: spool power x0.65 and heater power x0.42 (both as heater_degraded
                                            and bearing_wear do it: gains in closed loop)
    feeder_slip       feed x0.5             fault library F7
    camera_degraded   no new reading        fault library F8: every frame dropped, the last reading is held
    camera_shift      camera +0.08 mm       fault library F9
    fan_failure       fan off               fault library F10
F1 spool_friction and F6 feed_surging need the firmware fault layer (not written): no effect here.
nozzle_clog and belt_slip exist only in the twin. The fault library (twin/faults/catalog.py) marks heater_degraded, bearing_wear,
encoder_missed, fan_degraded, feed_slip, camera_dropout and camera_bias as retired; they stay here so the ORION plugin and old runs keep working.

Equivalence (firmware PID u = Kp e + Ki I - Kd dy/dt): scaling the three gains by s gives s*u before the output clamp,
so heater_degraded and bearing_wear are exact while the PID is not saturated (heater max 15/255, spool 255/255);
saturated, the fault is weaker than on the old machine. encoder_missed is exact (u' = 0.8 [Kp (sp/0.8 - rpm) + ...]),
except with the diameter loop on: the ESP32 then owns the spool setpoint, only the gains and the reported rpm change.
thermistor_drift is exact, including the firmware cut at setpoint + 10 C. Duties are logged as the controller command
(reported / scale), like the old machine; the applied duty is in heater_duty_applied_pct / spooler_duty_applied_pct.

Safety (same as fred-device-mod):
  - Nothing happens unless the "Allow fault injection" button on the main page is ON (off at every start); turning
    it off clears the fault. Only from the PCs of TWIN_CONTROL_FROM (control.py).
  - One fault at a time, cleared after max_s (sent by the PC), when its heartbeat stops for HEARTBEAT_S, when the
    twin disconnects, on a remote stop and when the program ends.
  - While a fault is active, if the REAL temperature passes FAULT_T_MAX_C (default 160 C) the fault is cleared.
  - Column "fault" of the session CSV + event rows "fault_on <kind>" / "fault_off <kind> <reason>", and
    "fault_injection_on" / "fault_injection_off" when the button changes.

Request:  {"fault": "feed_slip", "max_s": 120, "id": 9}  ->  {"fault_ack": "feed_slip", "id": 9}
Clear:    {"fault": "", "id": 10}                        ->  {"fault_ack": "", "id": 10}   (works with the button off)
Heartbeat while a fault is active: {"ping": true} at least every HEARTBEAT_S seconds (no reply).
"""
import os
import random
import threading
import time

from PySide6.QtCore import QObject, Signal
from . import hooks

T_MAX = float(os.environ.get("FAULT_T_MAX_C", "160"))
HEARTBEAT_S = 6.0
MAX_S = 300.0

EFFECTS = {
    "heater_degraded": {"heater_scale": 0.6},
    "thermistor_drift": {"temp_offset": 8.0},
    "feed_slip": {"feed_scale": 0.7},
    "bearing_wear": {"spool_pwm_scale": 0.65},
    "encoder_missed": {"encoder_scale": 0.8},
    "fan_degraded": {"fan_scale": 0.3},
    "camera_bias": {"camera_bias": 0.05},
    "camera_dropout": {"camera_dropout": 0.6},
    "encoder_fault": {"encoder_scale": 0.8},
    "supply_sag": {"spool_pwm_scale": 0.65, "heater_scale": 0.42},
    "heater_power_loss": {"heater_scale": 0.3},
    "feeder_slip": {"feed_scale": 0.5},
    "camera_degraded": {"camera_dropout": 1.0},
    "camera_shift": {"camera_bias": 0.08},
    "fan_failure": {"fan_scale": 0.0},
}

_current = {"kind": "", "effect": {}}


def _eff(name, default):
    return _current["effect"].get(name, default)


def _u8(x):
    return int(min(255, max(0, round(x))))


def _diameter_loop_on():
    st = hooks.STATE.snapshot()["raw"]
    return bool(st.get("diameter_control_active"))


def command_filter(name, kw):
    if not _current["kind"]:
        return kw
    kw = dict(kw)
    heat, spool, enc = _eff("heater_scale", 1.0), _eff("spool_pwm_scale", 1.0), _eff("encoder_scale", 1.0)
    if name == "set_heater":
        kw["duty"] = _u8(kw["duty"] * heat)
    elif name == "set_temperature_pid":
        for k in ("kp", "ki", "kd"):
            kw[k] = kw[k] * heat
        kw["target_temp"] = max(0.0, kw["target_temp"] - _eff("temp_offset", 0.0))
    elif name == "set_motor_pid":
        for k in ("kp", "ki", "kd"):
            kw[k] = kw[k] * spool * enc
        if not _diameter_loop_on():
            kw["target_rpm"] = kw["target_rpm"] / enc
    elif name == "set_spooler":
        kw["duty"] = _u8(kw["duty"] * spool)
    elif name == "set_extruder":
        kw["rpm"] = kw["rpm"] * _eff("feed_scale", 1.0)
    elif name == "set_fan":
        kw["duty_percent"] = min(100.0, kw["duty_percent"] * _eff("fan_scale", 1.0))
    return kw


def status_filter(st):
    if not _current["kind"]:
        return st
    off = _eff("temp_offset", 0.0)
    if off:
        st["temperature"] += off
        st["target_temperature"] += off
    enc = _eff("encoder_scale", 1.0)
    if enc != 1.0:
        st["rpm"] *= enc
        if not st.get("diameter_control_active"):
            st["target_rpm"] *= enc
    heat, spool, fan = _eff("heater_scale", 1.0), _eff("spool_pwm_scale", 1.0), _eff("fan_scale", 1.0)
    if heat != 1.0:
        st["heat_duty"] = _u8(st["heat_duty"] / heat)
    if spool != 1.0:
        st["motor_duty"] = _u8(st["motor_duty"] / spool)
    if fan != 1.0 and fan > 0:
        st["fan_duty"] = _u8(st["fan_duty"] / fan)   # fan off (fan_failure): the applied 0 is logged
    return st


def camera_hook(raw_mm, usable):
    if not _current["kind"] or not usable:
        return raw_mm, usable
    if random.random() < _eff("camera_dropout", 0.0):
        return float("nan"), False
    return raw_mm + _eff("camera_bias", 0.0), usable


def current():
    return _current["kind"]


class PhysicalFaults(QObject):
    """Create in the GUI thread. request() / ping() / client_gone() can be called from the socket threads."""
    _resend = Signal()

    def __init__(self, window, recorder, hosts, button):
        super().__init__()
        self.window, self.recorder, self.hosts = window, recorder, hosts
        self.enabled = False
        self.running = True
        self.until = 0.0
        self.last_ping = 0.0
        self.lock = threading.Lock()
        self.button = button
        button.setChecked(False)
        button.toggled.connect(self._toggled)
        if recorder is not None:
            recorder.fault = ""
        self._resend.connect(self._resend_commands)
        hooks.COMMAND_FILTERS.append(command_filter)
        hooks.STATUS_FILTERS.append(status_filter)
        hooks.STATUS_FILTERS.append(self._safety)
        try:
            from . import camera_measure
            camera_measure.fault_hook = camera_hook
        except Exception as exc:
            print("[twin_faults] camera faults unavailable: %s" % exc)
        threading.Thread(target=self._watchdog, daemon=True).start()

    def _toggled(self, on):
        self.enabled = bool(on)
        print("[twin_faults] fault injection %s" % ("ALLOWED" if self.enabled else "off"))
        if self.recorder is not None:
            self.recorder.event("fault_injection_%s" % ("on" if self.enabled else "off"))
        if not self.enabled:
            self.clear("injection turned off")

    def _set(self, kind, reason=""):
        with self.lock:
            old = _current["kind"]
            if kind == old:
                return
            _current["kind"] = kind
            _current["effect"] = dict(EFFECTS.get(kind, {}))
        if self.recorder is not None:
            self.recorder.fault = kind
            if old:
                self.recorder.event(("fault_off %s %s" % (old, reason)).strip())
            if kind:
                self.recorder.event("fault_on %s" % kind)
        print("[twin_faults] %s" % (("fault ON: %s" % kind) if kind else ("fault off (%s)" % reason)))
        self._resend.emit()

    def _resend_commands(self):
        """GUI thread: the active commands go out again through the filters (fault on or off)."""
        page = getattr(self.window, "main_page", None)
        if page is None:
            return
        page.configuration_dirty = True
        try:
            if page.state.diameter_control_active:
                ui, st = page.ui, hooks.STATE.snapshot()["status"]
                page.command_manager.set_motor_pid(active=True, target_rpm=float(st.get("target_rpm", 0.0)),
                                                   kp=ui.SpoolerKp_DoubleSpinBox.value(),
                                                   ki=ui.SpoolerKi_DoubleSpinBox.value(),
                                                   kd=ui.SpoolerKd_DoubleSpinBox.value())
        except Exception as exc:
            print("[twin_faults] spooler gains not re-sent: %s" % exc)

    def _safety(self, st):
        if _current["kind"] and hooks.STATE.raw is not None:
            true_t = hooks.STATE.raw.get("temperature", 0.0)
            if true_t > T_MAX:
                threading.Thread(target=self.clear, args=("over temperature %.0f C" % true_t,), daemon=True).start()
        return st

    def clear(self, reason):
        self._set("", reason)

    def request(self, kind, max_s, req_id, host, reply):
        if host not in self.hosts:
            reply({"refused": "%s is not allowed to inject faults (TWIN_CONTROL_FROM)" % host, "id": req_id})
            return
        if not kind:
            self.clear("ended by the twin")
            reply({"fault_ack": "", "id": req_id})
            return
        if not self.enabled:
            reply({"refused": "fault injection is off: press 'Allow fault injection' in the FrED window", "id": req_id})
            return
        if kind not in EFFECTS:
            reply({"refused": "%s cannot be injected on the machine (twin only)" % kind, "id": req_id})
            return
        try:
            max_s = min(float(max_s or MAX_S), MAX_S)
        except (TypeError, ValueError):
            max_s = MAX_S
        self.last_ping = time.time()
        self.until = time.time() + max_s
        self._set(kind)
        reply({"fault_ack": kind, "id": req_id})

    def ping(self):
        self.last_ping = time.time()

    def client_gone(self):
        if _current["kind"]:
            self.clear("twin disconnected")

    def current(self):
        return _current["kind"]

    def shutdown(self):
        """Program end: the fault is cleared and the filters are removed."""
        self.clear("program end")
        self.running = False
        for filters, f in ((hooks.COMMAND_FILTERS, command_filter), (hooks.STATUS_FILTERS, status_filter),
                           (hooks.STATUS_FILTERS, self._safety)):
            if f in filters:
                filters.remove(f)

    def _watchdog(self):
        while self.running:
            time.sleep(0.5)
            if not _current["kind"]:
                continue
            now = time.time()
            if now > self.until:
                self.clear("max duration")
            elif now - self.last_ping > HEARTBEAT_S:
                self.clear("no heartbeat from the twin")
