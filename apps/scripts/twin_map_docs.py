"""Component sheets of the variable map: what each part of the twin means, its equations (MathML) and its symbols.

Block equations are read from twin/model_definition.py; parameter values come from the map nodes (a FrEDTwin instance).
The meanings, and the equations of the control loops, sensors, observer and health index (Python code, not data),
are written here: update them when that code changes.
"""
import ast
import inspect
from html import escape

try:
    from twin import model_definition
    from twin.physics import sensors
except ImportError:    # a project of another template: twin_map.py then draws only the block diagram
    model_definition = sensors = None


# ------------------------------------------------------------------ Python expression -> MathML
def mi(base, sub=""):
    one = "<mi>%s</mi>" % escape(base) if len(base) == 1 else '<mi mathvariant="normal">%s</mi>' % escape(base)
    if not sub:
        return one
    return "<msub>%s<mtext>%s</mtext></msub>" % (one, escape(sub))


def mo(op):
    return "<mo>%s</mo>" % escape(op)


def row(*parts):
    return "<mrow>%s</mrow>" % "".join(parts)


def paren(inner):
    return row(mo("("), inner, mo(")"))


def number(v):
    text = "%g" % v
    if "e" in text:
        mantissa, exp = text.split("e")
        return row("<mn>%s</mn>" % mantissa, mo("×"), "<msup><mn>10</mn><mn>%d</mn></msup>" % int(exp))
    return "<mn>%s</mn>" % text


PREC = {ast.Add: 1, ast.Sub: 1, ast.Mult: 2, ast.Div: 3, ast.Pow: 4}


def convert(node, symbols, parent=0):
    if isinstance(node, ast.Constant):
        return number(node.value)
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return "<mi>π</mi>"
        s = symbols.get(node.id)
        return mi(s[0], s[1]) if s else mi(node.id)
    if isinstance(node, ast.UnaryOp):
        return row(mo("−"), convert(node.operand, symbols, 3))
    if isinstance(node, ast.BinOp):
        kind = type(node.op)
        if kind is ast.Div:
            return "<mfrac>%s%s</mfrac>" % (row(convert(node.left, symbols)), row(convert(node.right, symbols)))
        if kind is ast.Pow:
            return "<msup>%s%s</msup>" % (row(convert(node.left, symbols, 5)), row(convert(node.right, symbols)))
        p = PREC[kind]
        sign = {ast.Add: "+", ast.Sub: "−", ast.Mult: "·"}[kind]
        out = row(convert(node.left, symbols, p), mo(sign),
                  convert(node.right, symbols, p + (1 if kind is ast.Sub else 0)))
        return paren(out) if p < parent else out
    if isinstance(node, ast.Call):
        name = node.func.id
        args = [convert(a, symbols) for a in node.args]
        if name == "sqrt":
            return "<msqrt>%s</msqrt>" % args[0]
        if name == "abs":
            return row(mo("|"), args[0], mo("|"))
        inner = []
        for i, a in enumerate(args):
            inner += ([mo(",")] if i else []) + [a]
        return row(mi(name), paren(row(*inner)))
    raise ValueError("cannot render %s" % ast.dump(node))


def math(expr, symbols):
    return "<math>%s</math>" % convert(ast.parse(expr, mode="eval").body, symbols)


def terms_of(node, sign="+"):
    """Top-level terms of a sum as (sign, node)."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        return terms_of(node.left, sign) + [("+" if isinstance(node.op, ast.Add) else "−", node.right)]
    return [(sign, node)]


def equation(target, expr, symbols, kind="value", delay=None):
    lhs = symbols.get(target)
    lhs = mi(lhs[0], lhs[1]) if lhs else mi(target)
    body = convert(ast.parse(expr, mode="eval").body, symbols)
    if kind == "rate":
        lhs = "<mfrac>%s%s</mfrac>" % (row("<mi>d</mi>", lhs), row("<mi>d</mi><mi>t</mi>"))
    elif kind == "delay":
        d = symbols.get(delay)
        body = row(body, paren(row("<mi>t</mi>", mo("−"), mi(d[0], d[1]) if d else mi(str(delay)))))
    parts = terms_of(ast.parse(expr, mode="eval").body)
    if len(parts) >= 3 and len(expr) > 80:     # long sum: one term per line
        lines = [row(lhs, mo("="), convert(parts[0][1], symbols, 1))]
        lines += [row("<mspace width=\"2em\"/>", mo(sign), convert(n, symbols, 2)) for sign, n in parts[1:]]
        cells = "".join('<mtr><mtd style="text-align:left;padding:3px 0">%s</mtd></mtr>' % x for x in lines)
        return '<math display="block"><mtable>%s</mtable></math>' % cells
    return '<math display="block">%s%s%s</math>' % (lhs, mo("="), body)


# ------------------------------------------------------------------ meanings
def s(base, sub, meaning, unit=""):
    return (base, sub, meaning, unit)


def block_docs():
    """model_definition block id -> sheet text."""
    return {
        "stepper": {
            "summary": "Feed stepper motor. It pushes the solid rod into the hot-end at a constant speed (open loop).",
            "symbols": {
                "feed_rpm": s("n", "s", "Feed stepper speed set on the GUI", "rpm"),
                "feed_speed": s("v", "f", "Linear speed of the rod entering the nozzle", "mm/s"),
                "p": s("p", "", "Rod advance per stepper revolution", "mm/rev"),
                "step_loss": s("s", "loss", "Fraction of steps lost (0 = healthy)", "-"),
                "surge": s("s", "surge", "Feed surging on (fault F6, 0 = steady feed)", "-"),
                "t_surge": s("t", "s", "Time the surging has been on", "s"),
                "surge_low": s("k", "low", "Feed factor while starved (first third of each period)", "-"),
                "surge_high": s("k", "high", "Feed factor for the rest of each period", "-"),
                "surge_period": s("T", "s", "Surging period", "s"),
                "starved": s("\\sigma", "", "1 while the feed is starved, 0 otherwise", "-"),
            },
            "equations": {"t_surge": ("Clock of the surging: it runs only while the fault is on.", []),
                          "starved": ("Square wave: 1 during the first third of every period.", []),
                          "feed_speed": ("Revolutions per second times advance per revolution, minus the lost steps; "
                                         "with feed surging on, low for a third of each period and high for the rest.", [])},
        },
        "heater": {
            "summary": "Hot-end as one lumped thermal mass. The heater adds energy; convection, the cold rod entering and "
                       "radiation remove it. The losses act on the temperature of tau seconds ago (thermal lag).",
            "symbols": {
                "heater_pwm": s("u", "h", "Heater duty from the temperature loop", "%"),
                "feed_speed": s("v", "f", "Rod speed from the feed stepper", "mm/s"),
                "T": s("T", "", "Hot-end temperature (state of the model)", "°C"),
                "T_tau": s("T", "τ", "Hot-end temperature tau seconds ago", "°C"),
                "hot_end_temperature": s("T", "out", "Output of the block: the hot-end temperature", "°C"),
                "K2": s("K", "2", "Heating gain: heating rate at 100 % duty", "°C/s"),
                "K_conv": s("K", "conv", "Convective loss coefficient (hA / C_th)", "1/s"),
                "K1": s("K", "1", "Radiative loss coefficient", "1/(K³ s)"),
                "K_feed": s("K", "feed", "Cooling caused by the cold rod being fed", "1/(s mm/s)"),
                "tau": s("τ", "", "Delay between a temperature change and the losses reacting to it", "s"),
                "T_amb": s("T", "amb", "Room temperature", "°C"),
                "u_max": s("u", "max", "Duty that corresponds to full heater power", "%"),
                "efficiency": s("η", "", "Heater health: 1 = full power", "-"),
                "stuck_on": s("s", "on", "Heater driver stuck at full duty (fault F11): 0 = healthy, 1 = stuck", "-"),
            },
            "equations": {
                "T_tau": ("Delayed copy of the temperature, used by all the loss terms.", []),
                "T": ("Energy balance: rate of change of the temperature = heat in − losses. It is integrated every time step.", [
                    ("K2 * efficiency * (heater_pwm * (1 - stuck_on) + u_max * stuck_on) / u_max",
                     "+ Heat delivered by the heater (at full duty when the driver is stuck on)"),
                    ("K_conv * (T_tau - T_amb)", "− Convective loss to the room air"),
                    ("K_feed * feed_speed * (T_tau - T_amb)", "− Cooling by the rod that enters cold (K_feed = 0 now: no effect)"),
                    ("K1 * ((T_tau + 273.15)**4 - (T_amb + 273.15)**4)", "− Radiation loss (temperatures in kelvin)"),
                ]),
                "hot_end_temperature": ("The state T is published to the rest of the twin.", []),
            },
        },
        "nozzle": {
            "summary": "Nozzle. Converts the rod speed into volumetric flow of molten polymer; nothing flows if the hot-end is cold.",
            "symbols": {
                "feed_speed": s("v", "f", "Rod speed from the feed stepper", "mm/s"),
                "hot_end_temperature": s("T", "", "Hot-end temperature", "°C"),
                "melt_efficiency": s("η", "m", "Fraction of the fed rod that flows (0 to 1)", "-"),
                "flow_rate": s("Q", "", "Volumetric flow leaving the nozzle", "mm³/s"),
                "D_r": s("D", "r", "Diameter of the feed rod", "mm"),
                "T_melt": s("T", "melt", "Temperature where flow starts", "°C"),
                "T_ok": s("T", "ok", "Temperature where the rod flows completely", "°C"),
                "k_Q": s("k", "Q", "Flow correction factor (provisional, one operating point)", "-"),
                "clog": s("c", "", "Nozzle clog fraction (0 = clean)", "-"),
                "x_fed": s("x", "f", "Length of rod fed so far (state)", "mm"),
                "preform_var": s("a", "pre", "Preform diameter variation, relative amplitude (fault F6, 0 = uniform rod)", "-"),
                "preform_period": s("λ", "pre", "Length of rod over which the preform diameter repeats", "mm"),
            },
            "equations": {
                "x_fed": ("The fed rod length grows with the rod speed.", []),
                "melt_efficiency": ("Linear ramp: 0 below T_melt, 1 above T_ok.", []),
                "flow_rate": ("Rod cross section × rod speed, scaled by melting, clogging and the correction factor. The rod "
                              "diameter varies along the rod when the preform is uneven.", []),
            },
        },
        "motor": {
            "summary": "DC motor that turns the take-up spool: a straight line from duty to steady rpm, a dead zone at low "
                       "duty and a first-order lag.",
            "symbols": {
                "motor_pwm": s("u", "m", "Motor duty from the spooler loop", "%"),
                "rpm_ss": s("n", "ss", "Speed the motor would reach at this duty", "rpm"),
                "rpm": s("n", "", "Actual motor speed (state)", "rpm"),
                "K": s("K", "", "Slope of the static line", "rpm per %"),
                "rpm0": s("n", "0", "Offset of the static line", "rpm"),
                "u_min": s("u", "min", "Dead zone: below this duty the motor does not turn", "%"),
                "u_width": s("u", "w", "Width of the transition out of the dead zone", "%"),
                "tau": s("τ", "", "Motor time constant", "s"),
                "drive_gain": s("g", "d", "Drive health: 1 = full duty reaches the motor", "-"),
                "friction": s("f", "", "Friction health: 1 = nominal, larger = more friction", "-"),
            },
            "equations": {
                "rpm_ss": ("Static line, switched off inside the dead zone and divided by the friction.", []),
                "rpm": ("The speed approaches the steady value with time constant tau.", []),
            },
        },
        "spool": {
            "summary": "Take-up spool. Turns motor speed into the speed that pulls the fiber; its radius grows as fiber is wound.",
            "symbols": {
                "rpm": s("n", "", "Motor speed", "rpm"),
                "fiber_diameter": s("d", "", "Fiber diameter of the previous step", "mm"),
                "take_up_speed": s("v", "t", "Linear speed pulling the fiber", "mm/s"),
                "r": s("r", "", "Current spool radius (state)", "mm"),
                "spool_radius": s("r", "out", "Output: spool radius", "mm"),
                "r0": s("r", "0", "Radius of the empty spool", "mm"),
                "N": s("N", "", "Transmission ratio between motor and spool", "-"),
                "w": s("w", "", "Spool width", "mm"),
                "belt_slip": s("s", "belt", "Belt slip fraction (0 = no slip)", "-"),
            },
            "equations": {
                "take_up_speed": ("Surface speed of the spool, minus belt slip.", []),
                "r": ("Wound fiber volume spread over the spool surface makes the radius grow.", []),
                "spool_radius": ("The state r is published.", []),
            },
        },
        "fans": {
            "summary": "Cooling fans. Converts the fan duty into a level between 0 and 1.",
            "symbols": {
                "fan_pwm": s("u", "fan", "Fan duty set on the GUI", "%"),
                "fan_level": s("u", "a", "Normalized cooling level (0 to 1)", "-"),
                "pwm_max": s("u", "max", "Duty that corresponds to full airflow", "%"),
                "efficiency": s("η", "", "Fan health: 1 = full airflow", "-"),
            },
            "equations": {"fan_level": ("Duty limited to its range, normalized and scaled by the fan health.", [])},
        },
        "filament": {
            "summary": "Temperature of the filament between the nozzle and the spool: heated by the hot-end, cooled by the fans.",
            "symbols": {
                "hot_end_temperature": s("T", "", "Hot-end temperature", "°C"),
                "fan_level": s("u", "a", "Cooling level from the fans", "-"),
                "T_f": s("T", "f", "Filament temperature (state)", "°C"),
                "filament_temperature": s("T", "f,out", "Output: filament temperature", "°C"),
                "alpha_f": s("α", "f", "How fast the filament follows the hot-end", "1/s"),
                "K_cf": s("K", "cf", "Fan cooling coefficient", "1/s"),
                "T_amb": s("T", "amb", "Room temperature", "°C"),
            },
            "equations": {
                "T_f": ("Heating from the hot-end minus cooling by the air flow.", [
                    ("alpha_f * (hot_end_temperature - T_f)", "+ Heating from the hot-end"),
                    ("K_cf * fan_level * (T_f - T_amb)", "− Fan cooling"),
                ]),
                "filament_temperature": ("The state T_f is published.", []),
            },
        },
        "spinline": {
            "summary": "Draw zone, where the final fiber diameter is set. Mass conservation gives a base diameter, corrected "
                       "by temperature and fan, and reached with a first-order lag.",
            "symbols": {
                "flow_rate": s("Q", "", "Flow from the nozzle", "mm³/s"),
                "take_up_speed": s("v", "t", "Pulling speed from the spool", "mm/s"),
                "hot_end_temperature": s("T", "", "Hot-end temperature", "°C"),
                "fan_level": s("u", "a", "Cooling level from the fans", "-"),
                "drawing": s("χ", "", "Is fiber being pulled? 0 = no, 1 = yes", "-"),
                "d_mass": s("d", "m", "Diameter from mass conservation alone", "mm"),
                "d_target": s("d", "*", "Diameter the fiber is heading to", "mm"),
                "d": s("d", "", "Fiber diameter (state)", "mm"),
                "fiber_diameter": s("d", "out", "Output: fiber diameter", "mm"),
                "d_max": s("d", "max", "Largest possible diameter (nozzle)", "mm"),
                "c_T": s("c", "T", "Diameter change per °C of hot-end", "1/°C"),
                "c_fan": s("c", "fan", "Diameter change from fan 0 to 100 %", "-"),
                "T_ref": s("T", "ref", "Temperature where the temperature correction is zero", "°C"),
                "fan_ref": s("u", "a,ref", "Fan level where the fan correction is zero", "-"),
                "tau_d": s("τ", "d", "Time constant of the diameter while drawing", "s"),
                "tau_off": s("τ", "off", "Time constant of the decay when not drawing", "s"),
                "v_min": s("v", "min", "Pulling speed where drawing starts", "mm/s"),
                "v_band": s("v", "band", "Speed range of the transition to drawing", "mm/s"),
                "k_sync": s("k", "sync", "Level correction learned by the observer (1 in the free twin)", "-"),
                "can_break": s("b", "", "Fiber can break when overheated (fault F11): 0 = no break model", "-"),
                "T_break": s("T", "break", "Hot-end temperature above which the fiber breaks (assumed)", "°C"),
                "broken": s("β", "", "Fiber broken (state, latched): 0 = drawing, 1 = broken", "-"),
            },
            "equations": {
                "broken": ("Latches to 1 once the hot-end passes T_break while can_break is 1; back to 0 with can_break.", []),
                "drawing": ("Gate that turns the spinline on when the spool pulls and the fiber is not broken.", []),
                "d_mass": ("Volume in = volume out: Q = π/4 · d² · v_t.", []),
                "d_target": ("Base diameter × draw factor (temperature and fan) × observer correction.", [
                    ("c_T * (hot_end_temperature - T_ref)", "Temperature effect (small, not significant)"),
                    ("c_fan * (fan_level - fan_ref)", "Fan effect: more air, thinner fiber"),
                ]),
                "d": ("First-order response: tau_d while drawing, tau_off when it stops.", []),
                "fiber_diameter": ("The state d is published.", []),
            },
            "note": "filament_temperature is wired into this block but no equation of the current level uses it.",
        },
    }


def pid_symbols(extra):
    out = {
        "e": s("e", "", "Error"), "I": s("I", "", "Integral of the error (new value)"),
        "I_prev": s("I", "k−1", "Integral at the previous sample"), "D": s("D", "", "Derivative term"),
        "u": s("u", "", "PID output before limits"), "Kp": s("K", "p", "Proportional gain"),
        "Ki": s("K", "i", "Integral gain"), "Kd": s("K", "d", "Derivative gain"),
        "Ts": s("T", "s", "Sampling time of the loop", "s"), "dt": s("Δt", "", "Time since the previous sample", "s"),
    }
    out.update(extra)
    return out


def code_docs(machine):
    """table id -> sheet of the parts that are Python code: (target, expr, meaning)."""
    fred3 = machine == "fred3"
    temp = {
        "e": None,
        "T_sp": s("T", "sp", "Temperature setpoint", "°C"), "T_meas": s("T", "meas", "Virtual thermistor reading", "°C"),
        "T_prev": s("T", "meas,k−1", "Previous reading", "°C"), "heater_pwm": s("u", "h", "Heater duty sent to the hot-end", "%"),
        "counts": s("u", "counts", "Firmware PWM value (0 to 255)", "counts"),
    }
    temp.pop("e")
    motor = {
        "rpm_sp": s("n", "sp", "Target spool speed", "rpm"), "rpm_meas": s("n", "meas", "Virtual encoder reading", "rpm"),
        "rpm_prev": s("n", "k−1", "Previous reading", "rpm"), "e_prev": s("e", "k−1", "Previous error"),
        "motor_pwm": s("u", "m", "Motor duty sent to the DC motor", "%"),
        "counts": s("u", "counts", "Firmware PWM value (0 to 255)", "counts"),
        "n_out": s("n", "out", "PID output expressed in rpm", "rpm"),
        "slope": s("m", "cal", "Slope of the rpm to duty calibration line", "%/rpm"),
        "intercept": s("b", "cal", "Offset of the calibration line", "%"),
    }
    docs = {}
    if fred3:
        docs["c_temp"] = {
            "summary": "Temperature PID of the FrED 3.0 ESP32 firmware, replicated in the twin. These equations apply when "
                       "heater_mode is closed; in open mode heater_pwm is the GUI value, in off mode it is 0.",
            "symbols": pid_symbols(temp),
            "equations": [
                ("e", "T_sp - T_meas", "How far the temperature is from the setpoint."),
                ("I", "clip(I_prev + e * Ts, -50, 50)", "Accumulated error, limited to ±50."),
                ("D", "(T_meas - T_prev) / Ts", "Derivative of the measurement (not of the error)."),
                ("u", "Kp * e + Ki * I - Kd * D", "PID sum."),
                ("counts", "int(clip(u, 0, 15))", "Firmware limit of 15 of 255. It is 0 if T_meas ≥ T_sp + 10."),
                ("heater_pwm", "counts * 100 / 255", "Converted to percent (maximum 5.9 %)."),
            ],
        }
        docs["c_dia"] = {
            "summary": "Outer diameter loop of the ESP32 firmware. With diameter_mode closed it sets the spool target speed "
                       "every 2 s; otherwise target_rpm is the GUI spooler setpoint.",
            "symbols": pid_symbols({
                "d_sp": s("d", "sp", "Diameter setpoint", "mm"), "d_meas": s("d", "meas", "Virtual camera reading", "mm"),
                "d_prev": s("d", "k−1", "Previous reading", "mm"), "target_rpm": s("n", "sp", "Spool target speed", "rpm"),
                "BASE_RPM": s("n", "base", "Fixed base speed in the firmware", "rpm"),
            }),
            "equations": [
                ("e", "d_sp - d_meas", "Diameter error, with the sign used by the firmware."),
                ("I", "I_prev + e * Ts", "Accumulated error."),
                ("D", "(d_meas - d_prev) / Ts", "Derivative of the measurement."),
                ("target_rpm", "clip(BASE_RPM + Kp * e + Ki * I - Kd * D, 1, 60)", "Correction around the base speed, 1 to 60 rpm."),
            ],
        }
        docs["c_motor"] = {
            "summary": "Spooler PID of the ESP32 firmware (every 10 ms). Applies when motor_mode is closed.",
            "symbols": pid_symbols(motor),
            "equations": [
                ("e", "rpm_sp - abs(rpm_meas)", "Speed error."),
                ("I", "I_prev + e * Ts", "Accumulated error (no limit in the firmware)."),
                ("D", "(abs(rpm_meas) - rpm_prev) / Ts", "Derivative of the measurement."),
                ("counts", "int(clip(Kp * e + Ki * I - Kd * D, 0, 255))", "PID sum limited to the PWM range."),
                ("motor_pwm", "counts * 100 / 255", "Converted to percent."),
            ],
        }
    else:
        docs["c_temp"] = {
            "summary": "Temperature PID of the MIT FrED GUI. Applies when heater_mode is closed; in open mode heater_pwm is "
                       "the GUI value, in off mode it is 0.",
            "symbols": pid_symbols(temp),
            "equations": [
                ("e", "T_sp - T_meas", "How far the temperature is from the setpoint."),
                ("I", "I_prev + e * dt", "Accumulated error, without limit."),
                ("D", "-(T_meas - T_prev) / dt", "Derivative of the measurement, with sign included."),
                ("heater_pwm", "clip(Kp * e + Ki * I + Kd * D, 0, 100)", "PID sum limited to 0 to 100 %."),
            ],
        }
        docs["c_motor"] = {
            "summary": "Spooler PID of the MIT FrED GUI. It works in rpm and a calibration line converts the result to duty. "
                       "target_rpm is the GUI setpoint (no diameter loop).",
            "symbols": pid_symbols({**motor, "target_rpm": s("n", "sp", "Spool target speed", "rpm")}),
            "equations": [
                ("target_rpm", "rpm_sp", "The target is the GUI setpoint."),
                ("e", "target_rpm - rpm_meas", "Speed error."),
                ("I", "clip(I_prev + e * dt, -100, 100)", "Accumulated error, limited to ±100."),
                ("D", "(e - e_prev) / dt", "Derivative of the error."),
                ("n_out", "Kp * e + Ki * I + Kd * D", "PID sum in rpm."),
                ("motor_pwm", "clip(slope * n_out + intercept, 0, 100)", "Calibration line to duty."),
            ],
        }
    docs["b_thermistor"] = {
        "summary": "Virtual temperature sensor: reproduces the NTC thermistor, the ADC and the firmware filter. The control "
                   "loop of the twin reads this, not the real thermistor.",
        "symbols": {
            "T": s("T", "", "Hot-end temperature of the model", "°C"), "T_true": s("T", "true", "Temperature seen by the sensor", "°C"),
            "R": s("R", "ntc", "Thermistor resistance", "Ω"), "adc": s("c", "adc", "ADC count", "counts"),
            "V": s("V", "", "Voltage at the ADC pin", "V"), "T_adc": s("T", "adc", "Temperature recovered from the ADC", "°C"),
            "T_prev": s("T", "meas,k−1", "Previous filtered reading", "°C"),
            "measured_temperature": s("T", "meas", "Filtered reading, the output", "°C"),
            "gain": s("g", "", "Sensor gain error (1 = healthy)", "-"), "offset": s("b", "", "Sensor drift (0 = healthy)", "°C"),
            "open_circuit": s("o", "c", "1 = broken wire", "-"), "alpha": s("α", "", "Low-pass filter weight", "-"),
            "Ts": s("T", "s", "Sampling time", "s"), "R0": s("R", "0", "NTC resistance at T0", "Ω"),
            "T0": s("T", "0", "Reference temperature of the NTC", "K"), "B": s("B", "", "NTC Beta constant", "K"),
            "R_div": s("R", "div", "Divider resistor", "Ω"), "vcc": s("V", "cc", "Supply voltage", "V"),
            "bits": s("b", "adc", "ADC resolution", "bits"),
        },
        "equations": [
            ("T_true", "gain * T + offset", "Sensor health applied to the model temperature."),
            ("R", "R0 * exp(B * (1 / (T_true + 273.15) - 1 / T0))", "NTC Beta equation."),
            ("adc", "round(R_div / (R_div + R) * (2**bits - 1))", "Voltage divider read by the ADC (0 if open circuit)."),
            ("V", "adc * vcc / (2**bits - 1)", "The firmware converts the count back to voltage."),
            ("R", "(vcc - V) * R_div / V", "Resistance recovered from the voltage."),
            ("T_adc", "1 / (ln(R / R0) / B + 1 / T0) - 273.15", "Inverse Beta equation (10 °C if the count is ≤ 10)."),
            ("measured_temperature", "T_prev + alpha * (T_adc - T_prev)", "Exponential low-pass filter, every Ts."),
        ],
    }
    docs["b_encoder"] = {
        "summary": "Virtual spool encoder: counts pulses of the motor and converts them to rpm.",
        "symbols": {
            "rpm": s("n", "", "Motor speed of the model", "rpm"), "pos": s("c", "", "Encoder position", "counts"),
            "pos_prev": s("c", "k−1", "Position at the previous sample", "counts"), "dt": s("Δt", "", "Simulation step", "s"),
            "counts_per_rev": s("N", "enc", "Encoder counts per revolution", "counts/rev"),
            "Ts": s("T", "s", "Sampling time", "s"), "missed_counts": s("m", "", "Fraction of pulses missed", "-"),
            "glitch_rate": s("g", "", "Fraction of samples read wrong over SPI (fault F2)", "-"),
            "glitch_gain": s("k", "g", "Factor of a wrong reading, drawn between glitch_gain_min and glitch_gain_max", "-"),
            "rpm_discard": s("n", "disc", "Readings above it become 0 (MIT GUI: 65 rpm; 0 = no discard)", "rpm"),
            "keep": s("k", "", "0 when the reading is above rpm_discard (and rpm_discard > 0), else 1", "-"),
            "measured_rpm": s("n", "meas", "Measured speed, the output", "rpm"),
        },
        "equations": [
            ("pos", "pos_prev + rpm / 60 * counts_per_rev * dt * (1 - missed_counts)", "Pulses accumulate while the motor turns."),
            ("measured_rpm", "abs((floor(pos) - floor(pos_prev)) / counts_per_rev / Ts * 60)", "Count difference over one sample."),
            ("measured_rpm", "measured_rpm * glitch_gain", "With probability glitch_rate, a wrong read (speed spike)."),
            ("measured_rpm", "measured_rpm * keep", "Readings above the discard limit become 0 (no limit when rpm_discard is 0)."),
        ],
    }
    docs["b_camera"] = {
        "summary": "Virtual camera: reproduces the pixel quantization, noise and filters of the diameter measurement.",
        "symbols": {
            "fiber_diameter": s("d", "", "Diameter of the model", "mm"), "px": s("p", "x", "Measured width", "pixels"),
            "noise": s("ε", "", "Gaussian noise with deviation sigma_px · noise_mult", "pixels"),
            "mm_per_px": s("k", "px", "Camera calibration", "mm/px"), "bias": s("b", "", "Calibration offset (0 = healthy)", "mm"),
            "alpha": s("α", "", "Filter weight", "-"), "median_window": s("w", "", "Samples in the median filter", "samples"),
            "px_f": s("p", "f", "Filtered width", "pixels"), "px_prev": s("p", "f,k−1", "Previous filtered width", "pixels"),
            "measured_diameter": s("d", "meas", "Measured diameter, the output", "mm"),
            "sigma_px": s("σ", "px", "Pixel noise", "pixels"), "noise_mult": s("m", "n", "Noise health multiplier", "-"),
            "fps": s("f", "s", "Camera samples per second", "1/s"), "dropout": s("p", "drop", "Fraction of frames lost", "-"),
            "take_up_speed": s("v", "t", "Pulling speed from the spool", "mm/s"),
            "min_speed": s("v", "lost", "Below this pulling speed the camera loses the fiber (retired fault, 0 = never)", "mm/s"),
            "wobble": s("A", "w", "Swing of the reading, up and down (fault F9, 0 = none)", "mm"),
            "wobble_period": s("T", "w", "Period of that swing", "s"),
        },
        "equations": [
            ("px", "round((fiber_diameter + bias) / mm_per_px + noise)", "Diameter seen as a whole number of pixels. No new "
             "sample when the frame is dropped or the pulling speed is below min_speed (the last reading is held)."),
            ("px_f", "px_prev + alpha * (median(px) - px_prev)", "Median of the last samples, then low-pass."),
            ("measured_diameter", "px_f * mm_per_px", "Back to millimetres."),
        ],
    }
    docs["o_obs"] = {
        "summary": "Observer of the synced twin: the only place where a real measurement keeps correcting the model while "
                   "it runs. A fast correction pulls the diameter; a slow one learns a persistent level error.",
        "symbols": {
            "e": s("ε", "", "Innovation: measured minus synced twin", "mm"), "measured": s("d", "real", "Real measured diameter", "mm"),
            "d": s("d", "", "Diameter of the synced twin", "mm"), "d_new": s("d", "new", "Corrected diameter", "mm"),
            "k_sync": s("k", "sync", "Learned level correction", "-"), "k_prev": s("k", "k−1", "Previous correction", "-"),
            "dt": s("Δt", "", "Time between device rows", "s"), "tau_fast": s("τ", "fast", "Fast correction time constant", "s"),
            "tau_slow": s("τ", "slow", "Learning time constant", "s"), "k_min": s("k", "min", "Lower limit", "-"),
            "k_max": s("k", "max", "Upper limit", "-"), "min_ig": s("d", "min,real", "Smallest real value taken as fiber", "mm"),
            "min_twin": s("d", "min", "Smallest twin value taken as fiber", "mm"),
            "settle_s": s("t", "settle", "Quiet time required before learning", "s"),
        },
        "equations": [
            ("e", "measured - d", "Difference between reality and the model."),
            ("d_new", "d + min(dt / tau_fast, 1) * e", "Fast pull of the diameter towards the measurement."),
            ("k_sync", "clip(k_prev + min(dt / tau_slow, 1) * k_prev * e / max(d, min_twin), k_min, k_max)",
             "Slow learning, only with stable inputs and fiber and no active fault."),
        ],
    }
    docs["m_health"] = {
        "summary": "Normalized margins of the machine: 1 is nominal, 0 is at the limit. The index is the worst of them.",
        "symbols": {
            "m_diameter": s("m", "d", "Diameter margin"), "m_temperature": s("m", "T", "Over-temperature margin"),
            "m_heater": s("m", "h", "Heater saturation margin"), "m_motor": s("m", "m", "Motor saturation margin"),
            "HI": s("HI", "", "Health index"), "d": s("d", "", "Fiber diameter", "mm"), "T": s("T", "", "Hot-end temperature", "°C"),
            "heater_pwm": s("u", "h", "Heater duty", "%"), "motor_pwm": s("u", "m", "Motor duty", "%"),
            "d_sp": s("d", "sp", "Diameter setpoint", "mm"), "tol_d": s("δ", "d", "Diameter tolerance", "mm"),
            "T_sp": s("T", "sp", "Temperature setpoint", "°C"), "T_max": s("T", "max", "Temperature limit", "°C"),
            "heater_pwm_nom": s("u", "h,nom", "Normal heater duty", "%"), "heater_pwm_max": s("u", "h,max", "Heater limit", "%"),
            "motor_pwm_nom": s("u", "m,nom", "Normal motor duty", "%"), "motor_pwm_max": s("u", "m,max", "Motor limit", "%"),
        },
        "equations": [
            ("m_diameter", "1 - abs(d - d_sp) / tol_d", "Distance to the diameter tolerance."),
            ("m_temperature", "(T_max - T) / (T_max - T_sp)", "Distance to over-temperature."),
            ("m_heater", "(heater_pwm_max - heater_pwm) / (heater_pwm_max - heater_pwm_nom)", "Heater reserve."),
            ("m_motor", "(motor_pwm_max - motor_pwm) / (motor_pwm_max - motor_pwm_nom)", "Motor reserve."),
            ("HI", "clip(min(m_diameter, m_temperature, m_heater, m_motor), 0, 1)", "The worst margin decides."),
        ],
    }
    return docs


# parameter names of the map nodes -> symbol names used in the equations
ALIASES = {"kp": "Kp", "ki": "Ki", "kd": "Kd"}


def components(machine, graph):
    """Sheets in the order of the map tables."""
    blocks, parts, defs = block_docs(), code_docs(machine), {b["id"]: b for b in model_definition.BLOCKS}
    table_of = {nid: t for t in graph.tables for nid in t["rows"]}
    out = []
    for table in graph.tables:
        tid = table["id"]
        bid = tid[2:] if tid.startswith("b_") else None
        params = {}
        for nid in table["rows"]:
            for p in graph.nodes[nid]["params"]:
                params.setdefault(p["name"], dict(p))
        if bid in defs:
            doc = blocks.get(bid, {"summary": "", "symbols": {}, "equations": {}})
            symbols = doc["symbols"]
            equations, sources = [], []
            for e in defs[bid]["equations"]:
                meaning, terms = doc["equations"].get(e["target"], ("", []))
                equations.append({"target": e["target"], "math": equation(e["target"], e["expr"], symbols, e["kind"], e.get("delay")),
                                  "meaning": meaning, "code": e["expr"],
                                  "terms": [{"math": math(x, symbols), "meaning": m} for x, m in terms]})
                sources.append((e["target"], e["expr"]))
        elif tid in parts:
            doc = parts[tid]
            symbols = doc["symbols"]
            equations = [{"target": t, "math": equation(t, x, symbols), "meaning": m, "code": "", "terms": []}
                         for t, x, m in doc["equations"]]
            sources = [(t, x) for t, x, _ in doc["equations"]]
            if bid == "thermistor":
                defaults = inspect.signature(sensors.thermistor_temperature).parameters
                for name in ("R0", "T0", "B", "R_div", "vcc", "bits"):
                    params[name] = {"name": name, "value": defaults[name].default, "unit": "", "source": "twin/physics/sensors.py"}
        else:
            continue
        for p in params.values():
            sym = symbols.get(ALIASES.get(p["name"], p["name"]))
            p["math"] = "<math>%s</math>" % (mi(sym[0], sym[1]) if sym else mi(p["name"]))
            p["meaning"] = sym[2] if sym else ""
            p["unit"] = p["unit"] or (sym[3] if sym else "")
        names = []
        for target, expr in sources:
            tree = ast.parse(expr, mode="eval")
            calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call)}
            for name in [target] + [n.id for n in ast.walk(tree) if isinstance(n, ast.Name)]:
                if name not in names and name not in calls and name != "pi":
                    names.append(name)
        known = {ALIASES.get(n, n) for n in params}
        variables = [{"math": "<math>%s</math>" % mi(symbols[n][0], symbols[n][1]), "name": n, "meaning": symbols[n][2],
                      "unit": symbols[n][3]} for n in names if n in symbols and n not in known]
        mine = set(table["rows"])
        receives, sends = [], []
        for e in graph.edges:
            if e["kind"] in ("data", "feedback"):
                if e["to"] in mine and e["from"] not in mine and e["from"] not in receives:
                    receives.append(e["from"])
                if e["from"] in mine and e["to"] not in mine and e["to"] not in sends:
                    sends.append(e["to"])
        refs = sorted({graph.nodes[n]["code"] for n in mine if graph.nodes[n]["code"]})
        faults = " ".join(graph.nodes[n]["note"] for n in table["rows"] if graph.nodes[n]["note"].startswith("Fault"))
        out.append({"id": tid, "title": table["title"], "summary": doc["summary"], "note": doc.get("note", ""),
                    "equations": equations, "variables": variables, "params": list(params.values()), "receives": receives,
                    "sends": sends, "faults": faults, "code": refs,
                    "from": {n: table_of[n]["title"] for n in receives + sends}})
    return out
