from twin.components.base import Block
from twin.physics import motor


class DCMotor(Block):
    """Spool DC motor, level 1: duty [%] to rpm line with dead zone, first-order lag.

    u_min, tau: exp2b without fiber (2026-10-05). K, rpm0: refit with fiber on the 2026-11-09 run
    (30/49.4/53.8 rpm at 26.8/76.0/83.5 % duty, residual < 0.8 rpm; exp2b fit was 0.468 / 13.2)."""
    INPUTS = ("motor_pwm",)
    OUTPUTS = ("rpm",)
    HEALTH_RANGE = {"friction": (1.0, None), "drive_gain": (0.0, 1.0)}

    def default_params(self):
        return {"K": 0.410, "rpm0": 18.9, "u_min": 15.0, "u_width": 1.0, "tau": 0.4}

    def default_health(self):
        return {"friction": 1.0, "drive_gain": 1.0}

    def initial_state(self):
        return {"rpm": 0.0}

    def step(self, u, dt):
        p, s = self.params, self.state
        # drive_gain scales the duty, same as twin_faults.py on the Pi
        rpm_ss = motor.static_rpm(u["motor_pwm"] * self.health["drive_gain"], p["K"], p["rpm0"], p["u_min"], p["u_width"]) / self.health["friction"]
        s["rpm"] += motor.first_order_rate(s["rpm"], rpm_ss, p["tau"]) * dt
        return {"rpm": s["rpm"]}
