from twin.components.base import Block
from twin.physics import kinematics


class Spool(Block):
    """Take-up spool. r0 7.6 mm (DIAMETER_SPOOL 15.2 mm in spooler.py); transmission_ratio and width assumed."""
    INPUTS = ("rpm", "fiber_diameter")
    OUTPUTS = ("take_up_speed", "spool_radius")
    HEALTH_RANGE = {"belt_slip": (0.0, 1.0)}

    def default_params(self):
        return {"r0": 7.6, "transmission_ratio": 1.0, "width": 40.0}

    def default_health(self):
        return {"belt_slip": 0.0}

    def initial_state(self):
        return {"r": self.params["r0"]}

    def step(self, u, dt):
        p, s = self.params, self.state
        v_t = kinematics.take_up_speed(u["rpm"], s["r"], p["transmission_ratio"], self.health["belt_slip"])
        s["r"] += kinematics.spool_radius_rate(u["fiber_diameter"], v_t, s["r"], p["width"]) * dt
        return {"take_up_speed": v_t, "spool_radius": s["r"]}
