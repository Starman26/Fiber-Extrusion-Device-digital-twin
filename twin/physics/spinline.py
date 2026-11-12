"""Draw zone between the nozzle outlet and the take-up spool."""
import math


def static_diameter(Q: float, v_take_up: float, d_max: float = math.inf) -> float:
    """Level 0. Steady-state fiber diameter [mm] from mass conservation Q = pi/4 d^2 v_t, capped at the nozzle diameter d_max."""
    if Q <= 0.0:
        return 0.0
    if v_take_up <= 0.0:
        return d_max if math.isfinite(d_max) else 0.0
    return min(math.sqrt(4.0 * Q / (math.pi * v_take_up)), d_max)


def drawing(v_take_up: float, v_min: float = 2.0, v_band: float = 2.0) -> float:
    """Drawing gate 0..1: 0 below v_min [mm/s], 1 above v_min + v_band. Multiplies the target diameter."""
    if v_band <= 0.0:
        return 1.0 if v_take_up > v_min else 0.0
    return min(max((v_take_up - v_min) / v_band, 0.0), 1.0)


def draw_factor(T: float, fan_level: float, c_T: float, c_fan: float, T_ref: float = 97.0, fan_ref: float = 0.3,
                lo: float = 0.5, hi: float = 1.5) -> float:
    """Level 1. 1 + c_T (T - T_ref) + c_fan (fan_level - fan_ref), clipped to [lo, hi].

    IG-028 run 2026-10-22 22:06 (9 plateaus, 39 rpm, feed 0.2, 78-107 degC, fan 0-90 %):
    c_fan -0.117 (leave-one-out -0.05..-0.13), c_T +0.0018 1/degC (not significant)."""
    f = 1.0 + c_T * (T - T_ref) + c_fan * (fan_level - fan_ref)
    return min(max(f, lo), hi)


def thermal_draw_factor(T_f: float, T_ref: float, a: float, E_a: float, R_g: float = 8.314) -> float:
    """Level 1 (phase 1). (1 + a) / (1 + a r), r = mu(T_ref) / mu(T_f), Arrhenius viscosity, T in degC.

    Equals 1 at T_ref, at most 1 + a. E_a and a are placeholders."""
    r = math.exp(E_a / R_g * (1.0 / (T_ref + 273.15) - 1.0 / (T_f + 273.15)))
    return (1.0 + a) / (1.0 + a * r)


def draw_ratio(v_take_up: float, v_extrusion: float) -> float:
    return v_take_up / v_extrusion


def arrhenius_viscosity(T_f_kelvin: float, K_mu: float, E_a: float, R_g: float = 8.314) -> float:
    """Level 1. Melt viscosity [Pa s], mu = K_mu exp(E_a / (R_g T_f))."""
    return K_mu * math.exp(E_a / (R_g * T_f_kelvin))


def diameter_rate(d: float, omega: float, mu: float, d_n: float, tau_d: float,
                  K_pull: float, rho: float, g: float, L_f: float) -> float:
    """Level 1 (FrED_modeling.pdf eq. 68). dd/dt: nozzle relaxation - (draw-down + gravitational sag) / viscosity.

    K_pull = K_p K_v. Any consistent units (SI in fred_model)."""
    stretching = K_pull * omega + rho * math.pi / 4.0 * d ** 2 * g * L_f
    return (d_n - d) / tau_d - stretching / mu
