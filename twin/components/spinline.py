from twin.components.base import Block
from twin.physics import spinline


class Spinline(Block):
    """Draw zone. Level 0: quasi-static mass conservation capped at the nozzle diameter (d_max, assumed 2 mm, measure).
    Level 1 (default): the mass-conservation diameter times a draw factor identified on the IG-028 run of 2026-10-22 22:06
    (9 plateaus at 39 rpm / feed 0.2, hot-end 78-107 degC, fan 0-90 %), reached with a first-order lag:
        f = 1 + c_T (T - 97) + c_fan (fan_level - 0.3)
    The fan is what moves the diameter: -11.7 % from 0 to 100 % (leave-one-plateau-out -5..-13 %). The hot-end temperature
    has no significant effect in that range (+1.8 % per 10 degC, uncertainty of the same size), so c_T is kept small.
    tau_d 25 s: the diameter reached 63 % of a fan step in 23-33 s on three steps (it includes the filament's thermal lag).
    That run was ~15 % thicker than the 2026-10-22 00:23 run at the same inputs; k_flow (nozzle) keeps the first run.
    Fiber present only while the spool pulls it: the target is multiplied by drawing(v_t) (0 below v_min, 1 above
    v_min + v_band), and with no take-up the diameter falls with tau_off instead of tau_d (assumed values, measure).
    k_sync (1 in the model) is the level correction that twin/sync.py adapts from the IG-028."""
    INPUTS = ("flow_rate", "take_up_speed", "hot_end_temperature", "fan_level", "filament_temperature")
    OUTPUTS = ("fiber_diameter",)
    HEALTH_RANGE = {}

    def default_params(self):
        return {"d_max": 2.0, "level": 1, "c_T": 0.0018, "c_fan": -0.117, "T_ref": 97.0, "fan_ref": 0.3, "tau_d": 25.0,
                "v_min": 2.0, "v_band": 2.0, "tau_off": 2.0, "k_sync": 1.0}

    def initial_state(self):
        return {"d": 0.0}

    def step(self, u, dt):
        p = self.params
        d_mass = spinline.static_diameter(u["flow_rate"], u["take_up_speed"], p["d_max"])
        if p["level"] < 1:
            self.state["d"] = d_mass
            return {"fiber_diameter": self.state["d"]}
        chi = spinline.drawing(u["take_up_speed"], p["v_min"], p["v_band"])
        target = p["k_sync"] * chi * d_mass * spinline.draw_factor(u["hot_end_temperature"], u["fan_level"], p["c_T"], p["c_fan"], p["T_ref"], p["fan_ref"])
        tau = p["tau_d"] * chi + p["tau_off"] * (1.0 - chi)
        self.state["d"] += (target - self.state["d"]) / tau * dt
        return {"fiber_diameter": self.state["d"]}
