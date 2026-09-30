from twin.components.base import Block
from twin.physics import thermal


class Heater(Block):
    """Hot-end thermal mass. Level 0 first order; K, tau assumed, identify with a PWM step (V3.0 PWM range 2-15)."""
    INPUTS = ("heater_pwm", "feed_speed")
    OUTPUTS = ("hot_end_temperature",)
    HEALTH_RANGE = {"efficiency": (0.0, 1.0)}

    def default_params(self):
        return {"K": 12.0, "tau": 60.0, "T_amb": 25.0}

    def default_health(self):
        return {"efficiency": 1.0}

    def initial_state(self):
        return {"T": self.params["T_amb"]}

    def step(self, u, dt):
        p, s = self.params, self.state
        u_h = u["heater_pwm"] * self.health["efficiency"]
        s["T"] += thermal.first_order_temperature_rate(s["T"], u_h, p["K"], p["tau"], p["T_amb"]) * dt
        return {"hot_end_temperature": s["T"]}
