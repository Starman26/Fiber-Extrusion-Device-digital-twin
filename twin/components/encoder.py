import math
import random

from digital_twin_modeler import Block
from twin.physics import sensors


class Encoder(Block):
    """LS7366R quadrature counter: 4704 counts/rev, absolute value. MIT GUI samples every 0.1 s (V3.0: 10 ms).

    rpm_discard: readings above it become 0 (MIT GUI spooler.py: abs(rpm) > 65 -> 0); 0 = no discard, as in the
    EduFrED V3.0 ESP32 firmware. Health (fault F2): missed_counts, fraction of counts lost; glitch_rate, fraction of
    samples read wrong over SPI, scaled by a factor drawn in glitch_gain (x1.5 to x4, assumed, measure)."""
    INPUTS = ("rpm", "t")
    OUTPUTS = ("measured_rpm",)
    HEALTH_RANGE = {"missed_counts": (0.0, 1.0), "glitch_rate": (0.0, 1.0)}

    def default_params(self):
        return {"counts_per_rev": 4704.0, "Ts": 0.1, "rpm_discard": 0.0, "glitch_gain_min": 1.5, "glitch_gain_max": 4.0}

    def default_health(self):
        return {"missed_counts": 0.0, "glitch_rate": 0.0}

    def initial_state(self):
        return {"position": 0.0, "last_count": 0, "t_last": -1e9, "measured": 0.0}

    def step(self, u, dt):
        p, s = self.params, self.state
        s["position"] += u["rpm"] / 60.0 * p["counts_per_rev"] * dt * (1.0 - self.health["missed_counts"])
        if u["t"] - s["t_last"] >= p["Ts"] - 1e-9:
            count = math.floor(s["position"])
            measured = sensors.encoder_rpm(count - s["last_count"], p["counts_per_rev"], p["Ts"])
            if self.health["glitch_rate"] > 0.0 and random.random() < self.health["glitch_rate"]:
                measured *= random.uniform(p["glitch_gain_min"], p["glitch_gain_max"])
            if p["rpm_discard"] > 0.0 and abs(measured) > p["rpm_discard"]:
                measured = 0.0
            s["measured"] = measured
            s["last_count"], s["t_last"] = count, u["t"]
        return {"measured_rpm": s["measured"]}
