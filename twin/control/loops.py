"""The three control loops of FrED V3.0 with the firmware gains, sampling times and limits."""
from twin.control.pid import PID

SETPOINTS = {"temperature": 120.0, "diameter": 1.00, "feed_rpm": 0.35, "fan_pwm": 10.0}


class TemperatureLoop:
    """Kp 1.0, Ki 0.05, Kd 0.3, Ts 0.2 s, PWM 2-15, integral +-50; PWM to minimum when T >= setpoint + 10."""

    def __init__(self, setpoint=SETPOINTS["temperature"]):
        self.setpoint = setpoint
        self.pid = PID(1.0, 0.05, 0.3, Ts=0.2, umin=2, umax=15, integral_limit=50.0, integer_output=True)

    def update(self, t, measured_temperature):
        if self.pid.due(t) and measured_temperature >= self.setpoint + 10.0:
            self.pid.u, self.pid.t_last, self.pid.pv_last = 2, t, measured_temperature
            return 2
        return self.pid.update(t, self.setpoint, measured_temperature)


class MotorLoop:
    """Kp 1.5, Ki 0.8, Kd 0, Ts 10 ms, PWM 0-255, no anti-windup."""

    def __init__(self):
        self.pid = PID(1.5, 0.8, 0.0, Ts=0.01, umin=0.0, umax=255.0)

    def update(self, t, target_rpm, measured_rpm):
        return self.pid.update(t, target_rpm, measured_rpm)


class DiameterLoop:
    """Kp 30, Ki 0, Kd 10, Ts 2 s, target rpm = 30 + correction in [1, 60]; runs only when enabled.

    sign=+1 reproduces the firmware (error = setpoint - measured). Physically, a thicker fiber requires
    a faster spool, which corresponds to sign=-1. The firmware sign is under review with the lab.
    """

    def __init__(self, setpoint=SETPOINTS["diameter"], base_rpm=30.0, sign=1.0):
        self.setpoint, self.enabled = setpoint, False
        self.pid = PID(30.0, 0.0, 10.0, Ts=2.0, umin=1.0, umax=60.0, bias=base_rpm, sign=sign)

    def enable(self, measured_diameter):
        self.enabled = True
        self.pid.reset()
        self.pid.pv_last = measured_diameter

    def update(self, t, measured_diameter):
        if not self.enabled:
            return self.pid.bias
        return self.pid.update(t, self.setpoint, measured_diameter)
