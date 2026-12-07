"""Closed-loop heater duty for the session CSV when the ESP32 does not report it.

The stock firmware (EduFrED_V3.0_ESP32) only stores heat_duty / motor_duty in open loop: with a PID playing, STATUS
keeps the last open-loop value (usually 0). The twin firmware (firmware/ next to this GUI, 4 lines) reports the PID
outputs and is the exact fix. Until it is flashed, this module replays the firmware temperature PID on the Pi from what
the ESP32 really received and sent (hooks.STATE.applied gains, raw STATUS target and temperature) and writes the result
into STATUS before anything else reads it, so the GUI, the recorder and the twin link all see a heater duty in closed loop.

    heater   firmware loop 0.2 s, low-pass alpha 0.3, integral +-50, output 0-15 (PWM counts of 255), cut at target + 10 C.
             Replayed at the same 0.2 s on the STATUS temperature (another ADC read of the same thermistor): bias under
             0.3 count, mean error under one count (tests/test_duty.py).
    spooler  NOT replayed. The firmware loop runs at 10 ms on the encoder with an unclamped integral; from one rpm
             sample per 100 ms STATUS the integral drifts without bound (10-45 % duty error in tests). Its closed-loop
             duty needs the twin firmware.

FRED3_DUTY = auto (default) | status | estimate
    auto      estimated until the STATUS heater duty is seen changing while the loop is active (the twin firmware)
    status    STATUS is never touched
    estimate  always estimated in closed loop
"""
import os

from . import hooks

MODE = os.environ.get("FRED3_DUTY", "auto")
TEMP_DT_S, TEMP_ALPHA, TEMP_PWM_MAX, TEMP_INTEGRAL_MAX, TEMP_CUT_C = 0.2, 0.3, 15, 50.0, 10.0
FIRMWARE_GAINS = {"set_temperature_pid": (1.0, 0.05, 0.3)}
GAP_S = 2.0

notify = None


def _gains(command):
    with hooks.STATE.lock:
        sent = dict(hooks.STATE.applied.get(command) or {})
    try:
        return tuple(round(float(sent[k]) * 1000.0) / 1000.0 for k in ("kp", "ki", "kd"))
    except (KeyError, TypeError, ValueError):
        return FIRMWARE_GAINS[command]


def _clamp(x, lo, hi):
    return min(hi, max(lo, x))


class HeaterReplay:
    """PIDTempTask of the firmware."""
    key, flag, command, name = "heat_duty", "temperature_control_active", "set_temperature_pid", "heater"

    def __init__(self):
        self.filtered = self.prev = None
        self.integral = 0.0
        self.out = 0
        self.t_next = None

    def update(self, st, t):
        temperature = float(st["temperature"])
        if self.t_next is None or t - self.t_next > GAP_S:
            self.t_next = t
            if self.filtered is None:
                self.filtered = self.prev = temperature
        while t >= self.t_next - 1e-3:
            self.t_next += TEMP_DT_S
            self.step(temperature, float(st["target_temperature"]), bool(st[self.flag]))
        return self.out

    def step(self, temperature, target, active):
        self.filtered += TEMP_ALPHA * (temperature - self.filtered)
        if not active:
            self.integral, self.prev, self.out = 0.0, self.filtered, 0
            return
        if self.filtered >= target + TEMP_CUT_C:
            self.out = 0
            return
        kp, ki, kd = _gains(self.command)
        error = target - self.filtered
        self.integral = _clamp(self.integral + error * TEMP_DT_S, -TEMP_INTEGRAL_MAX, TEMP_INTEGRAL_MAX)
        derivative = (self.filtered - self.prev) / TEMP_DT_S
        self.prev = self.filtered
        self.out = int(_clamp(kp * error + ki * self.integral - kd * derivative, 0.0, float(TEMP_PWM_MAX)))


class Loop:
    """One actuator: decides between the STATUS duty and the replay."""

    def __init__(self, replay):
        self.replay = replay
        self.reports = False
        self.was_active = False
        self.last = None
        self.estimating = False

    def fix(self, st, t):
        key, active = self.replay.key, bool(st[self.replay.flag])
        if active and self.was_active and self.last is not None and st[key] != self.last:
            self.reports = True
        self.was_active, self.last = active, st[key]
        estimate = self.replay.update(st, t)
        use = active and (MODE == "estimate" or (MODE == "auto" and not self.reports))
        if use:
            st[key] = estimate
        if use != self.estimating:
            self.estimating = use
            if active or not use:
                _say(self.replay.name, "estimate" if use else "status")


def _say(name, source):
    text = "duty_source %s %s" % (name, source)
    print("[duty] %s" % text)
    if notify is not None:
        try:
            notify(text)
        except Exception:
            pass


LOOPS = [Loop(HeaterReplay())]


def fix(st, t):
    """hooks.STATUS_FIXES entry: st with heat_duty filled in closed loop."""
    if MODE != "status":
        for loop in LOOPS:
            loop.fix(st, t)
    return st


def sources():
    return {loop.replay.name: "estimate" if loop.estimating else "status" for loop in LOOPS}


def install(event=None):
    global notify
    notify = event
    if fix not in hooks.STATUS_FIXES:
        hooks.STATUS_FIXES.append(fix)


def uninstall():
    if fix in hooks.STATUS_FIXES:
        hooks.STATUS_FIXES.remove(fix)
