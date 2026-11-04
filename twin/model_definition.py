"""Editable physics of the FrED digital twin. This file is the source of truth.

Edit it here. The app only displays it (Equations view); it never writes this file.
Equations are Python expressions over the block symbols; "rate" equations are integrated (target += expr * dt);
"delay" equations hold the value of expr from `delay` seconds ago (target is a state that gives the initial value).
Symbols map Python names to the LaTeX shown in the app and copied for the paper.

Levels: heater and DC motor are level 1, identified on the MIT FrED of Work Station 8 (2026-10-05, see
validation/data/exp1_thermal_fit.json and exp2b_motor_fit.json). The rest is level 0.
Sources: "identified <exp>" measured on the machine, "firmware" from the device code, "measured" by hand,
"estimated" derived from firmware constants, "assumed" placeholder to be measured.
"""


def p(value, unit, source):
    return {"value": value, "unit": unit, "source": source}


def eq(target, expr, kind="value", delay=None):
    out = {"target": target, "kind": kind, "expr": expr}
    if delay is not None:
        out["delay"] = delay
    return out


BLOCKS = [
    {
        "id": "stepper",
        "title": "Feed stepper",
        "inputs": ["feed_rpm"],
        "outputs": ["feed_speed"],
        "symbols": {"feed_rpm": "n_s", "feed_speed": "v_f", "step_loss": "s_{loss}"},
        "params": {"p": p(30.9, "mm/rev", "estimated")},
        "health": {"step_loss": 0},
        "health_range": {"step_loss": [0, 1]},
        "state": {},
        "equations": [
            eq("feed_speed", "feed_rpm / 60 * p * (1 - step_loss)"),
        ],
    },
    {
        "id": "nozzle",
        "title": "Nozzle",
        "inputs": ["feed_speed", "hot_end_temperature"],
        "outputs": ["flow_rate", "melt_efficiency"],
        "symbols": {"feed_speed": "v_f", "hot_end_temperature": "T", "flow_rate": "Q", "melt_efficiency": "\\eta_m", "clog": "c"},
        "params": {"D_r": p(7, "mm", "firmware"), "T_melt": p(60, "degC", "assumed"), "T_ok": p(74, "degC", "identified 2026-10-22 22:06"),
                   "k_Q": p(0.39, "-", "identified")},
        "health": {"clog": 0},
        "health_range": {"clog": [0, 1]},
        "state": {},
        "equations": [
            eq("melt_efficiency", "clip((hot_end_temperature - T_melt) / (T_ok - T_melt), 0, 1)"),
            # k_Q: provisional flow factor from the IG-028 run of 2026-10-22 (one operating point); see Nozzle in components
            eq("flow_rate", "pi / 4 * D_r**2 * feed_speed * melt_efficiency * (1 - clog) * k_Q"),
        ],
    },
    {
        "id": "heater",
        "title": "Heater (hot-end)",
        "inputs": ["heater_pwm", "feed_speed"],
        "outputs": ["hot_end_temperature"],
        "symbols": {"heater_pwm": "u_h", "feed_speed": "v_f", "hot_end_temperature": "T_{out}", "efficiency": "\\eta",
                    "T_tau": "T_{\\tau}", "K2": "K_2", "K1": "K_1", "K_conv": "K_{conv}", "K_feed": "K_{feed}", "u_max": "u_{max}"},
        "params": {
            "K2": p(0.92, "degC/s per unit duty", "identified exp1 2026-10-05"),
            "K_conv": p(0.00093, "1/s", "identified exp1 2026-10-05"),
            "K1": p(3.72e-12, "1/(K^3 s)", "identified exp1 2026-10-05"),
            "K_feed": p(0, "1/(s mm/s)", "assumed"),
            "tau": p(20, "s", "identified exp1 2026-10-05"),
            "T_amb": p(21.7, "degC", "measured 2026-10-05"),
            "u_max": p(100, "%", "firmware"),
        },
        "health": {"efficiency": 1},
        "health_range": {"efficiency": [0, 1]},
        "state": {"T": "T_amb", "T_tau": "T_amb"},
        "equations": [
            eq("T_tau", "T", kind="delay", delay="tau"),
            eq("T", "K2 * efficiency * heater_pwm / u_max - K_conv * (T_tau - T_amb) - K_feed * feed_speed * (T_tau - T_amb) - K1 * ((T_tau + 273.15)**4 - (T_amb + 273.15)**4)", kind="rate"),
            eq("hot_end_temperature", "T"),
        ],
    },
    {
        "id": "motor",
        "title": "DC motor",
        "inputs": ["motor_pwm"],
        "outputs": ["rpm"],
        "symbols": {"motor_pwm": "u_m", "rpm": "n", "friction": "f", "rpm_ss": "n_{ss}", "rpm0": "n_0", "u_min": "u_{min}", "u_width": "u_{w}"},
        "params": {
            "K": p(0.468, "rpm per % duty", "identified exp2b 2026-10-05"),
            "rpm0": p(13.2, "rpm", "identified exp2b 2026-10-05"),
            "u_min": p(15, "%", "identified exp2b 2026-10-05"),
            "u_width": p(1, "%", "assumed"),
            "tau": p(0.4, "s", "identified exp2b 2026-10-05"),
        },
        "health": {"friction": 1},
        "health_range": {"friction": [1, None]},
        "state": {"rpm": "0"},
        "equations": [
            eq("rpm_ss", "(K * motor_pwm + rpm0) * clip((motor_pwm - u_min) / u_width, 0, 1) / friction"),
            eq("rpm", "(rpm_ss - rpm) / tau", kind="rate"),
        ],
    },
    {
        "id": "spool",
        "title": "Spool",
        "inputs": ["rpm", "fiber_diameter"],
        "outputs": ["take_up_speed", "spool_radius"],
        "symbols": {"rpm": "n", "fiber_diameter": "d", "take_up_speed": "v_t", "spool_radius": "r_{out}", "belt_slip": "s_{belt}"},
        "params": {"r0": p(7.6, "mm", "firmware"), "N": p(1, "-", "assumed"), "w": p(40, "mm", "assumed")},
        "health": {"belt_slip": 0},
        "health_range": {"belt_slip": [0, 1]},
        "state": {"r": "r0"},
        "equations": [
            eq("take_up_speed", "2 * pi * r * rpm / (60 * N) * (1 - belt_slip)"),
            eq("r", "fiber_diameter**2 * take_up_speed / (8 * r * w)", kind="rate"),
            eq("spool_radius", "r"),
        ],
    },
    {
        "id": "fans",
        "title": "Fans",
        "inputs": ["fan_pwm"],
        "outputs": ["fan_level"],
        "symbols": {"fan_pwm": "u_{fan}", "fan_level": "u_a", "pwm_max": "u_{max}", "efficiency": "\\eta"},
        "params": {"pwm_max": p(100, "%", "firmware")},
        "health": {"efficiency": 1},
        "health_range": {"efficiency": [0, 1]},
        "state": {},
        "equations": [
            eq("fan_level", "clip(fan_pwm, 0, pwm_max) / pwm_max * efficiency"),
        ],
    },
    {
        "id": "filament",
        "title": "Filament temperature",
        "inputs": ["hot_end_temperature", "fan_level"],
        "outputs": ["filament_temperature"],
        "symbols": {"hot_end_temperature": "T", "fan_level": "u_a", "filament_temperature": "T_{f,out}"},
        "params": {"alpha_f": p(1, "1/s", "assumed"), "K_cf": p(2, "1/s", "assumed"), "T_amb": p(21.7, "degC", "measured 2026-10-05")},
        "health": {},
        "health_range": {},
        "state": {"T_f": "T_amb"},
        "equations": [
            eq("T_f", "alpha_f * (hot_end_temperature - T_f) - K_cf * fan_level * (T_f - T_amb)", kind="rate"),
            eq("filament_temperature", "T_f"),
        ],
    },
    {
        "id": "spinline",
        "title": "Spinline",
        "inputs": ["flow_rate", "take_up_speed", "hot_end_temperature", "fan_level", "filament_temperature"],
        "outputs": ["fiber_diameter"],
        "symbols": {"flow_rate": "Q", "take_up_speed": "v_t", "hot_end_temperature": "T", "fan_level": "u_a", "filament_temperature": "T_f",
                    "fiber_diameter": "d", "d_max": "d_{max}", "d_mass": "d_m", "d_target": "d^*", "c_T": "c_T", "c_fan": "c_{fan}",
                    "fan_ref": "u_{a,ref}", "tau_d": "\\tau_d", "drawing": "\\chi", "v_min": "v_{min}", "v_band": "v_{band}",
                    "tau_off": "\\tau_{off}"},
        # Level 1, identified on the IG-028 run of 2026-10-22 22:06: mass conservation times 1 + c_T (T - T_ref) + c_fan (u_a - u_ref),
        # with a first-order lag. The fan thins the fiber (-11.7 % from 0 to 100 %); the hot-end temperature barely matters.
        # drawing (0..1) says whether the spool is pulling a fiber: with no take-up nothing is drawn past the sensors (the
        # melt piles up at the nozzle, the IG reads empty), so the target is 0 instead of the d_max cap of mass conservation.
        # Not drawing, the diameter falls with tau_off instead of tau_d, so a new fiber does not start from a stale value.
        # k_sync is 1 in the model; twin/sync.py adapts it from the IG-028 to absorb the day-to-day level offset.
        "params": {"d_max": p(2, "mm", "assumed"), "c_T": p(0.0018, "1/degC", "identified"), "c_fan": p(-0.117, "-", "identified"),
                   "T_ref": p(97, "degC", "identified"), "fan_ref": p(0.3, "-", "identified"), "tau_d": p(25, "s", "identified"),
                   "v_min": p(2, "mm/s", "assumed"), "v_band": p(2, "mm/s", "assumed"), "tau_off": p(2, "s", "assumed"),
                   "k_sync": p(1, "-", "observer")},
        "health": {},
        "health_range": {},
        "state": {"d": 0},
        "equations": [
            eq("drawing", "clip((take_up_speed - v_min) / v_band, 0, 1)"),
            eq("d_mass", "min(sqrt(4 * flow_rate / (pi * max(take_up_speed, 1e-09))), d_max)"),
            eq("d_target", "k_sync * drawing * d_mass * clip(1 + c_T * (hot_end_temperature - T_ref) + c_fan * (fan_level - fan_ref), 0.5, 1.5)"),
            eq("d", "(d_target - d) / (tau_d * drawing + tau_off * (1 - drawing))", kind="rate"),
            eq("fiber_diameter", "d"),
        ],
    },
]
