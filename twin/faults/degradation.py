"""Degradation laws."""
import math


def saxena_wear(t_min: float, a: float, b: float, d0: float = 0.0) -> float:
    """Exponential damage propagation w(t) = d0 + exp(a t^b) - 1, t in minutes; a in [0.001, 0.003], b in [1.4, 1.6]."""
    return d0 + math.exp(a * t_min ** b) - 1.0
