"""Sensor conversions as implemented in FrED V3.0 firmware."""
import math


def ntc_resistance(T_celsius: float, R0: float = 100e3, T0: float = 298.15, B: float = 3950.0) -> float:
    """Thermistor resistance [ohm] from the Beta equation."""
    return R0 * math.exp(B * (1.0 / (T_celsius + 273.15) - 1.0 / T0))


def thermistor_adc(T_celsius: float, R_div: float = 100e3, vcc: float = 3.3, bits: int = 12) -> int:
    """ADC count read by the ESP32: NTC from VCC to the pin, R_div from the pin to ground."""
    r = ntc_resistance(T_celsius)
    v = vcc * R_div / (R_div + r)
    return int(round(v / vcc * (2 ** bits - 1)))


def thermistor_temperature(adc: int, R_div: float = 100e3, vcc: float = 3.3, bits: int = 12,
                           R0: float = 100e3, T0: float = 298.15, B: float = 3950.0) -> float:
    """Temperature [degC] recovered by the firmware from an ADC count; open circuit (adc <= 10) reports 10 degC."""
    if adc <= 10:
        return 10.0
    v = adc * vcc / (2 ** bits - 1)
    v = min(max(v, 0.05), vcc - 0.05)
    r = (vcc - v) * R_div / v
    return 1.0 / (math.log(r / R0) / B + 1.0 / T0) - 273.15


def ema(previous: float, value: float, alpha: float) -> float:
    return previous + alpha * (value - previous)


def encoder_rpm(delta_counts: int, counts_per_rev: float, Ts: float) -> float:
    """Speed [rpm] from a count difference over one sample; resolution = 60/(counts_per_rev Ts)."""
    return abs(delta_counts / counts_per_rev / Ts * 60.0)


def quantize(value: float, step: float) -> float:
    return round(value / step) * step
