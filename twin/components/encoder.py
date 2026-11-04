import math

from twin.components.base import Block
from twin.physics import sensors


class Encoder(Block):
    """LS7366R quadrature counter: 4704 counts/rev, absolute value. MIT GUI samples every 0.1 s (V3.0: 10 ms)."""
    INPUTS = ("rpm", "t")
    OUTPUTS = ("measured_rpm",)
    HEALTH_RANGE = {"missed_counts": (0.0, 1.0)}

    def default_params(self):
        return {"counts_per_rev": 4704.0, "Ts": 0.1}

    def default_health(self):
        return {"missed_counts": 0.0}

    def initial_state(self):
        return {"position": 0.0, "last_count": 0, "t_last": -1e9, "measured": 0.0}

    def step(self, u, dt):
        p, s = self.params, self.state
        s["position"] += u["rpm"] / 60.0 * p["counts_per_rev"] * dt * (1.0 - self.health["missed_counts"])
        if u["t"] - s["t_last"] >= p["Ts"] - 1e-9:
            count = math.floor(s["position"])
            s["measured"] = sensors.encoder_rpm(count - s["last_count"], p["counts_per_rev"], p["Ts"])
            s["last_count"], s["t_last"] = count, u["t"]
        return {"measured_rpm": s["measured"]}
