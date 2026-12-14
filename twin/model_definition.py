"""Editable physics of the FrED digital twin (source of truth).

Equations are Python expressions over block symbols. rate: target += expr * dt. delay: expr from `delay` s ago.
symbols maps Python names to LaTeX.

Heater and DC motor: level 1, Work Station 8 MIT FrED (2026-10-05, validation/data/exp1_thermal_fit.json,
exp2b_motor_fit.json). Spinline: level 1, IG-028 run 2026-10-22. Rest: level 0.
Sources: "identified <exp>", "firmware", "measured" (by hand), "estimated" (from firmware constants), "assumed".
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
        "symbols": {"feed_rpm": "n_s", "feed_speed": "v_f", "step_loss": "s_{loss}", "surge": "s_{surge}", "t_surge": "t_s",
                    "surge_low": "k_{low}", "surge_high": "k_{high}", "surge_period": "T_s", "starved": "\\sigma"},
        # surge (fault F6, feed surging: voids or intermittent feeding): while 1 the feed is surge_low for the first third
        # of every surge_period and surge_high for the rest, so the mean feed stays near nominal
        "params": {"p": p(30.9, "mm/rev", "estimated"), "surge_low": p(0.2, "-", "assumed"), "surge_high": p(1.4, "-", "assumed"),
                   "surge_period": p(60, "s", "assumed")},
        "health": {"step_loss": 0, "surge": 0},
        "health_range": {"step_loss": [0, 1], "surge": [0, 1]},
        "state": {"t_surge": 0},
        "equations": [
            eq("t_surge", "surge", kind="rate"),
            eq("starved", "clip((sin(2 * pi * t_surge / surge_period + pi / 6) - 0.5) * 1000, 0, 1)"),
            eq("feed_speed", "feed_rpm / 60 * p * (1 - step_loss) * (1 + surge * (starved * (surge_low - 1) + (1 - starved) * (surge_high - 1)))"),
        ],
    },
    {
        "id": "nozzle",
        "title": "Nozzle",
        "inputs": ["feed_speed", "hot_end_temperature"],
        "outputs": ["flow_rate", "melt_efficiency"],
        "symbols": {"feed_speed": "v_f", "hot_end_temperature": "T", "flow_rate": "Q", "melt_efficiency": "\\eta_m", "clog": "c",
                    "x_fed": "x_f", "preform_var": "a_{pre}", "preform_period": "\\lambda_{pre}"},
        "params": {"D_r": p(7, "mm", "firmware"), "T_melt": p(60, "degC", "assumed"), "T_ok": p(74, "degC", "identified 2026-10-22 22:06"),
                   "k_Q": p(0.39, "-", "identified")},
        # preform_var / preform_period: fault F6 (prepared preform), relative diameter amplitude and period along the rod
        "health": {"clog": 0, "preform_var": 0, "preform_period": 5},
        "health_range": {"clog": [0, 1], "preform_var": [0, 0.5], "preform_period": [0.1, None]},
        "state": {"x_fed": 0},
        "equations": [
            eq("x_fed", "feed_speed", kind="rate"),
            eq("melt_efficiency", "clip((hot_end_temperature - T_melt) / (T_ok - T_melt), 0, 1)"),
            # k_Q: provisional, one operating point (IG-028 run 2026-10-22)
            eq("flow_rate", "pi / 4 * (D_r * (1 + preform_var * sin(2 * pi * x_fed / preform_period)))**2 * feed_speed * melt_efficiency * (1 - clog) * k_Q"),
        ],
    },
    {
        "id": "heater",
        "title": "Heater (hot-end)",
        "inputs": ["heater_pwm", "feed_speed"],
        "outputs": ["hot_end_temperature"],
        "symbols": {"heater_pwm": "u_h", "feed_speed": "v_f", "hot_end_temperature": "T_{out}", "efficiency": "\\eta",
                    "stuck_on": "s_{on}", "T_tau": "T_{\\tau}", "K2": "K_2", "K1": "K_1", "K_conv": "K_{conv}", "K_feed": "K_{feed}", "u_max": "u_{max}"},
        "params": {
            "K2": p(0.92, "degC/s per unit duty", "identified exp1 2026-10-05"),
            "K_conv": p(0.00093, "1/s", "identified exp1 2026-10-05"),
            "K1": p(3.72e-12, "1/(K^3 s)", "identified exp1 2026-10-05"),
            "K_feed": p(0, "1/(s mm/s)", "assumed"),
            "tau": p(20, "s", "identified exp1 2026-10-05"),
            "T_amb": p(21.7, "degC", "measured 2026-10-05"),
            "u_max": p(100, "%", "firmware"),
        },
        # stuck_on: fault F11, the heater driver stays at full duty whatever the PID asks
        "health": {"efficiency": 1, "stuck_on": 0},
        "health_range": {"efficiency": [0, 1], "stuck_on": [0, 1]},
        "state": {"T": "T_amb", "T_tau": "T_amb"},
        "equations": [
            eq("T_tau", "T", kind="delay", delay="tau"),
            eq("T", "K2 * efficiency * (heater_pwm * (1 - stuck_on) + u_max * stuck_on) / u_max - K_conv * (T_tau - T_amb) - K_feed * feed_speed * (T_tau - T_amb) - K1 * ((T_tau + 273.15)**4 - (T_amb + 273.15)**4)", kind="rate"),
            eq("hot_end_temperature", "T"),
        ],
    },
    {
        "id": "motor",
        "title": "DC motor",
        "inputs": ["motor_pwm"],
        "outputs": ["rpm"],
        "symbols": {"motor_pwm": "u_m", "rpm": "n", "friction": "f", "drive_gain": "g_d", "rpm_ss": "n_{ss}", "rpm0": "n_0", "u_min": "u_{min}", "u_width": "u_{w}"},
        "params": {
            "K": p(0.410, "rpm per % duty", "identified with fiber, run 2026-11-09 (exp2b was 0.468)"),
            "rpm0": p(18.9, "rpm", "identified with fiber, run 2026-11-09 (exp2b was 13.2)"),
            "u_min": p(15, "%", "identified exp2b 2026-10-05"),
            "u_width": p(1, "%", "assumed"),
            "tau": p(0.4, "s", "identified exp2b 2026-10-05"),
        },
        "health": {"friction": 1, "drive_gain": 1},
        "health_range": {"friction": [1, None], "drive_gain": [0, 1]},
        "state": {"rpm": "0"},
        "equations": [
            eq("rpm_ss", "(K * drive_gain * motor_pwm + rpm0) * clip((drive_gain * motor_pwm - u_min) / u_width, 0, 1) / friction"),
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
                    "tau_off": "\\tau_{off}", "can_break": "b", "T_break": "T_{break}", "broken": "\\beta"},
        # Level 1, IG-028 run 2026-10-22 22:06: mass conservation times the draw factor, first-order lag.
        # drawing (0..1) gates the target on take-up; not drawing, d decays with tau_off.
        # k_sync: level correction adapted by twin/sync.py.
        "params": {"d_max": p(2, "mm", "assumed"), "c_T": p(0.0018, "1/degC", "identified"), "c_fan": p(-0.117, "-", "identified"),
                   "T_ref": p(97, "degC", "identified"), "fan_ref": p(0.3, "-", "identified"), "tau_d": p(25, "s", "identified"),
                   "v_min": p(2, "mm/s", "assumed"), "v_band": p(2, "mm/s", "assumed"), "tau_off": p(2, "s", "assumed"),
                   "k_sync": p(1, "-", "observer"), "T_break": p(127, "degC", "assumed")},
        # can_break: fault F11. 1: above T_break the fiber breaks (broken latches) and the spinline stops drawing; back
        # to 0 the fiber is threaded again. 0 (nominal): no break model, so validated runs are unchanged.
        "health": {"can_break": 0},
        "health_range": {"can_break": [0, 1]},
        "state": {"d": 0, "broken": 0},
        "equations": [
            eq("broken", "can_break * max(broken, clip((hot_end_temperature - T_break) * 10, 0, 1))"),
            eq("drawing", "clip((take_up_speed - v_min) / v_band, 0, 1) * (1 - broken)"),
            eq("d_mass", "min(sqrt(4 * flow_rate / (pi * max(take_up_speed, 1e-09))), d_max)"),
            eq("d_target", "k_sync * drawing * d_mass * clip(1 + c_T * (hot_end_temperature - T_ref) + c_fan * (fan_level - fan_ref), 0.5, 1.5)"),
            eq("d", "(d_target - d) / (tau_d * drawing + tau_off * (1 - drawing))", kind="rate"),
            eq("fiber_diameter", "d"),
        ],
    },
]
