from digital_twin_modeler import Block
from twin.physics import sensors


class Thermistor(Block):
    """NTC read through the ADC path (Beta equation) and the firmware low-pass. MIT GUI: loop 0.1 s, LPF tau 0.5 s (alpha 0.167); V3.0: 0.2 s, alpha 0.3."""
    INPUTS = ("hot_end_temperature", "t")
    OUTPUTS = ("measured_temperature",)
    HEALTH_RANGE = {"gain": (0.0, None), "offset": (None, None), "open_circuit": (0.0, 1.0)}

    def default_params(self):
        return {"Ts": 0.1, "alpha": 0.1667}

    def default_health(self):
        return {"gain": 1.0, "offset": 0.0, "open_circuit": 0.0}

    def initial_state(self):
        return {"t_last": -1e9, "filtered": 0.0}

    def step(self, u, dt):
        p, h, s = self.params, self.health, self.state
        if u["t"] - s["t_last"] >= p["Ts"] - 1e-9:
            T_true = h["gain"] * u["hot_end_temperature"] + h["offset"]
            adc = 0 if h["open_circuit"] >= 1.0 else sensors.thermistor_adc(T_true)
            s["filtered"] = sensors.ema(s["filtered"], sensors.thermistor_temperature(adc), p["alpha"])
            s["t_last"] = u["t"]
        return {"measured_temperature": s["filtered"]}
