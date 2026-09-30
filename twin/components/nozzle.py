from twin.components.base import Block
from twin.physics import flow


class Nozzle(Block):
    """Melts the rod and delivers the volumetric flow Q. rod_diameter measured (6 mm); T_melt, T_ok assumed."""
    INPUTS = ("feed_speed", "hot_end_temperature")
    OUTPUTS = ("flow_rate", "melt_efficiency")
    HEALTH_RANGE = {"clog": (0.0, 1.0)}

    def default_params(self):
        return {"rod_diameter": 6.0, "T_melt": 100.0, "T_ok": 115.0}

    def default_health(self):
        return {"clog": 0.0}

    def step(self, u, dt):
        p = self.params
        eta = flow.melt_efficiency(u["hot_end_temperature"], p["T_melt"], p["T_ok"])
        Q = flow.volumetric_flow(p["rod_diameter"], u["feed_speed"], eta, self.health["clog"])
        return {"flow_rate": Q, "melt_efficiency": eta}
