"""Observer: corrects a compiled twin from a measurement of the real system."""

__all__ = ["Observer"]


class Observer:
    """output: twin signal the measurement is compared with (key in CompiledGraph.correct measurements).

    needs: actuator signal of the twin that must be driven by the real system's own command for the slow part to mean
    anything (e.g. a heater gain is only identifiable while the twin heater runs on the real duty); None: no such need.
    Whoever feeds the twin real data (a shadow twin) reads it to decide when to hold the observer.
    hold: freeze the slow (parameter) part, e.g. during a known fault. changed(t): an input changed at t.
    """
    output: str = ""
    needs: str | None = None
    hold: bool = False
    t_change = None

    def bind(self, graph) -> None:
        """Called once when the graph is compiled; raise if the observer does not fit the graph."""

    def changed(self, t: float) -> None:
        self.t_change = t

    def update(self, graph, measured, dt: float, t: float | None = None) -> None:
        raise NotImplementedError

    def report(self) -> dict:
        return {}

    def describe(self) -> dict:
        """What the observer does, for dtm check and dtm studio: output, needs, and what it corrects and learns."""
        out = {"output": self.output}
        if self.needs:
            out["needs"] = self.needs
        return out
