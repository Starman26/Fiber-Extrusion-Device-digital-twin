from twin.components.base import Block
from twin.physics import flow


class FeedStepper(Block):
    """Open-loop stepper that pushes the rod. V3.0: 0.35 rpm. advance_per_rev estimated (75 mm/rev for 1.00 mm at 30 rpm), measure."""
    INPUTS = ("feed_rpm",)
    OUTPUTS = ("feed_speed",)
    HEALTH_RANGE = {"step_loss": (0.0, 1.0)}

    def default_params(self):
        return {"advance_per_rev": 75.0}

    def default_health(self):
        return {"step_loss": 0.0}

    def step(self, u, dt):
        v = flow.feed_speed(u["feed_rpm"], self.params["advance_per_rev"])
        return {"feed_speed": v * (1.0 - self.health["step_loss"])}
