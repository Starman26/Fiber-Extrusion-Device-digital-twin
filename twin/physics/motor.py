"""DC motor that drives the take-up spool."""


def first_order_rpm_rate(rpm: float, u_m: float, K: float, tau: float) -> float:
    """Level 0. d(rpm)/dt [rpm/s] for G(s) = K/(tau s + 1); K in rpm per PWM count, tau in s."""
    return (K * u_m - rpm) / tau


def dc_motor_rates(i: float, omega: float, voltage: float,
                   R: float, L: float, K_e: float, K_t: float, J: float, b: float) -> tuple[float, float]:
    """Level 1 (FrED_modeling.pdf eqs. 71-72). (di/dt [A/s], domega/dt [rad/s^2]) from the armature circuit and the shaft torque balance."""
    di_dt = (voltage - R * i - K_e * omega) / L
    domega_dt = (K_t * i - b * omega) / J
    return di_dt, domega_dt


def pwm_to_voltage(pwm: float, supply_voltage: float, pwm_max: float = 255.0) -> float:
    return supply_voltage * pwm / pwm_max


def static_rpm(duty: float, K: float, rpm0: float, u_min: float, u_width: float = 1.0) -> float:
    """Level 1. Steady rpm for a duty [%]: the line K duty + rpm0 above the dead zone u_min, 0 below it (ramp of u_width)."""
    gate = (duty - u_min) / u_width
    gate = 0.0 if gate < 0.0 else 1.0 if gate > 1.0 else gate
    return (K * duty + rpm0) * gate


def first_order_rate(x: float, x_ss: float, tau: float) -> float:
    """dx/dt of a first-order lag toward its steady value x_ss with time constant tau [s]."""
    return (x_ss - x) / tau
