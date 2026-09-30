from twin.components.base import Block
from twin.physics import motor


class DCMotor(Block):
    """Spool drive motor. Level 0 first order in rpm per PWM count; K, tau assumed, identify with a PWM step."""
    INPUTS = ("motor_pwm",)
    OUTPUTS = ("rpm",)
    HEALTH_RANGE = {"friction": (1.0, None)}

    def default_params(self):
        return {"K": 0.25, "tau": 0.15}

    def default_health(self):
        return {"friction": 1.0}

    def initial_state(self):
        return {"rpm": 0.0}

    def step(self, u, dt):
        p, s = self.params, self.state
        K_eff = p["K"] / self.health["friction"]
        s["rpm"] += motor.first_order_rpm_rate(s["rpm"], u["motor_pwm"], K_eff, p["tau"]) * dt
        return {"rpm": s["rpm"]}
