from twin.components.base import Block
from twin.physics import thermal


class FilamentTemperature(Block):
    """Filament thermal state between nozzle and spool. Level 0: follows the hot-end with fan cooling; alpha_f, K_cf assumed."""
    INPUTS = ("hot_end_temperature", "fan_level")
    OUTPUTS = ("filament_temperature",)
    HEALTH_RANGE = {}

    def default_params(self):
        return {"alpha_f": 1.0, "K_cf": 2.0, "T_amb": 21.7}

    def initial_state(self):
        return {"T_f": self.params["T_amb"]}

    def step(self, u, dt):
        p, s = self.params, self.state
        s["T_f"] += thermal.filament_temperature_rate(s["T_f"], u["hot_end_temperature"], u["fan_level"],
                                                      p["T_amb"], p["alpha_f"], p["K_cf"]) * dt
        return {"filament_temperature": s["T_f"]}
