"""Discrete PID as implemented in the FrED V3.0 firmware: derivative on measurement, optional integral clamp."""


class PID:
    def __init__(self, kp, ki, kd, Ts, umin, umax, bias=0.0, sign=1.0, integral_limit=None, integer_output=False):
        self.kp, self.ki, self.kd, self.Ts = kp, ki, kd, Ts
        self.umin, self.umax, self.bias, self.sign = umin, umax, bias, sign
        self.integral_limit, self.integer_output = integral_limit, integer_output
        self.reset()

    def reset(self):
        self.t_last, self.pv_last, self.integral, self.u = None, None, 0.0, self.bias

    def due(self, t):
        return self.t_last is None or t - self.t_last >= self.Ts - 1e-9

    def update(self, t, setpoint, pv):
        if not self.due(t):
            return self.u
        error = self.sign * (setpoint - pv)
        self.integral += error * self.Ts
        if self.integral_limit is not None:
            self.integral = min(max(self.integral, -self.integral_limit), self.integral_limit)
        derivative = 0.0 if self.pv_last is None else self.sign * (pv - self.pv_last) / self.Ts
        u = self.bias + self.kp * error + self.ki * self.integral - self.kd * derivative
        u = min(max(u, self.umin), self.umax)
        self.u = int(u) if self.integer_output else u
        self.t_last, self.pv_last = t, pv
        return self.u
