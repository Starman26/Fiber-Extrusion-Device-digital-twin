from twin.components.base import Block
from twin.physics import flow


class FeedStepper(Block):
    """Open-loop stepper that pushes the rod. advance_per_rev 30.9 mm/rev estimated from the MIT GUI formula in spooler.py (25/28 * 11 * pi); measure."""
    INPUTS = ("feed_rpm",)
    OUTPUTS = ("feed_speed",)
    HEALTH_RANGE = {"step_loss": (0.0, 1.0)}

    def default_params(self):
        return {"advance_per_rev": 30.9}

    def default_health(self):
        return {"step_loss": 0.0}

    def step(self, u, dt):
        v = flow.feed_speed(u["feed_rpm"], self.params["advance_per_rev"])
        return {"feed_speed": v * (1.0 - self.health["step_loss"])}
