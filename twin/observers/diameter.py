"""Diameter observer of the spinline: fast pull of the diameter state, slow learning of the level factor k_sync."""
from digital_twin_modeler import Observer


class DiameterObserver(Observer):
    """Pulls a twin's spinline towards the measured diameter.

    With fiber on both sides (measured >= min_ig, twin d >= min_twin):
        e = d_measured - d_twin
        d_twin += dt / tau_fast * e
        k_sync += dt / tau_slow * k_sync * e / d_twin    clamped to [k_min, k_max]
    k_sync learns only settle_s after the last input change and after fiber appears, and not while hold is set.
    """
    output = "fiber_diameter"

    def __init__(self, tau_fast=3.0, tau_slow=120.0, k_min=0.5, k_max=2.0, min_ig=0.1, min_twin=0.05, settle_s=120.0):
        self.tau_fast, self.tau_slow, self.k_min, self.k_max = tau_fast, tau_slow, k_min, k_max
        self.min_ig, self.min_twin, self.settle_s = min_ig, min_twin, settle_s
        self.innovation = float("nan")
        self.t_change = None        # last run-input change
        self.t_fiber = None         # start of fiber on both sides
        self.learning = False
        self.hold = False           # freeze k_sync during faults

    def bind(self, graph):
        spinline = graph.blocks["spinline"]
        if "d" not in spinline.state or "k_sync" not in spinline.params:
            raise KeyError("DiameterObserver needs a spinline block with state 'd' and parameter 'k_sync'")

    def update(self, twin, measured, dt, t=None):
        spinline = twin.blocks["spinline"]
        d = spinline.state["d"]
        self.innovation = float("nan")
        self.learning = False
        if measured is None or measured < self.min_ig or d < self.min_twin:
            self.t_fiber = None
            return
        if self.t_fiber is None:
            self.t_fiber = t
        e = measured - d
        self.innovation = e
        spinline.state["d"] = d + min(dt / self.tau_fast, 1.0) * e
        settled = t is None or ((self.t_change is None or t - self.t_change >= self.settle_s)
                                and t - self.t_fiber >= self.settle_s)
        if settled and not self.hold:
            self.learning = True
            k = spinline.params["k_sync"]
            k += min(dt / self.tau_slow, 1.0) * k * e / max(d, self.min_twin)
            spinline.params["k_sync"] = min(max(k, self.k_min), self.k_max)

    def report(self):
        return {"innovation": self.innovation, "learning": self.learning}
