from digital_twin_modeler import Block
from twin.physics import spinline


class Spinline(Block):
    """Draw zone.

    Level 0: mass-conservation diameter capped at d_max (2 mm, assumed).
    Level 1 (default): d_mass * draw_factor * drawing(v_t), first-order lag tau_d (tau_off when not drawing).
    IG-028 run 2026-10-22 22:06 (9 plateaus, 39 rpm, feed 0.2, 78-107 degC, fan 0-90 %):
    c_fan -0.117 (leave-one-out -0.05..-0.13), c_T +0.0018 1/degC (not significant), tau_d 25 s (63 % in 23-33 s).
    That run was ~15 % thicker than the 00:23 run at the same inputs; k_flow uses the 00:23 run.
    v_min, v_band, tau_off assumed. k_sync: level correction adapted by twin/sync.py.
    can_break (health, fault F11): 1 lets the fiber break above T_break (assumed); the break latches and the spinline
    stops drawing until can_break is back to 0 (fiber threaded again). 0, the nominal value, leaves the model as above."""
    INPUTS = ("flow_rate", "take_up_speed", "hot_end_temperature", "fan_level", "filament_temperature")
    OUTPUTS = ("fiber_diameter",)
    HEALTH_RANGE = {"can_break": (0.0, 1.0)}

    def default_params(self):
        return {"d_max": 2.0, "level": 1, "c_T": 0.0018, "c_fan": -0.117, "T_ref": 97.0, "fan_ref": 0.3, "tau_d": 25.0,
                "v_min": 2.0, "v_band": 2.0, "tau_off": 2.0, "k_sync": 1.0, "T_break": 127.0}

    def default_health(self):
        return {"can_break": 0.0}

    def initial_state(self):
        return {"d": 0.0, "broken": 0.0}

    def step(self, u, dt):
        p = self.params
        d_mass = spinline.static_diameter(u["flow_rate"], u["take_up_speed"], p["d_max"])
        if p["level"] < 1:
            self.state["d"] = d_mass
            return {"fiber_diameter": self.state["d"]}
        over = min(max((u["hot_end_temperature"] - p["T_break"]) * 10.0, 0.0), 1.0)
        self.state["broken"] = self.health["can_break"] * max(self.state["broken"], over)
        chi = spinline.drawing(u["take_up_speed"], p["v_min"], p["v_band"]) * (1.0 - self.state["broken"])
        target = p["k_sync"] * chi * d_mass * spinline.draw_factor(u["hot_end_temperature"], u["fan_level"], p["c_T"], p["c_fan"], p["T_ref"], p["fan_ref"])
        tau = p["tau_d"] * chi + p["tau_off"] * (1.0 - chi)
        self.state["d"] += (target - self.state["d"]) / tau * dt
        return {"fiber_diameter": self.state["d"]}
