import math

from digital_twin_modeler import Block
from twin.physics import flow


class FeedStepper(Block):
    """Open-loop rod feed stepper. advance_per_rev 30.9 mm/rev estimated from spooler.py (25/28 * 11 * pi), measure.

    surge (health, fault F6, feed surging): while 1 the feed is surge_low for the first third of every surge_period
    and surge_high for the rest (voids or intermittent feeding; values assumed)."""
    INPUTS = ("feed_rpm",)
    OUTPUTS = ("feed_speed",)
    HEALTH_RANGE = {"step_loss": (0.0, 1.0), "surge": (0.0, 1.0)}

    def default_params(self):
        return {"advance_per_rev": 30.9, "surge_low": 0.2, "surge_high": 1.4, "surge_period": 60.0}

    def default_health(self):
        return {"step_loss": 0.0, "surge": 0.0}

    def initial_state(self):
        return {"t_surge": 0.0}

    def step(self, u, dt):
        p, h = self.params, self.health
        self.state["t_surge"] += h["surge"] * dt
        wave = math.sin(2.0 * math.pi * self.state["t_surge"] / p["surge_period"] + math.pi / 6.0)
        starved = min(max((wave - 0.5) * 1000.0, 0.0), 1.0)
        factor = 1.0 + h["surge"] * (starved * (p["surge_low"] - 1.0) + (1.0 - starved) * (p["surge_high"] - 1.0))
        v = flow.feed_speed(u["feed_rpm"], p["advance_per_rev"])
        return {"feed_speed": v * (1.0 - h["step_loss"]) * factor}
