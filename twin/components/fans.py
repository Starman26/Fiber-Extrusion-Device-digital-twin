from twin.components.base import Block


class Fans(Block):
    """Cooling fans, open loop. V3.0: PWM 10/255. Output normalized to [0, 1]."""
    INPUTS = ("fan_pwm",)
    OUTPUTS = ("fan_level",)
    HEALTH_RANGE = {"efficiency": (0.0, 1.0)}

    def default_params(self):
        return {"pwm_max": 255.0}

    def default_health(self):
        return {"efficiency": 1.0}

    def step(self, u, dt):
        level = min(max(u["fan_pwm"], 0.0), self.params["pwm_max"]) / self.params["pwm_max"]
        return {"fan_level": level * self.health["efficiency"]}
