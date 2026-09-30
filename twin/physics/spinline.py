"""Draw zone between the nozzle outlet and the take-up spool."""
import math


def static_diameter(Q: float, v_take_up: float) -> float:
    """Level 0. Steady-state fiber diameter [mm] from mass conservation: Q = pi/4 d^2 v_t."""
    if Q <= 0.0 or v_take_up <= 0.0:
        return 0.0
    return math.sqrt(4.0 * Q / (math.pi * v_take_up))


def draw_ratio(v_take_up: float, v_extrusion: float) -> float:
    return v_take_up / v_extrusion


def arrhenius_viscosity(T_f_kelvin: float, K_mu: float, E_a: float, R_g: float = 8.314) -> float:
    """Level 1. Melt viscosity [Pa s], mu = K_mu exp(E_a / (R_g T_f))."""
    return K_mu * math.exp(E_a / (R_g * T_f_kelvin))


def diameter_rate(d: float, omega: float, mu: float, d_n: float, tau_d: float,
                  K_pull: float, rho: float, g: float, L_f: float) -> float:
    """Level 1. dd/dt [mm/s]: nozzle relaxation minus (draw-down stretching + gravitational sag) / viscosity."""
    stretching = K_pull * omega + rho * math.pi / 4.0 * d ** 2 * g * L_f
    return (d_n - d) / tau_d - stretching / mu
