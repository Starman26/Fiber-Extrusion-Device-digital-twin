from twin.components.base import Block
from twin.physics import flow


class Nozzle(Block):
    """Melts the rod and delivers the volumetric flow Q. rod_diameter 7 mm (DIAMETER_PREFORM in spooler.py); T_ok 74 degC: full flow
    down to 74 degC, the lowest hot-end temperature reached with fiber (IG-028 run 2026-10-22 22:06: 0.280 mm at 74 degC,
    0.285 mm at 80 degC, 0.30 mm above 105 degC); T_melt 60 degC assumed (no data below 74 degC).

    k_flow is a provisional flow factor identified on the Keyence IG-028 run of 2026-10-22 (feed 0.2 rpm, spool 39 rpm, 97.8 degC:
    measured 0.254 mm vs 0.403 mm predicted -> k = (0.254/0.403)^2 = 0.39, IQR 0.32-0.45). One operating point only: it absorbs
    whatever is off in advance_per_rev (30.9 mm/rev, never measured), the spool radius/transmission or the melt efficiency.
    Set it back to 1.0 once the stepper advance is measured and the sensor gain is calibrated near 0.25 mm."""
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
