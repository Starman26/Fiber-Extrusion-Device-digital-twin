"""twin: digital twin of the FrED (NERVE). Fixed architecture, replaceable physics."""
from twin.pipeline import FrEDTwin
from twin.faults import Fault, saxena_wear
from twin.health import HealthIndex, quality

__all__ = ["FrEDTwin", "Fault", "saxena_wear", "HealthIndex", "quality"]
