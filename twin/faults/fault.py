"""A fault moves one health parameter of one block from its nominal value toward a target value."""
from dataclasses import dataclass, field

from twin.faults.degradation import saxena_wear


@dataclass
class Fault:
    block: str
    param: str
    t_start: float
    value: float
    mode: str = "step"
    duration: float = 60.0
    a: float = 0.003
    b: float = 1.6
    d0: float = 0.0
    _nominal: float | None = field(default=None, repr=False)

    def fraction(self, tau: float) -> float:
        if self.mode == "step":
            return 1.0
        if self.mode == "ramp":
            return min(tau / self.duration, 1.0)
        if self.mode == "saxena":
            return min(max(saxena_wear(tau / 60.0, self.a, self.b, self.d0), 0.0), 1.0)
        raise ValueError(f"unknown fault mode '{self.mode}'")

    def apply(self, blocks: dict, t: float) -> None:
        if t < self.t_start:
            return
        health = blocks[self.block].health
        if self._nominal is None:
            self._nominal = health[self.param]
        health[self.param] = self._nominal + (self.value - self._nominal) * self.fraction(t - self.t_start)
