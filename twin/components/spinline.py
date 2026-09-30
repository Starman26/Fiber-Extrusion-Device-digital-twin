from twin.components.base import Block
from twin.physics import spinline


class Spinline(Block):
    """Draw zone. Level 0: quasi-static mass conservation; filament_temperature accepted for level 1, unused here."""
    INPUTS = ("flow_rate", "take_up_speed", "filament_temperature")
    OUTPUTS = ("fiber_diameter",)
    HEALTH_RANGE = {}

    def initial_state(self):
        return {"d": 0.0}

    def step(self, u, dt):
        self.state["d"] = spinline.static_diameter(u["flow_rate"], u["take_up_speed"])
        return {"fiber_diameter": self.state["d"]}
