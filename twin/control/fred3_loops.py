"""FrED 3.0 control loops: the EduFrED_V3.0_ESP32 firmware tasks, with the gains the FrED 3.0 GUI sends.

The firmware works in PWM counts (0-255); the twin plant and the session CSV use % of full PWM, so outputs are
returned as counts * 100 / 255 (heater max 15 counts = 5.88 %). Gains, setpoints and on/off come from the GUI (run
inputs); the GUI default for every gain is 0.4.

Firmware behaviour replicated (PIDTempTask, PIDMotorTask, PIDDiameterTask):
  temperature  Ts 0.2 s on the filtered reading, derivative on measurement, integral clamp +-50, output int(0..15);
               output 0 without touching integral/derivative state when T >= setpoint + 10; inactive: integral 0.
  spooler      Ts 10 ms on |rpm|, derivative on measurement, no integral clamp, output 0..255 (truncated by ledcWrite);
               inactive: integral 0, output 0.
  diameter     Ts 2 s, error = setpoint - measured (firmware sign), derivative on measurement, target rpm = 30 +
               correction clamped 1..60 (baseRPM is a firmware constant, not the GUI spooler setpoint); inactive:
               integral 0, prev = measured; while active it owns the spooler setpoint.
"""
COUNTS = 255.0
GUI_GAIN = 0.4
SETPOINTS = {"temperature": 100.0, "diameter": 0.40, "rpm": 30.0, "feed_rpm": 0.2, "fan_pwm": 65.0}


def pct(counts):
    return counts * 100.0 / COUNTS


class Fred3TemperatureLoop:
    def __init__(self, setpoint=SETPOINTS["temperature"], kp=GUI_GAIN, ki=GUI_GAIN, kd=GUI_GAIN, Ts=0.2):
        self.setpoint, self.kp, self.ki, self.kd, self.Ts = setpoint, kp, ki, kd, Ts
        self.t_last, self.integral, self.prev, self.counts = None, 0.0, None, 0

    def due(self, t):
        return self.t_last is None or t - self.t_last >= self.Ts - 1e-9

    def idle(self, t, measured):
        """PID off (open loop or stopped)."""
        if self.due(t):
            self.t_last, self.integral, self.prev, self.counts = t, 0.0, measured, 0

    def update(self, t, measured):
        if not self.due(t):
            return pct(self.counts)
        self.t_last = t
        if self.prev is None:
            self.prev = measured
        if measured >= self.setpoint + 10.0:
            self.counts = 0
        else:
            error = self.setpoint - measured
            self.integral = min(max(self.integral + error * self.Ts, -50.0), 50.0)
            derivative = (measured - self.prev) / self.Ts
            self.prev = measured
            u = self.kp * error + self.ki * self.integral - self.kd * derivative
            self.counts = int(min(max(u, 0.0), 15.0))
        return pct(self.counts)


class Fred3MotorLoop:
    def __init__(self, kp=GUI_GAIN, ki=GUI_GAIN, kd=GUI_GAIN, Ts=0.01):
        self.kp, self.ki, self.kd, self.Ts = kp, ki, kd, Ts
        self.t_last, self.integral, self.prev, self.counts = None, 0.0, None, 0.0

    def due(self, t):
        return self.t_last is None or t - self.t_last >= self.Ts - 1e-9

    def idle(self, t, measured):
        if self.due(t):
            self.t_last, self.integral, self.prev, self.counts = t, 0.0, abs(measured), 0.0

    def update(self, t, target_rpm, measured):
        if not self.due(t):
            return pct(self.counts)
        self.t_last = t
        rpm = abs(measured)
        if self.prev is None:
            self.prev = rpm
        error = target_rpm - rpm
        self.integral += error * self.Ts
        derivative = (rpm - self.prev) / self.Ts
        self.prev = rpm
        u = self.kp * error + self.ki * self.integral - self.kd * derivative
        self.counts = float(int(min(max(u, 0.0), 255.0)))
        return pct(self.counts)


class Fred3DiameterLoop:
    BASE_RPM, RPM_MIN, RPM_MAX = 30.0, 1.0, 60.0

    def __init__(self, setpoint=SETPOINTS["diameter"], kp=GUI_GAIN, ki=GUI_GAIN, kd=GUI_GAIN, Ts=2.0):
        self.setpoint, self.kp, self.ki, self.kd, self.Ts = setpoint, kp, ki, kd, Ts
        self.t_last, self.integral, self.prev, self.target = None, 0.0, None, None

    def due(self, t):
        return self.t_last is None or t - self.t_last >= self.Ts - 1e-9

    def idle(self, t, measured):
        if self.due(t):
            self.t_last, self.integral, self.prev = t, 0.0, measured

    def update(self, t, measured):
        """Spooler target rpm (None until the first sample after enabling)."""
        if not self.due(t):
            return self.target
        self.t_last = t
        if self.prev is None:
            self.prev = measured
        error = self.setpoint - measured
        self.integral += error * self.Ts
        derivative = (measured - self.prev) / self.Ts
        self.prev = measured
        correction = self.kp * error + self.ki * self.integral - self.kd * derivative
        self.target = min(max(self.BASE_RPM + correction, self.RPM_MIN), self.RPM_MAX)
        return self.target
