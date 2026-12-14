import random
from collections import deque

from digital_twin_modeler import Block
from twin.physics import sensors


class Camera(Block):
    """Raspberry Pi vision pipeline: pixel quantization, median(7), EMA(0.3). MIT GUI: 0.00671 mm/px (calibration before 2026-10-07), 1.7 samples/s measured; sigma_px assumed.

    min_speed (health, fault F9): below this take-up speed [mm/s] the camera loses the fiber and gives no new reading
    (the last one is held, like a dropped frame); 0, the nominal value, never. The speed at which the real camera
    fails is to measure."""
    INPUTS = ("fiber_diameter", "t", "take_up_speed")
    OUTPUTS = ("measured_diameter",)
    HEALTH_RANGE = {"bias": (None, None), "noise_mult": (0.0, None), "dropout": (0.0, 1.0), "min_speed": (0.0, None)}

    def default_params(self):
        return {"mm_per_px": 0.00671, "fps": 1.7, "sigma_px": 0.5, "median_window": 7, "alpha": 0.3}

    def default_health(self):
        return {"bias": 0.0, "noise_mult": 1.0, "dropout": 0.0, "min_speed": 0.0}

    def initial_state(self):
        return {"t_last": -1e9, "buffer": deque(maxlen=self.params["median_window"]), "filtered": None, "measured": 0.0}

    def step(self, u, dt):
        p, h, s = self.params, self.health, self.state
        if u["t"] - s["t_last"] >= 1.0 / p["fps"] - 1e-9:
            s["t_last"] = u["t"]
            lost = h["min_speed"] > 0.0 and u["take_up_speed"] < h["min_speed"]
            if not lost and random.random() >= h["dropout"]:
                px = (u["fiber_diameter"] + h["bias"]) / p["mm_per_px"] + random.gauss(0.0, p["sigma_px"] * h["noise_mult"])
                s["buffer"].append(round(px))
                median_px = sorted(s["buffer"])[len(s["buffer"]) // 2]
                s["filtered"] = median_px if s["filtered"] is None else sensors.ema(s["filtered"], median_px, p["alpha"])
                s["measured"] = s["filtered"] * p["mm_per_px"]
        return {"measured_diameter": s["measured"]}
