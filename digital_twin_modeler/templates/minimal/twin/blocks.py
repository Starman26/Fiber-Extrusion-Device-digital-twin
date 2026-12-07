"""Blocks of the twin: one class per physical part. Signals in (INPUTS), signals out (OUTPUTS), parameters with their
unit and where the value comes from. This example is a heated chamber; replace it with your system.

    controller   PI loop on the measured temperature     setpoint, measured_temperature -> duty
    heater       first-order thermal plant               duty -> temperature
    thermometer  sensor lag                              temperature -> measured_temperature
"""
from digital_twin_modeler import Block


class Controller(Block):
    """PI controller, output 0-100 % duty."""
    INPUTS = ("setpoint", "measured_temperature")
    OUTPUTS = ("duty",)

    def default_params(self):
        return {"kp": 4.0, "ki": 0.2}                   # % per C, % per C s (example values)

    def initial_state(self):
        return {"integral": 0.0}

    def step(self, u, dt):
        error = u["setpoint"] - u["measured_temperature"]
        duty = self.params["kp"] * error + self.params["ki"] * (self.state["integral"] + error * dt)
        if 0.0 <= duty <= 100.0:                        # integrate only while not saturated
            self.state["integral"] += error * dt
        return {"duty": min(100.0, max(0.0, duty))}


class Heater(Block):
    """T' = (T_ambient + K * duty / 100 - T) / tau"""
    INPUTS = ("duty",)
    OUTPUTS = ("temperature",)

    def default_params(self):
        return {"K": 80.0,                              # C above ambient at 100 % duty (example; measure on your system)
                "tau": 40.0,                            # s (example)
                "T_ambient": 22.0}                      # C

    def initial_state(self):
        return {"T": self.params["T_ambient"]}

    def step(self, u, dt):
        p = self.params
        self.state["T"] += (p["T_ambient"] + p["K"] * u["duty"] / 100.0 - self.state["T"]) / p["tau"] * dt
        return {"temperature": self.state["T"]}


class Thermometer(Block):
    """First-order sensor lag."""
    INPUTS = ("temperature",)
    OUTPUTS = ("measured_temperature",)

    def default_params(self):
        return {"tau": 1.0}                             # s (example)

    def initial_state(self):
        return {"reading": None}

    def step(self, u, dt):
        if self.state["reading"] is None:
            self.state["reading"] = u["temperature"]
        self.state["reading"] += (u["temperature"] - self.state["reading"]) * min(1.0, dt / self.params["tau"])
        return {"measured_temperature": self.state["reading"]}
