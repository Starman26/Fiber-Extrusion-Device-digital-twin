"""Model catalog: equations, signals and parameter provenance of every block, for documentation and the GUI."""
from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)
from twin.control.loops import SETPOINTS


def term(sign, expr, name, source="internal"):
    return {"sign": sign, "expr": expr, "name": name, "source": source}


def equation(lhs, terms, level=0, active=True, note=""):
    return {"lhs": lhs, "terms": terms, "level": level, "active": active, "note": note}


def param(name, value, unit, source):
    return {"name": name, "value": value, "unit": unit, "source": source}


CONTROL = [
    {
        "id": "temperature_loop", "group": "Control", "title": "Temperature PID",
        "summary": "Sets the heater PWM from the measured hot-end temperature.",
        "inputs": ["measured_temperature"], "outputs": ["heater_pwm"], "health": [],
        "params": [
            param("setpoint", SETPOINTS["temperature"], "degC", "firmware"),
            param("Kp", 1.0, "PWM/degC", "firmware"), param("Ki", 0.05, "PWM/(degC s)", "firmware"),
            param("Kd", 0.3, "PWM s/degC", "firmware"), param("Ts", 0.2, "s", "firmware"),
            param("output range", "2 - 15", "PWM of 255", "firmware"), param("integral limit", 50.0, "degC s", "firmware"),
        ],
        "equations": [
            equation("e", [term("+", "T_sp", "setpoint", "user"), term("-", "T_meas", "measured temperature", "Thermistor")]),
            equation("u_h", [term("+", "Kp e", "proportional"), term("+", "Ki ∫e dt", "integral, clamped to ±50"),
                             term("-", "Kd dT_meas/dt", "derivative on measurement")],
                     note="Output clamped to [2, 15] and truncated to integer. If T_meas ≥ T_sp + 10, u_h = 2."),
        ],
    },
    {
        "id": "diameter_loop", "group": "Control", "title": "Diameter PID (outer loop)",
        "summary": "Cascade: sets the target rpm of the motor loop from the measured diameter.",
        "inputs": ["measured_diameter"], "outputs": ["target_rpm"], "health": [],
        "params": [
            param("setpoint", SETPOINTS["diameter"], "mm", "user"),
            param("Kp", 30.0, "rpm/mm", "firmware"), param("Ki", 0.0, "rpm/(mm s)", "firmware"),
            param("Kd", 10.0, "rpm s/mm", "firmware"), param("Ts", 2.0, "s", "firmware"),
            param("base rpm", 30.0, "rpm", "firmware"), param("output range", "1 - 60", "rpm", "firmware"),
            param("sign", -1.0, "-", "assumed"),
        ],
        "equations": [
            equation("e", [term("+", "s (d_sp", "setpoint", "user"), term("-", "d_meas)", "measured diameter", "Camera")],
                     note="s = -1 in the twin (thicker fiber speeds up the spool). The firmware uses s = +1, which is unstable in the model."),
            equation("rpm_sp", [term("+", "30", "base rpm"), term("+", "Kp e", "proportional"),
                                term("-", "Kd s d(d_meas)/dt", "derivative on measurement")],
                     note="Ki = 0: PD control, steady-state error is expected. Output clamped to [1, 60] rpm."),
        ],
    },
    {
        "id": "motor_loop", "group": "Control", "title": "Motor PID (inner loop)",
        "summary": "Tracks the target rpm by setting the motor PWM.",
        "inputs": ["target_rpm", "measured_rpm"], "outputs": ["motor_pwm"], "health": [],
        "params": [
            param("Kp", 1.5, "PWM/rpm", "firmware"), param("Ki", 0.8, "PWM/(rpm s)", "firmware"),
            param("Kd", 0.0, "-", "firmware"), param("Ts", 0.01, "s", "firmware"),
            param("output range", "0 - 255", "PWM", "firmware"),
        ],
        "equations": [
            equation("e", [term("+", "rpm_sp", "target rpm", "Diameter PID"), term("-", "rpm_meas", "measured rpm", "Encoder")]),
            equation("u_m", [term("+", "Kp e", "proportional"), term("+", "Ki ∫e dt", "integral, no anti-windup")],
                     note="Output clamped to [0, 255]."),
        ],
    },
]

BLOCKS = [
    {
        "id": "stepper", "cls": FeedStepper, "group": "Actuators", "title": "Feed stepper",
        "summary": "Pushes the rod into the nozzle at constant speed, open loop.",
        "units": {"advance_per_rev": "mm/rev", "step_loss": "-"}, "sources": {"advance_per_rev": "estimated"},
        "equations": [
            equation("v_f", [term("+", "(n_s / 60) p (1 - step_loss)", "feed speed", "user setpoint 0.35 rpm")]),
        ],
    },
    {
        "id": "heater", "cls": Heater, "group": "Physics", "title": "Heater (hot-end)",
        "summary": "Lumped thermal mass: cartridge, block and nozzle.",
        "units": {"K": "degC/PWM", "tau": "s", "T_amb": "degC", "efficiency": "-"},
        "sources": {"K": "assumed", "tau": "assumed", "T_amb": "assumed"},
        "equations": [
            equation("τ dT/dt", [term("+", "K η u_h", "heater input", "Temperature PID"),
                                 term("-", "(T - T_amb)", "heat loss to ambient")]),
            equation("dT/dt", [term("+", "K₂ u_h", "heater input", "Temperature PID"),
                               term("-", "(hA/C_th)(T - T_amb)", "convective loss"),
                               term("-", "(c_f K_m u_f/C_th)(T - T_amb)", "feed cooling", "Feed stepper"),
                               term("-", "K₁(T⁴ - T_amb⁴)", "radiative loss")],
                     level=1, active=False, note="Requires identification of K₂, hA/C_th, K₁ and the feed cooling gain."),
        ],
    },
    {
        "id": "nozzle", "cls": Nozzle, "group": "Physics", "title": "Nozzle",
        "summary": "Melts the rod and delivers the volumetric flow rate.",
        "units": {"rod_diameter": "mm", "T_melt": "degC", "T_ok": "degC", "clog": "-"},
        "sources": {"rod_diameter": "measured", "T_melt": "assumed", "T_ok": "assumed"},
        "equations": [
            equation("η_m", [term("+", "clip((T - T_melt)/(T_ok - T_melt), 0, 1)", "melt efficiency", "Heater")]),
            equation("Q", [term("+", "(π/4) D_r² v_f", "volume fed by the rod", "Feed stepper"),
                           term("×", "η_m", "melt efficiency", "Heater"), term("×", "(1 - clog)", "clogging", "health")]),
        ],
    },
    {
        "id": "motor", "cls": DCMotor, "group": "Actuators", "title": "DC motor",
        "summary": "Drives the take-up spool.",
        "units": {"K": "rpm/PWM", "tau": "s", "friction": "-"}, "sources": {"K": "assumed", "tau": "assumed"},
        "equations": [
            equation("τ d(rpm)/dt", [term("+", "(K / friction) u_m", "motor drive", "Motor PID"), term("-", "rpm", "speed decay")]),
            equation("L di/dt", [term("+", "u_m", "applied voltage", "Motor PID"), term("-", "R i", "resistive drop"),
                                 term("-", "K_e ω", "back-EMF")], level=1, active=False),
            equation("J dω/dt", [term("+", "K_t i", "electromagnetic torque"), term("-", "b ω", "viscous friction")],
                     level=1, active=False, note="Requires a current sensor to identify R, L, K_e, K_t, J and b."),
        ],
    },
    {
        "id": "spool", "cls": Spool, "group": "Physics", "title": "Spool",
        "summary": "Converts motor speed into take-up speed; its radius grows as fiber is wound.",
        "units": {"r0": "mm", "transmission_ratio": "-", "width": "mm", "belt_slip": "-"},
        "sources": {"r0": "measured", "transmission_ratio": "assumed", "width": "assumed"},
        "equations": [
            equation("v_t", [term("+", "2π r rpm / (60 N)", "spool surface speed", "DC motor"),
                             term("×", "(1 - belt_slip)", "belt slip", "health")]),
            equation("dr/dt", [term("+", "d² v_t / (8 r w)", "wound fiber volume", "Spinline")]),
        ],
    },
    {
        "id": "fans", "cls": Fans, "group": "Actuators", "title": "Fans",
        "summary": "Cool the filament, open loop.",
        "units": {"pwm_max": "PWM", "efficiency": "-"}, "sources": {"pwm_max": "firmware"},
        "equations": [
            equation("u_a", [term("+", "(fan_pwm / 255) efficiency", "normalized fan level", "user setpoint 10/255")]),
        ],
    },
    {
        "id": "filament", "cls": FilamentTemperature, "group": "Physics", "title": "Filament temperature",
        "summary": "Thermal state of the filament between nozzle and spool.",
        "units": {"alpha_f": "1/s", "K_cf": "1/s", "T_amb": "degC"},
        "sources": {"alpha_f": "assumed", "K_cf": "assumed", "T_amb": "assumed"},
        "equations": [
            equation("dT_f/dt", [term("+", "α_f (T - T_f)", "hot-end heating", "Heater"),
                                 term("-", "K_cf u_a (T_f - T_amb)", "fan cooling", "Fans")]),
        ],
    },
    {
        "id": "spinline", "cls": Spinline, "group": "Physics", "title": "Spinline",
        "summary": "Draw zone where the fiber diameter is set.",
        "units": {}, "sources": {},
        "equations": [
            equation("d", [term("+", "√(4 Q / (π v_t))", "mass conservation", "Nozzle, Spool")],
                     note="Quasi-static. Filament temperature is received but not used at level 0."),
            equation("dd/dt", [term("+", "(d_n - d) / τ_d", "nozzle relaxation"),
                               term("-", "K_p K_v ω / μ(T_f)", "draw-down stretching", "Spool, Filament temperature"),
                               term("-", "ρ (π/4) d² g L_f / μ(T_f)", "gravitational sag", "Filament temperature")],
                     level=1, active=False, note="Does not depend on the feed; pending agreement with the lab."),
            equation("μ(T_f)", [term("+", "K_μ exp(E_a / (R_g T_f))", "Arrhenius viscosity", "Filament temperature")],
                     level=1, active=False),
        ],
    },
    {
        "id": "thermistor", "cls": Thermistor, "group": "Sensors", "title": "Thermistor",
        "summary": "NTC read through the ADC and filtered by the firmware.",
        "units": {"Ts": "s", "alpha": "-", "gain": "-", "offset": "degC", "open_circuit": "-"},
        "sources": {"Ts": "firmware", "alpha": "firmware"},
        "equations": [
            equation("R_ntc", [term("+", "R₀ exp(B (1/T - 1/T₀))", "Beta equation", "Heater")],
                     note="R₀ = 100 kΩ, B = 3950, T₀ = 298.15 K, 12-bit ADC, divider 100 kΩ."),
            equation("T_meas[k]", [term("+", "T_meas[k-1]", "previous value"),
                                   term("+", "α (T_adc - T_meas[k-1])", "EMA filter, α = 0.3")]),
        ],
    },
    {
        "id": "encoder", "cls": Encoder, "group": "Sensors", "title": "Encoder",
        "summary": "Quadrature counter sampled every 10 ms.",
        "units": {"counts_per_rev": "counts/rev", "Ts": "s", "missed_counts": "-"},
        "sources": {"counts_per_rev": "firmware", "Ts": "firmware"},
        "equations": [
            equation("rpm_meas", [term("+", "|Δcounts| / 4704 / Ts × 60", "count difference", "DC motor")],
                     note="Resolution 1.28 rpm per count."),
        ],
    },
    {
        "id": "camera", "cls": Camera, "group": "Sensors", "title": "Camera",
        "summary": "Vision pipeline on the Raspberry Pi.",
        "units": {"mm_per_px": "mm/px", "fps": "1/s", "sigma_px": "px", "median_window": "samples", "alpha": "-",
                  "bias": "mm", "noise_mult": "-", "dropout": "-"},
        "sources": {"mm_per_px": "firmware", "fps": "assumed", "sigma_px": "assumed", "median_window": "firmware", "alpha": "firmware"},
        "equations": [
            equation("px", [term("+", "round((d + bias) / 0.0174 + noise)", "pixel width", "Spinline")]),
            equation("d_meas", [term("+", "0.0174 × EMA(median₇(px))", "median and EMA filters")]),
        ],
    },
]

METRICS = [
    {
        "id": "quality", "group": "Metrics", "title": "Quality X",
        "summary": "Computed from the true fiber diameter after warm-up.",
        "inputs": ["fiber_diameter"], "outputs": ["cpk", "yield_pct", "mean_error_mm", "std_mm"], "health": [],
        "params": [param("d_sp", SETPOINTS["diameter"], "mm", "user"), param("delta", 0.05, "mm", "assumed")],
        "equations": [
            equation("C_pk", [term("+", "min(USL - μ_d, μ_d - LSL) / (3 σ_d)", "process capability", "Spinline")]),
            equation("Y", [term("+", "% of samples with |d - d_sp| ≤ δ", "yield", "Spinline")]),
            equation("e_d", [term("+", "μ_d", "mean diameter", "Spinline"), term("-", "d_sp", "setpoint", "user")]),
        ],
    },
    {
        "id": "health_index", "group": "Metrics", "title": "Health index",
        "summary": "Minimum of the normalized margins. Failure when HI ≤ 0 for 10 s.",
        "inputs": ["fiber_diameter", "hot_end_temperature", "heater_pwm", "motor_pwm"], "outputs": ["HI"], "health": [],
        "params": [param("tol_d", 0.10, "mm", "assumed"), param("T_max", SETPOINTS["temperature"] + 10.0, "degC", "firmware"),
                   param("heater_pwm_nom", 8.0, "PWM", "assumed"), param("motor_pwm_nom", 120.0, "PWM", "assumed")],
        "equations": [
            equation("m_diameter", [term("+", "1 - |d - d_sp| / tol_d", "diameter margin", "Spinline")]),
            equation("m_temperature", [term("+", "(T_max - T) / (T_max - T_sp)", "overtemperature margin", "Heater")]),
            equation("m_heater", [term("+", "(15 - u_h) / (15 - u_h,nom)", "heater saturation margin", "Temperature PID")]),
            equation("m_motor", [term("+", "(255 - u_m) / (255 - u_m,nom)", "motor saturation margin", "Motor PID")]),
            equation("HI", [term("+", "min(m_diameter, m_temperature, m_heater, m_motor)", "health index")]),
        ],
    },
]


def describe_block(entry):
    block = entry["cls"]()
    params = [param(k, v, entry["units"].get(k, "-"), entry["sources"].get(k, "assumed")) for k, v in block.params.items()]
    health = [{"name": k, "nominal": v, "unit": entry["units"].get(k, "-"),
               "range": list(type(block).HEALTH_RANGE[k])} for k, v in block.health.items()]
    return {"id": entry["id"], "group": entry["group"], "title": entry["title"], "summary": entry["summary"],
            "inputs": list(type(block).INPUTS), "outputs": list(type(block).OUTPUTS),
            "params": params, "health": health, "equations": entry["equations"]}


def build_catalog():
    return {"setpoints": SETPOINTS, "components": CONTROL + [describe_block(b) for b in BLOCKS] + METRICS}
