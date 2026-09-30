"""Rotational to linear conversions for the take-up spool."""
import math


def rpm_to_rad_s(rpm: float) -> float:
    return rpm * 2.0 * math.pi / 60.0


def rad_s_to_rpm(omega: float) -> float:
    return omega * 60.0 / (2.0 * math.pi)


def take_up_speed(motor_rpm: float, spool_radius: float, transmission_ratio: float = 1.0, slip: float = 0.0) -> float:
    """Linear fiber speed at the spool surface [mm/s]. transmission_ratio = motor turns per spool turn."""
    return rpm_to_rad_s(motor_rpm) / transmission_ratio * spool_radius * (1.0 - slip)


def spool_radius_rate(fiber_diameter: float, v_take_up: float, spool_radius: float, spool_width: float) -> float:
    """dr/dt [mm/s] of the wound spool, from volume conservation of the collected fiber."""
    return fiber_diameter ** 2 * v_take_up / (8.0 * spool_radius * spool_width)
