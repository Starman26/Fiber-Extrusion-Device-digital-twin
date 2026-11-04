"""The two control loops of the MIT FrED GUI (fred-device: controller.py, extruder.py, spooler.py), as they run on the
Raspberry Pi of Work Station 8. Gains, setpoints and the spooler setpoint are run inputs; the GUI defaults are the
defaults here. There is no diameter loop in that GUI (it is commented out), so the spooler tracks a constant rpm.
"""

SETPOINTS = {"temperature": 93.0, "diameter": 0.35, "rpm": 30.0, "feed_rpm": 0.2, "fan_pwm": 30.0}
TEMPERATURE_GAINS = {"kp": 1.0, "ki": 0.001, "kd": 0.05}
MOTOR_GAINS = {"kp": 0.5, "ki": 0.5, "kd": 0.05}
MOTOR_CALIBRATION = {"slope": 2.5377984045767166, "intercept": -51.304312538704494}


class TemperaturePID:
    """controller.py PID on the filtered temperature: derivative on measurement, no integral clamp, output 0-100 % duty,
    loop period 0.1 s. first_dt reproduces the GUI's windup (its first sample uses the time since program start).
    touch(t) is what the heater open loop does in extruder.py: it advances the shared clock without controlling."""

    def __init__(self, setpoint=SETPOINTS["temperature"], kp=None, ki=None, kd=None, Ts=0.1, first_dt=None):
        g = {**TEMPERATURE_GAINS, **{k: v for k, v in (("kp", kp), ("ki", ki), ("kd", kd)) if v is not None}}
        self.setpoint, self.kp, self.ki, self.kd, self.Ts, self.first_dt = setpoint, g["kp"], g["ki"], g["kd"], Ts, first_dt
        self.reset()

    def reset(self):
        self.t_last, self.integral, self.prev_measurement, self.u, self.started = None, 0.0, 0.0, 0.0, False

    def due(self, t):
        return self.t_last is None or t - self.t_last > self.Ts - 1e-9

    def touch(self, t):
        if self.due(t):
            self.t_last, self.started = t, True

    def update(self, t, measurement):
        if not self.due(t):
            return self.u
        dt = (self.first_dt if self.first_dt is not None else self.Ts) if not self.started else t - self.t_last
        self.started, self.t_last = True, t
        error = self.setpoint - measurement
        self.integral += error * dt
        derivative = -(measurement - self.prev_measurement) / dt
        self.prev_measurement = measurement
        self.u = min(100.0, max(0.0, self.kp * error + self.ki * self.integral + self.kd * derivative))
        return self.u


class SpoolerPID:
    """spooler.py closed loop: PID on rpm with derivative on the error and integral clamped to +-100, output in rpm
    mapped to duty % with the calibration line of calibration.yaml, clamped to 0-100. Loop period 0.1 s.
    touch(t) is the open-loop function advancing the shared clock."""

    def __init__(self, setpoint=SETPOINTS["rpm"], kp=None, ki=None, kd=None, Ts=0.1, calibration=None):
        g = {**MOTOR_GAINS, **{k: v for k, v in (("kp", kp), ("ki", ki), ("kd", kd)) if v is not None}}
        self.setpoint, self.kp, self.ki, self.kd, self.Ts = setpoint, g["kp"], g["ki"], g["kd"], Ts
        self.calibration = {**MOTOR_CALIBRATION, **(calibration or {})}
        self.reset()

    def reset(self):
        self.t_last, self.integral, self.prev_error, self.u, self.started = None, 0.0, 0.0, 0.0, False

    def due(self, t):
        return self.t_last is None or t - self.t_last > self.Ts - 1e-9

    def touch(self, t):
        if self.due(t):
            self.t_last, self.started = t, True

    def update(self, t, setpoint, measurement):
        if not self.due(t):
            return self.u
        dt = self.Ts if not self.started else t - self.t_last
        self.started, self.t_last = True, t
        error = setpoint - measurement
        self.integral = min(100.0, max(-100.0, self.integral + error * dt))
        derivative = (error - self.prev_error) / dt
        self.prev_error = error
        output_rpm = self.kp * error + self.ki * self.integral + self.kd * derivative
        duty = self.calibration["slope"] * output_rpm + self.calibration["intercept"]
        self.u = min(100.0, max(0.0, duty))
        return self.u
