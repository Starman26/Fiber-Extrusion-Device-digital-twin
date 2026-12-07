"""twin: digital twin of the FrED (NERVE), built on digital_twin_modeler. Architecture in twin/graph.py."""
from twin.graph import build_graph
from twin.pipeline import FrEDTwin
from twin.faults import Fault, saxena_wear
from twin.health import HealthIndex, quality

__version__ = "0.2.0"

__all__ = ["build_graph", "FrEDTwin", "Fault", "saxena_wear", "HealthIndex", "quality"]
