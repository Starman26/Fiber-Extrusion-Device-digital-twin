"""Fault injection and degradation laws (Saxena et al., 2008)."""
from twin.faults.degradation import saxena_wear
from twin.faults.fault import Fault

__all__ = ["Fault", "saxena_wear"]
