from twin.components.base import Block
from twin.physics import flow


class Nozzle(Block):
    """Rod melting and volumetric flow Q.

    rod_diameter 7 mm (DIAMETER_PREFORM, spooler.py). T_ok 74 degC: lowest hot-end temperature with fiber on the
    IG-028 run 2026-10-22 22:06 (0.280 mm at 74 degC, 0.285 mm at 80 degC, 0.30 mm above 105 degC). T_melt 60 degC assumed.
    k_flow 0.39: IG-028 run 2026-10-22, feed 0.2 rpm, spool 39 rpm, 97.8 degC, (0.254/0.403)^2, IQR 0.32-0.45.
    Single operating point; lumps errors in advance_per_rev, spool radius and melt efficiency. Back to 1.0 once calibrated."""
    INPUTS = ("feed_speed", "hot_end_temperature")
    OUTPUTS = ("flow_rate", "melt_efficiency")
    HEALTH_RANGE = {"clog": (0.0, 1.0)}

    def default_params(self):
        return {"rod_diameter": 7.0, "T_melt": 60.0, "T_ok": 74.0, "k_flow": 0.39}

    def default_health(self):
        return {"clog": 0.0}

    def step(self, u, dt):
        p = self.params
        eta = flow.melt_efficiency(u["hot_end_temperature"], p["T_melt"], p["T_ok"])
        Q = flow.volumetric_flow(p["rod_diameter"], u["feed_speed"], eta, self.health["clog"]) * p["k_flow"]
        return {"flow_rate": Q, "melt_efficiency": eta}
