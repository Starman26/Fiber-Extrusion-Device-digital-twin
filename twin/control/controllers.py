"""Controller nodes: the control loops of one machine as a single graph node.

Inputs are the sensor signals of the previous step; outputs are heater_pwm, target_rpm and motor_pwm.
modes: heater_mode / motor_mode / diameter_mode ("closed", "open", "off") and the open-loop heater_pwm / motor_pwm.
drive: recorded {"t", "heater_pwm", "motor_pwm"} replayed with zero-order hold, bypassing the loops.
follow: {"heater_pwm", "motor_pwm"} measured on the real machine; a value that is not None replaces the loop output
(the loops keep running), so the plant model sees the real actuator signal.
"""
import bisect

from twin.control.loops import TemperatureLoop, MotorLoop, DiameterLoop
from twin.control.mit_loops import TemperaturePID, SpoolerPID
from twin.control.fred3_loops import Fred3TemperatureLoop, Fred3MotorLoop, Fred3DiameterLoop
from twin.control.machines import profile

MODES = ("closed", "open", "off")


class Controller:
    INPUTS = ("t", "measured_temperature", "measured_rpm", "measured_diameter")
    OUTPUTS = ("heater_pwm", "target_rpm", "motor_pwm")
    LOGS_GAINS = False
    DIAMETER_GAINS = False

    def __init__(self, setpoints, modes=None, drive=None):
        self.setpoints = setpoints
        self.modes = {"heater_mode": "closed", "heater_pwm": 0.0, "motor_mode": "closed", "motor_pwm": 0.0,
                      "diameter_mode": "off"} if modes is None else modes
        self.drive = drive
        self.follow = {}
        self.temperature_loop = self.motor_loop = self.diameter_loop = None

    def _driven(self, name, t):
        d = self.drive
        series = d[name]
        if not series:
            return 0.0
        k = bisect.bisect_right(d["t"], t) - 1
        return series[max(0, min(k, len(series) - 1))]

    def control(self, t, y):
        raise NotImplementedError

    def step(self, u, dt):
        t = u["t"]
        if self.drive is not None:
            if hasattr(self.temperature_loop, "touch"):
                self.temperature_loop.touch(t)
                self.motor_loop.touch(t)
            heater, target_rpm, motor = self._driven("heater_pwm", t), self.setpoints["rpm"], self._driven("motor_pwm", t)
        else:
            heater, target_rpm, motor = self.control(t, u)
            if self.follow.get("heater_pwm") is not None:
                heater = self.follow["heater_pwm"]
            if self.follow.get("motor_pwm") is not None:
                motor = self.follow["motor_pwm"]
        return {"heater_pwm": heater, "target_rpm": target_rpm, "motor_pwm": motor}

    def set_rpm_setpoint(self, value):
        pass

    def set_gain(self, loop, name, value):
        target = loop if hasattr(loop, name) else getattr(loop, "pid", None)
        if target is None or not hasattr(target, name):
            raise KeyError(f"loop has no gain '{name}'")
        setattr(target, name, value)

    def logged_gains(self) -> dict:
        if not self.LOGS_GAINS:
            return {}
        tl, ml = self.temperature_loop, self.motor_loop
        return {"temperature_kp": tl.kp, "temperature_ki": tl.ki, "temperature_kd": tl.kd,
                "motor_kp": ml.kp, "motor_ki": ml.ki, "motor_kd": ml.kd}


class MitController(Controller):
    """MIT GUI (Work Station 8): temperature PID and spooler PID on a constant rpm, no diameter loop."""
    LOGS_GAINS = True

    def __init__(self, setpoints, modes=None, drive=None, temperature_gains=None, motor_gains=None, first_dt=None, **_):
        super().__init__(setpoints, modes, drive)
        self.temperature_loop = TemperaturePID(setpoint=setpoints["temperature"], first_dt=first_dt, **(temperature_gains or {}))
        self.motor_loop = SpoolerPID(setpoint=setpoints["rpm"], **(motor_gains or {}))

    def set_rpm_setpoint(self, value):
        self.motor_loop.setpoint = value

    def control(self, t, y):
        m = self.modes
        if m["heater_mode"] == "closed":
            heater = self.temperature_loop.update(t, y["measured_temperature"])
        else:
            self.temperature_loop.touch(t)
            heater = m["heater_pwm"] if m["heater_mode"] == "open" else 0.0
        target_rpm = self.setpoints["rpm"]
        if m["motor_mode"] == "closed":
            motor = self.motor_loop.update(t, target_rpm, y["measured_rpm"])
        else:
            self.motor_loop.touch(t)
            motor = m["motor_pwm"] if m["motor_mode"] == "open" else 0.0
        return heater, target_rpm, motor


class V3Controller(Controller):
    """Edu FrED V3.0 firmware: diameter loop (enabled at control_enable_t) sets the rpm target of the motor loop."""

    def __init__(self, setpoints, modes=None, drive=None, diameter_sign=-1.0, control_enable_t=2.0, **_):
        super().__init__(setpoints, modes, drive)
        self.control_enable_t = control_enable_t
        self.temperature_loop = TemperatureLoop(setpoint=setpoints["temperature"])
        self.motor_loop = MotorLoop()
        self.diameter_loop = DiameterLoop(setpoint=setpoints["diameter"], base_rpm=setpoints["rpm"], sign=diameter_sign)

    def set_rpm_setpoint(self, value):
        self.diameter_loop.pid.bias = value

    def control(self, t, y):
        m = self.modes
        if not self.diameter_loop.enabled and t >= self.control_enable_t:
            self.diameter_loop.enable(y["measured_diameter"])
        heater = self.temperature_loop.update(t, y["measured_temperature"]) if m["heater_mode"] == "closed" else (m["heater_pwm"] if m["heater_mode"] == "open" else 0.0)
        target_rpm = self.diameter_loop.update(t, y["measured_diameter"])
        motor = self.motor_loop.update(t, target_rpm, y["measured_rpm"]) if m["motor_mode"] == "closed" else (m["motor_pwm"] if m["motor_mode"] == "open" else 0.0)
        return heater, target_rpm, motor


class Fred3Controller(Controller):
    """FrED 3.0 ESP32 loops in % of 255; the diameter loop owns the spooler setpoint while diameter_mode is "closed"."""
    LOGS_GAINS = True
    DIAMETER_GAINS = True

    def __init__(self, setpoints, modes=None, drive=None, temperature_gains=None, motor_gains=None, diameter_gains=None, **_):
        super().__init__(setpoints, modes, drive)
        self.temperature_loop = Fred3TemperatureLoop(setpoint=setpoints["temperature"], **(temperature_gains or {}))
        self.motor_loop = Fred3MotorLoop(**(motor_gains or {}))
        self.diameter_loop = Fred3DiameterLoop(setpoint=setpoints["diameter"], **(diameter_gains or {}))

    def control(self, t, y):
        m, tl, ml, dl = self.modes, self.temperature_loop, self.motor_loop, self.diameter_loop
        if m["heater_mode"] == "closed":
            heater = tl.update(t, y["measured_temperature"])
        else:
            tl.idle(t, y["measured_temperature"])
            heater = m["heater_pwm"] if m["heater_mode"] == "open" else 0.0
        target_rpm = self.setpoints["rpm"]
        if m["diameter_mode"] == "closed":
            out = dl.update(t, y["measured_diameter"])
            if out is not None:
                target_rpm = out
        else:
            dl.idle(t, y["measured_diameter"])
            dl.target = None
        if m["motor_mode"] == "closed":
            motor = ml.update(t, target_rpm, y["measured_rpm"])
        else:
            ml.idle(t, y["measured_rpm"])
            motor = m["motor_pwm"] if m["motor_mode"] == "open" else 0.0
        return heater, target_rpm, motor

    def logged_gains(self):
        dl = self.diameter_loop
        return {**super().logged_gains(), "diameter_mode": self.modes["diameter_mode"], "diameter_kp": dl.kp,
                "diameter_ki": dl.ki, "diameter_kd": dl.kd}


CONTROLLERS = {"mit": MitController, "v3": V3Controller, "fred3": Fred3Controller}


def make_controller(machine="mit", setpoints=None, **options) -> Controller:
    """Controller of a machine. setpoints: {"temperature", "diameter", "rpm"} (default: the machine profile)."""
    if setpoints is None:
        sp = profile(machine)["setpoints"]
        setpoints = {"diameter": sp["diameter"], "temperature": sp["temperature"], "rpm": sp["rpm"]}
    return CONTROLLERS[machine](setpoints, **options)
