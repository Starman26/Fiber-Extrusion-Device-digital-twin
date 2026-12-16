"""Model catalog: equations, signals and parameter provenance of every block, for documentation and the GUI."""
from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)
from twin.control.loops import SETPOINTS
from twin.control.mit_loops import SETPOINTS as SETPOINTS_MIT, TEMPERATURE_GAINS, MOTOR_GAINS, MOTOR_CALIBRATION
from twin.physics import fred_model


def term(sign, expr, name, source="internal"):
    return {"sign": sign, "expr": expr, "name": name, "source": source}


def equation(lhs, terms, level=0, active=True, note=""):
    return {"lhs": lhs, "terms": terms, "level": level, "active": active, "note": note}


def param(name, value, unit, source):
    return {"name": name, "value": value, "unit": unit, "source": source}


CONTROL = [
    {
        "id": "mit_temperature_loop", "group": "Control", "title": "Temperature PID (MIT GUI)",
        "summary": "controller.py on the Raspberry Pi: sets the heater duty (%) from the filtered temperature. Default profile of the twin.",
        "inputs": ["measured_temperature"], "outputs": ["heater_pwm"], "health": [],
        "params": [
            param("setpoint", SETPOINTS_MIT["temperature"], "degC", "user"),
            param("Kp", TEMPERATURE_GAINS["kp"], "%/degC", "firmware"), param("Ki", TEMPERATURE_GAINS["ki"], "%/(degC s)", "firmware"),
            param("Kd", TEMPERATURE_GAINS["kd"], "% s/degC", "firmware"), param("Ts", 0.1, "s", "firmware"),
            param("output range", "0 - 100", "% duty", "firmware"), param("first dt", "0 (bug: time since start)", "s", "firmware"),
        ],
        "equations": [
            equation("e", [term("+", "T_sp", "setpoint", "user"), term("-", "T_meas", "filtered temperature", "Thermistor")]),
            equation("u_h", [term("+", "Kp e", "proportional"), term("+", "Ki ∫e dt", "integral, no clamp"),
                             term("-", "Kd dT_meas/dt", "derivative on measurement")],
                     note="Output clamped to [0, 100] %. The GUI's first sample integrates e over the time since program start (windup); first_dt reproduces it."),
        ],
    },
    {
        "id": "mit_spooler_loop", "group": "Control", "title": "Spooler PID (MIT GUI)",
        "summary": "spooler.py: PID on rpm, output in rpm mapped to duty with the calibration line. No diameter loop in this GUI.",
        "inputs": ["target_rpm", "measured_rpm"], "outputs": ["motor_pwm"], "health": [],
        "params": [
            param("setpoint", SETPOINTS_MIT["rpm"], "rpm", "user"),
            param("Kp", MOTOR_GAINS["kp"], "-", "firmware"), param("Ki", MOTOR_GAINS["ki"], "1/s", "firmware"), param("Kd", MOTOR_GAINS["kd"], "s", "firmware"),
            param("Ts", 0.1, "s", "firmware"), param("integral limit", 100.0, "rpm s", "firmware"),
            param("calibration slope", round(MOTOR_CALIBRATION["slope"], 4), "%/rpm", "firmware"),
            param("calibration intercept", round(MOTOR_CALIBRATION["intercept"], 2), "%", "firmware"),
            param("output range", "0 - 100", "% duty", "firmware"),
        ],
        "equations": [
            equation("e", [term("+", "rpm_sp", "setpoint", "user"), term("-", "rpm_meas", "measured rpm", "Encoder")]),
            equation("n_out", [term("+", "Kp e", "proportional"), term("+", "Ki ∫e dt", "integral, clamped to ±100"),
                               term("+", "Kd de/dt", "derivative on error")]),
            equation("u_m", [term("+", "slope n_out + intercept", "calibration line (stale since the electronics change)")],
                     note="Clamped to [0, 100] %."),
        ],
    },
    {
        "id": "temperature_loop", "group": "Control", "title": "Temperature PID (V3.0)",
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
        "id": "diameter_loop", "group": "Control", "title": "Diameter PID (V3.0 outer loop)",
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
        "id": "motor_loop", "group": "Control", "title": "Motor PID (V3.0 inner loop)",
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
        "units": {"advance_per_rev": "mm/rev", "step_loss": "-", "surge": "-", "surge_low": "-", "surge_high": "-", "surge_period": "s"},
        "sources": {"advance_per_rev": "estimated", "surge_low": "assumed", "surge_high": "assumed", "surge_period": "assumed"},
        "equations": [
            equation("v_f", [term("+", "(n_s / 60) p (1 - step_loss) k_surge", "feed speed", "user setpoint 0.35 rpm")],
                     note="k_surge is 1 unless surge (health, F6) is on: then surge_low for the first third of every surge_period and surge_high for the rest."),
        ],
    },
    {
        "id": "heater", "cls": Heater, "group": "Physics", "title": "Heater (hot-end)",
        "summary": "Lumped thermal mass with delayed losses. Level 1, identified on the MIT FrED (exp1, 2026-10-05).",
        "units": {"K2": "degC/s per unit duty", "K_conv": "1/s", "K1": "1/(K^3 s)", "K_feed": "1/(s mm/s)", "tau": "s", "T_amb": "degC", "u_max": "%", "efficiency": "-", "stuck_on": "-"},
        "sources": {"K2": "identified", "K_conv": "identified", "K1": "identified", "K_feed": "assumed", "tau": "identified", "T_amb": "measured", "u_max": "firmware"},
        "equations": [
            equation("T_τ", [term("+", "T(t - τ)", "delayed hot-end temperature")]),
            equation("dT/dt", [term("+", "K₂ η (u_h (1 - s_on) + u_max s_on) / u_max", "heater input; s_on: driver stuck at full duty (health, F11)", "Temperature PID"),
                               term("-", "K_conv (T_τ - T_amb)", "convective loss"),
                               term("-", "K_feed v_f (T_τ - T_amb)", "feed cooling", "Feed stepper"),
                               term("-", "K₁ (T_τ⁴ - T_amb⁴)", "radiative loss, kelvin")],
                     level=1, note="Replay of exp1 with the recorded duty: RMSE 1.4 degC. K_conv and K₁ are not separable below 120 degC; only their sum at the operating point is reliable."),
            equation("τ dT/dt", [term("+", "K η u_h", "heater input"), term("-", "(T - T_amb)", "heat loss to ambient")],
                     level=0, active=False, note="Level 0, replaced."),
        ],
    },
    {
        "id": "nozzle", "cls": Nozzle, "group": "Physics", "title": "Nozzle",
        "summary": "Melts the rod and delivers the volumetric flow rate. k_flow 0.39 is a provisional factor identified on the Keyence IG-028 run of 2026-10-22 at one operating point (feed 0.2 rpm, spool 39 rpm, 97.8 degC): it absorbs the unmeasured stepper advance, spool radius/transmission or melt efficiency.",
        "units": {"rod_diameter": "mm", "T_melt": "degC", "T_ok": "degC", "k_flow": "-", "clog": "-", "preform_var": "-", "preform_period": "mm"},
        "sources": {"rod_diameter": "measured", "T_melt": "assumed", "T_ok": "identified 2026-10-22 22:06", "k_flow": "identified"},
        "equations": [
            equation("η_m", [term("+", "clip((T - T_melt)/(T_ok - T_melt), 0, 1)", "melt efficiency", "Heater")]),
            equation("x_f", [term("+", "∫ v_f dt", "rod length fed", "Feed stepper")]),
            equation("Q", [term("+", "(π/4) (D_r (1 + a_pre sin(2π x_f / λ_pre)))² v_f", "volume fed by the rod; a_pre, λ_pre: uneven preform (health, F6)", "Feed stepper"),
                           term("×", "η_m", "melt efficiency", "Heater"), term("×", "(1 - clog)", "clogging", "health"),
                           term("×", "k_flow", "flow factor, IG-028 run 2026-10-22", "identified")],
                     note="Measured 0.254 mm vs 0.403 mm predicted at feed 0.2 rpm / spool 39 rpm -> k = (0.254/0.403)^2 = 0.39 (IQR 0.32-0.45). Provisional until advance_per_rev is measured and the IG gain is calibrated near 0.25 mm."),
        ],
    },
    {
        "id": "motor", "cls": DCMotor, "group": "Actuators", "title": "DC motor",
        "summary": "Drives the take-up spool. Level 1: static duty-to-rpm line with dead zone and a first-order lag. Line K, n0 refit with fiber on the 2026-11-09 run; dead zone and lag from exp2b (2026-10-05, no fiber).",
        "units": {"K": "rpm per % duty", "rpm0": "rpm", "u_min": "%", "u_width": "%", "tau": "s", "friction": "-", "drive_gain": "-"},
        "sources": {"K": "identified", "rpm0": "identified", "u_min": "identified", "u_width": "assumed", "tau": "identified"},
        "equations": [
            equation("n_ss", [term("+", "(K g_d u_m + n₀)", "static line, 20-80 % duty; g_d drive gain (health)", "Spooler PID"),
                              term("×", "clip((g_d u_m - u_min)/u_w, 0, 1)", "dead zone below u_min"), term("÷", "friction", "health")], level=1),
            equation("τ dn/dt", [term("+", "n_ss", "steady speed"), term("-", "n", "speed")], level=1,
                     note="τ 0.3-0.5 s from the free deceleration 80 -> 0 %; sampling 0.2 s on the device. Loaded (fiber) the same rpm needs the same duty within 1 rpm."),
            equation("L di/dt", [term("+", "u_m", "applied voltage"), term("-", "R i", "resistive drop"),
                                 term("-", "K_e ω", "back-EMF")], level=2, active=False, note="Needs a current sensor (not installed)."),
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
        "summary": "Draw zone where the fiber diameter is set. Level 1 identified on the IG-028 run of 2026-10-22 22:06 (9 plateaus, 39 rpm, feed 0.2, hot-end 78-107 degC, fan 0-90 %): the fan thins the fiber, the hot-end temperature barely matters.",
        "units": {"d_max": "mm", "c_T": "1/degC", "c_fan": "-", "T_ref": "degC", "fan_ref": "-", "tau_d": "s",
                  "v_min": "mm/s", "v_band": "mm/s", "tau_off": "s", "k_sync": "-", "T_break": "degC", "can_break": "-"},
        "sources": {"T_break": "assumed", "d_max": "assumed", "c_T": "identified", "c_fan": "identified", "T_ref": "identified", "fan_ref": "identified", "tau_d": "identified",
                    "v_min": "assumed", "v_band": "assumed", "tau_off": "assumed", "k_sync": "observer"},
        "equations": [
            equation("d_m", [term("+", "√(4 Q / (π v_t))", "mass conservation", "Nozzle, Spool")],
                     note="Capped at the nozzle diameter d_max. Level 0 output."),
            equation("d*", [term("+", "d_m", "mass conservation"), term("×", "1 + c_T (T - T_ref) + c_fan (u_a - u_ref)", "draw factor", "Heater, Fans")],
                     level=1, note="Clipped to [0.5, 1.5]. c_fan = -0.117: -11.7 % from fan 0 to 100 % (leave-one-plateau-out -5..-13 %). c_T = +0.0018 1/degC: +1.8 % per 10 degC, not significant (0.6..5.8 % per 10 degC), so the heater does not move the mean diameter between 78 and 107 degC. That run was ~15 % thicker than the 00:23 run at the same inputs (fan 30 %): day-to-day offset not yet explained."),
            equation("β", [term("+", "b max(β, [T > T_break])", "fiber break, latched; b = can_break (health, F11)", "Heater")], level=1,
                     note="Fault model only: b = 0 in the nominal twin. T_break 127 degC assumed (never induced on the machine). A broken fiber stops the drawing gate χ."),
            equation("dd/dt", [term("+", "(d* - d) / τ_d", "first-order draw dynamics")], level=1,
                     note="τ_d 25 s identified: the IG diameter reached 63 % of a fan step after 23, 27 and 33 s (one step in 3 s). Includes the filament's thermal lag."),
            equation("dd/dt", [term("+", "(d_n - d) / τ_d", "nozzle relaxation"),
                               term("-", "K_p K_v ω / μ(T_f)", "draw-down stretching", "Spool, Filament temperature"),
                               term("-", "ρ (π/4) d² g L_f / μ(T_f)", "gravitational sag", "Filament temperature")],
                     level=2, active=False, note="Reference model eq. 68 (FrED_modeling.pdf): does not conserve mass nor depend on the feed; kept for comparison."),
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
        "units": {"counts_per_rev": "counts/rev", "Ts": "s", "missed_counts": "-", "glitch_rate": "-", "rpm_discard": "rpm",
                  "glitch_gain_min": "-", "glitch_gain_max": "-"},
        "sources": {"counts_per_rev": "firmware", "Ts": "firmware", "rpm_discard": "MIT GUI spooler.py", "glitch_gain_min": "assumed",
                    "glitch_gain_max": "assumed"},
        "equations": [
            equation("rpm_meas", [term("+", "|Δcounts| / 4704 / Ts × 60", "count difference", "DC motor"),
                                  term("×", "k_g with probability glitch_rate", "SPI read error, k_g in [1.5, 4] (health, F2)")],
                     note="Resolution 1.28 rpm per count. Readings above rpm_discard become 0: 65 rpm in the MIT GUI (spooler.py), none in the EduFrED V3.0 ESP32 firmware."),
        ],
    },
    {
        "id": "camera", "cls": Camera, "group": "Sensors", "title": "Camera",
        "summary": "Vision pipeline on the Raspberry Pi.",
        "units": {"mm_per_px": "mm/px", "fps": "1/s", "sigma_px": "px", "median_window": "samples", "alpha": "-",
                  "bias": "mm", "noise_mult": "-", "dropout": "-", "min_speed": "mm/s", "wobble": "mm", "wobble_period": "s"},
        "sources": {"mm_per_px": "firmware", "fps": "assumed", "sigma_px": "assumed", "median_window": "firmware", "alpha": "firmware",
                    "wobble_period": "assumed"},
        "equations": [
            equation("px", [term("+", "round((d + bias) / 0.0174 + noise)", "pixel width", "Spinline")],
                     note="No new sample when a frame is dropped or the take-up speed is below min_speed (health, F9); the last reading is held."),
            equation("d_meas", [term("+", "0.0174 × EMA(median₇(px))", "median and EMA filters")]),
        ],
    },
]

REFERENCE = [
    {
        "id": "reference_model", "group": "Reference", "title": "FrED nonlinear model (MATLAB port)",
        "summary": "Five coupled ODEs of FrED_modeling.pdf (eqs. 68-72) in SI units, as in modelo_FrED.m. Hot-end losses use T(t - τ).",
        "inputs": list(fred_model.INPUTS), "outputs": list(fred_model.STATES), "health": [],
        "params": [param(k, v, fred_model.UNITS[k], "matlab") for k, v in fred_model.PARAMS.items()],
        "equations": [
            equation("dd/dt", [term("+", "(d_n - d)/τ_d", "nozzle relaxation"),
                               term("-", "[K_p K_v ω + ρ (π/4) d² g L_f] / μ(T_f)", "draw-down and gravitational sag")]),
            equation("dT_f/dt", [term("+", "α_f (T - T_f)", "hot-end heating"), term("-", "K_cf u_a (T_f - T_amb)", "fan cooling")]),
            equation("dT/dt", [term("-", "(hA + c_f K_m u_f)/C_th (T(t-τ) - T_amb)", "convection and feed"),
                               term("-", "K_1 (T⁴(t-τ) - T_amb⁴)", "radiation"), term("+", "K_2 u_h", "heater")]),
            equation("di/dt", [term("-", "(R/L) i", "resistive drop"), term("-", "(K_e/L) ω", "back-EMF"), term("+", "u_m/L", "voltage")]),
            equation("dω/dt", [term("+", "(K_t/J) i", "electromagnetic torque"), term("-", "(b/J) ω", "viscous friction")]),
            equation("μ(T_f)", [term("+", "K_μ exp(E_a/(R_g T_f))", "Arrhenius viscosity")]),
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


LATEX = {
    "mit_temperature_loop": [
        r"e = T_{sp} - T_{meas}",
        r"u_h = \operatorname{clip}\left(K_p\, e + K_i \int e\, dt - K_d \frac{dT_{meas}}{dt},\; 0,\; 100\right)",
    ],
    "mit_spooler_loop": [
        r"e = n_{sp} - n_{meas}",
        r"n_{out} = K_p\, e + K_i\, \operatorname{clip}\left(\int e\, dt,\; -100,\; 100\right) + K_d \frac{de}{dt}",
        r"u_m = \operatorname{clip}\left(2.538\, n_{out} - 51.30,\; 0,\; 100\right)",
    ],
    "temperature_loop": [
        r"e = T_{sp} - T_{meas}",
        r"u_h = \operatorname{clip}\left(K_p\, e + K_i \int e\, dt - K_d \frac{dT_{meas}}{dt},\; 2,\; 15\right)",
    ],
    "diameter_loop": [
        r"e = s\,(d_{sp} - d_{meas})",
        r"\mathrm{rpm}_{sp} = \operatorname{clip}\left(30 + K_p\, e - K_d\, s\, \frac{d\, d_{meas}}{dt},\; 1,\; 60\right)",
    ],
    "motor_loop": [
        r"e = \mathrm{rpm}_{sp} - \mathrm{rpm}_{meas}",
        r"u_m = \operatorname{clip}\left(K_p\, e + K_i \int e\, dt,\; 0,\; 255\right)",
    ],
    "thermistor": [
        r"R_{ntc} = R_0 \exp\left(B\left(\frac{1}{T} - \frac{1}{T_0}\right)\right)",
        r"T_{meas}[k] = T_{meas}[k-1] + \alpha\left(T_{adc} - T_{meas}[k-1]\right)",
    ],
    "encoder": [
        r"\mathrm{rpm}_{meas} = \frac{|\Delta \mathrm{counts}|}{4704\, T_s} \cdot 60",
    ],
    "camera": [
        r"px = \operatorname{round}\left(\frac{d + \mathrm{bias}}{0.0174} + \mathrm{noise}\right)",
        r"d_{meas} = 0.0174 \cdot \operatorname{EMA}\left(\operatorname{median}_7(px)\right)",
    ],
    "quality": [
        r"C_{pk} = \frac{\min(USL - \mu_d,\; \mu_d - LSL)}{3\sigma_d}",
        r"Y = \frac{100}{N} \sum_{k=1}^{N} \mathbb{1}\left(|d[k] - d_{sp}| \le \delta\right)",
        r"e_d = \mu_d - d_{sp}",
    ],
    "reference_model": [
        r"\frac{d\,d}{dt} = \frac{d_n - d}{\tau_d} - \frac{1}{\mu(T_f)}\left[K_p K_v\, \omega + \rho\,\frac{\pi}{4}\, d^{2} g L_f\right]",
        r"\frac{d\,T_f}{dt} = \alpha_f\left(T - T_f\right) - K_{cf}\, u_a \left(T_f - T_{amb}\right)",
        r"\frac{d\,T}{dt} = -\frac{hA + c_f K_m u_f}{C_{th}}\left(T(t-\tau) - T_{amb}\right) - K_1\left(T^{4}(t-\tau) - T_{amb}^{4}\right) + K_2\, u_h",
        r"\frac{d\,i}{dt} = -\frac{R}{L}\, i - \frac{K_e}{L}\, \omega + \frac{1}{L}\, u_m",
        r"\frac{d\,\omega}{dt} = \frac{K_t}{J}\, i - \frac{b}{J}\, \omega",
        r"\mu(T_f) = K_{\mu}\, e^{E_a / (R_g T_f)}",
    ],
    "health_index": [
        r"m_{diameter} = 1 - \frac{|d - d_{sp}|}{tol_d}",
        r"m_{temperature} = \frac{T_{max} - T}{T_{max} - T_{sp}}",
        r"m_{heater} = \frac{15 - u_h}{15 - u_{h,nom}}",
        r"m_{motor} = \frac{255 - u_m}{255 - u_{m,nom}}",
        r"HI = \min\left(m_{diameter},\; m_{temperature},\; m_{heater},\; m_{motor}\right)",
    ],
}

ORIGIN = {"Control": "Defined by the device software (MIT GUI or V3.0 firmware)", "Sensors": "Defined by the FrED V3.0 firmware",
          "Metrics": "Defined by the digital twin", "Actuators": "", "Physics": "",
          "Reference": "Port of modelo_FrED.m (Ángeles & Ponce) in twin/physics/fred_model.py"}


def build_catalog():
    components = CONTROL + [describe_block(b) for b in BLOCKS] + REFERENCE + METRICS
    for c in components:
        c["origin"] = ORIGIN[c["group"]]
        for eq, latex in zip(c["equations"], LATEX.get(c["id"], [])):
            eq["latex"] = latex
    return {"setpoints": SETPOINTS, "components": components}
