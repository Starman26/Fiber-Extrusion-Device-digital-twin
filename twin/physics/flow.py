"""Material feed and nozzle flow."""
import math


def feed_speed(stepper_rpm: float, advance_per_rev: float) -> float:
    """Linear rod speed [mm/s] from stepper speed [rpm] and rod advance per revolution [mm/rev]."""
    return stepper_rpm / 60.0 * advance_per_rev


def melt_efficiency(T: float, T_melt: float, T_ok: float) -> float:
    """Level 0. Fraction of fed material that flows, ramp from 0 at T_melt to 1 at T_ok [degC]."""
    x = (T - T_melt) / (T_ok - T_melt)
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def volumetric_flow(rod_diameter: float, v_feed: float, efficiency: float = 1.0, clog: float = 0.0) -> float:
    """Volumetric flow rate Q [mm^3/s] delivered by the nozzle, from volume conservation of the solid rod."""
    return math.pi / 4.0 * rod_diameter ** 2 * v_feed * efficiency * (1.0 - clog)
