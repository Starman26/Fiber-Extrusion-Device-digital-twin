from twin.components.base import Block
from twin.physics import motor


class DCMotor(Block):
    """Spool drive motor, level 1: static duty-to-rpm line with a dead zone, first-order mechanical lag.
    motor_pwm is a duty in %. K, rpm0, u_min and tau identified on the MIT FrED without fiber (exp2b, 2026-10-05)."""
    INPUTS = ("motor_pwm",)
    OUTPUTS = ("rpm",)
    HEALTH_RANGE = {"friction": (1.0, None)}

    def default_params(self):
        return {"K": 0.468, "rpm0": 13.2, "u_min": 15.0, "u_width": 1.0, "tau": 0.4}

    def default_health(self):
        return {"friction": 1.0}

    def initial_state(self):
        return {"rpm": 0.0}

    def step(self, u, dt):
        p, s = self.params, self.state
        rpm_ss = motor.static_rpm(u["motor_pwm"], p["K"], p["rpm0"], p["u_min"], p["u_width"]) / self.health["friction"]
        s["rpm"] += motor.first_order_rate(s["rpm"], rpm_ss, p["tau"]) * dt
        return {"rpm": s["rpm"]}
