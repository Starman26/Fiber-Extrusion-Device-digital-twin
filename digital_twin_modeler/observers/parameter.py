"""Luenberger observer that feeds a measurement of the real system back into one state and one parameter of a block."""
import math

import numpy as np

from digital_twin_modeler.observers.base import Observer
from digital_twin_modeler.observers.luenberger import acker

__all__ = ["ParameterObserver"]


class ParameterObserver(Observer):
    """Luenberger observer on the augmented state [x, theta] of one block of a twin graph.

    x: block state seen by the measurement (unit gain from x to `output`). theta: block parameter, modelled as
    constant (theta' = 0). At every correction, with the block linearized at its operating point
    (a = d(x')/dx, e = d(x')/d(theta), finite differences on block.step):

        innovation = measured - twin output
        x     += k1 * innovation
        theta += k2 * innovation

    k1, k2 place the error poles of the sampled pair F = [[phi, gamma], [0, 1]], H = [1, 0] at exp(poles * dt).
    poles: (state pole, parameter pole) [1/s], negative.
    theta is frozen (state-only correction with poles[0]) while it is not observable (|e| < min_sensitivity, e.g.
    actuator off or in a dead zone), while hold is set, and for settle_s after either of those or changed(t).
    bounds: allowed theta as multiples of its value at compile time. valid: (min, max) accepted measurement.
    filter_s: theta uses the innovation and e averaged over filter_s (first-order). In closed loop the real controller
    turns sensor noise into actuator noise, so the raw innovation is correlated with e and innovation / e is biased;
    averaging both first removes that. Keep filter_s well below the parameter time constant.
    The twin must be driven by the same actuator inputs as the real system for theta to mean anything: needs names
    that actuator signal (Observer.needs).

    The same observer in one line, from a graph: graph.observe(output, corrects="block.state", learns="param", poles=...).
    """

    def __init__(self, block, state, param, output, poles, bounds=(0.5, 2.0), min_sensitivity=0.0, settle_s=0.0,
                 valid=(None, None), filter_s=0.0, eps=1e-4, needs=None):
        if len(poles) != 2 or max(poles) >= 0:
            raise ValueError("poles must be two negative numbers: (state pole, parameter pole)")
        self.block, self.state, self.param, self.output, self.needs = block, state, param, output, needs
        self.poles, self.bounds, self.min_sensitivity = tuple(poles), tuple(bounds), min_sensitivity
        self.settle_s, self.valid, self.filter_s, self.eps = settle_s, tuple(valid), filter_s, eps
        self.nominal = None
        self.mean_innovation = None
        self.mean_sensitivity = None
        self.innovation = float("nan")
        self.sensitivity = float("nan")
        self.learning = False
        self.hold = False
        self.t_change = None

    def bind(self, graph):
        if self.block not in graph.blocks:
            raise KeyError(f"no block '{self.block}' in graph '{graph.name}'")
        blk = graph.blocks[self.block]
        if self.state not in blk.state:
            raise KeyError(f"block '{self.block}' has no state '{self.state}'")
        if self.param not in blk.params:
            raise KeyError(f"block '{self.block}' has no parameter '{self.param}'")
        if self.output not in graph.producer:
            raise KeyError(f"no node of graph '{graph.name}' produces '{self.output}'")
        self.nominal = float(blk.params[self.param])

    def linearize(self, graph):
        """(a, e) = d(x')/dx, d(x')/d(theta) of the block at the signals of the last step."""
        blk = graph.blocks[self.block]
        u = {k: graph.signals[k] for k in blk.INPUTS}
        snapshot = blk.snapshot()
        theta = blk.params[self.param]
        dx = self.eps * max(abs(blk.state[self.state]), 1.0)
        dtheta = self.eps * max(abs(theta), self.eps)

        def rate(x_shift, theta_shift):
            blk.restore(snapshot)
            blk.state[self.state] += x_shift
            blk.params[self.param] = theta + theta_shift
            x0 = blk.state[self.state]
            blk.step(u, graph.dt)
            return (blk.state[self.state] - x0) / graph.dt

        try:
            f0 = rate(0.0, 0.0)
            a = (rate(dx, 0.0) - f0) / dx
            e = (rate(0.0, dtheta) - f0) / dtheta
        finally:
            blk.params[self.param] = theta
            blk.restore(snapshot)
        return a, e

    def gains(self, a, e, dt, learn=True):
        """(k1, k2) for a correction every dt seconds."""
        phi = math.exp(a * dt)
        z = [math.exp(p * dt) for p in self.poles]
        if not learn:
            return min(max(1.0 - z[0] / phi, 0.0), 1.0), 0.0
        gamma = e * dt if abs(a * dt) < 1e-9 else e * (phi - 1.0) / a
        F = np.array([[phi, gamma], [0.0, 1.0]])
        k1, k2 = np.linalg.solve(F, acker(F, [[1.0, 0.0]], z))[:, 0]
        return min(max(float(k1), 0.0), 1.0), float(k2)

    def update(self, graph, measured, dt, t=None):
        self.innovation, self.learning = float("nan"), False
        lo, hi = self.valid
        if measured is None or dt <= 0 or self.output not in graph.signals:
            return
        if (lo is not None and measured < lo) or (hi is not None and measured > hi):
            return
        blk = graph.blocks[self.block]
        self.innovation = measured - graph.signals[self.output]
        a, e = self.linearize(graph)
        self.sensitivity = e
        beta = 1.0 if self.filter_s <= 0 or self.mean_innovation is None else 1.0 - math.exp(-dt / self.filter_s)
        self.mean_innovation = self.innovation if self.mean_innovation is None else self.mean_innovation + beta * (self.innovation - self.mean_innovation)
        self.mean_sensitivity = e if self.mean_sensitivity is None else self.mean_sensitivity + beta * (e - self.mean_sensitivity)
        e_mean = self.mean_sensitivity
        floor = max(self.min_sensitivity, 1e-12)
        observable = abs(e) >= floor and abs(e_mean) >= floor
        if not observable and t is not None:
            self.t_change = t
        settled = t is None or self.t_change is None or t - self.t_change >= self.settle_s
        learn = settled and observable and not self.hold
        k1 = self.gains(a, e, dt, learn=False)[0]
        if learn:
            k1, k2 = self.gains(a, e_mean, dt)
        blk.state[self.state] += k1 * self.innovation
        if learn:
            theta = blk.params[self.param] + k2 * self.mean_innovation
            blk.params[self.param] = min(max(theta, self.bounds[0] * self.nominal), self.bounds[1] * self.nominal)
            self.learning = True

    def report(self):
        return {"innovation": self.innovation, "learning": self.learning, "sensitivity": self.sensitivity}

    def describe(self):
        return {**super().describe(), "block": self.block, "state": self.state, "param": self.param,
                "corrects": f"{self.block}.{self.state}", "learns": f"{self.block}.{self.param}", "poles": list(self.poles)}
