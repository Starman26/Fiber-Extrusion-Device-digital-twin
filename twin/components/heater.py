from collections import deque

from digital_twin_modeler import Block
from twin.physics import thermal


class Heater(Block):
    """Hot-end thermal mass, level 1 (FrED_modeling.pdf eq. 70), losses on T(t - tau). heater_pwm in % of u_max.

    K2, K_conv, K1, tau identified on the MIT FrED (exp1, 2026-10-05). K_feed not identified (0)."""
    INPUTS = ("heater_pwm", "feed_speed")
    OUTPUTS = ("hot_end_temperature",)
    HEALTH_RANGE = {"efficiency": (0.0, 1.0), "stuck_on": (0.0, 1.0)}   # stuck_on: fault F11, driver at full duty

    def default_params(self):
        return {"K2": 0.92, "K_conv": 0.00093, "K1": 3.72e-12, "K_feed": 0.0, "tau": 20.0, "T_amb": 21.7, "u_max": 100.0}

    def default_health(self):
        return {"efficiency": 1.0, "stuck_on": 0.0}

    def initial_state(self):
        return {"T": self.params["T_amb"], "T_tau": self.params["T_amb"], "history": None}

    def _delayed(self, value, dt):
        steps = int(round(self.params["tau"] / dt))
        if steps <= 0:
            return value
        buffer = self.state["history"]
        if buffer is None or buffer.maxlen != steps:
            buffer = deque([self.state["T_tau"]] * steps, maxlen=steps)
            self.state["history"] = buffer
        out = buffer[0]
        buffer.append(value)
        return out

    def step(self, u, dt):
        p, s = self.params, self.state
        s["T_tau"] = self._delayed(s["T"], dt)
        stuck = self.health["stuck_on"]
        u_h = self.health["efficiency"] * (u["heater_pwm"] * (1.0 - stuck) + p["u_max"] * stuck) / p["u_max"]
        s["T"] += thermal.hot_end_rate(s["T_tau"], u_h, u["feed_speed"], p["T_amb"],
                                       p["K2"], p["K_conv"], p["K_feed"], p["K1"]) * dt
        return {"hot_end_temperature": s["T"]}
