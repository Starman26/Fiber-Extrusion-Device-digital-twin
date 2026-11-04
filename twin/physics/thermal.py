"""Hot-end and filament thermal balances."""


def first_order_temperature_rate(T: float, u_h: float, K: float, tau: float, T_amb: float) -> float:
    """Level 0. dT/dt [degC/s]: tau dT/dt = K u_h - (T - T_amb); K in degC per PWM count."""
    return (K * u_h - (T - T_amb)) / tau


def hot_end_rate(T: float, u_h: float, u_f: float, T_amb: float,
                 K_2: float, K_conv: float, K_feed: float, K_1: float) -> float:
    """Level 1 (FrED_modeling.pdf eq. 70). dT/dt [degC/s]: heater input - convective loss - feed cooling - radiative loss.

    K_conv = hA/C_th, K_feed = c_f K_m/C_th. Pass T(t - tau) as T to evaluate the losses on the delayed state."""
    dT = T - T_amb
    T_k, Ta_k = T + 273.15, T_amb + 273.15
    return K_2 * u_h - K_conv * dT - K_feed * u_f * dT - K_1 * (T_k ** 4 - Ta_k ** 4)


def filament_temperature_rate(T_f: float, T: float, u_a: float, T_amb: float,
                              alpha_f: float, K_cf: float) -> float:
    """Level 1 (FrED_modeling.pdf eq. 69). dT_f/dt [degC/s]: hot-end heating - fan cooling; u_a normalized to [0, 1]."""
    return alpha_f * (T - T_f) - K_cf * u_a * (T_f - T_amb)
