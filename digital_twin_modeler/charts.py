"""Dashboards: the charts of a twin panel declared in code, the same way TwinGraph declares the twin.

    dashboard = Dashboard("FrED")
    dashboard.add_view("twin", "Twin").add_view("real", "Physical Device").add_view("compare", "Compare")
    dashboard.add_section("Actuators")
    dashboard.add_chart(Chart("Motor", "rpm", unit_right="duty %", traces=[
        Trace("rpm", "spooler_rpm", "#1f5fbf", views=("real", "compare"), alone=("twin", "compare")),
        Trace("twin", "spooler_rpm_twin", "#7b3fa0", views=("twin", "compare")),
        Trace("setpoint", "motor_setpoint_rpm", "#c8322b", style="dashed"),
        Trace("duty", "spooler_duty_pct", "#0f6e56", axis="right", views=("real",), alone=("twin",)),
    ]))
    spec = dashboard.compile()        # checked, JSON-ready dict for any front end

A trace reads one column of the run rows (the first of its aliases that exists) against time. A chart is drawn only
with the traces whose column is in the data, and left out when none is. The dashboard does not draw: the panel does.
"""
import re

__all__ = ["Chart", "ChartError", "Dashboard", "Trace"]

STYLES = ("line", "dashed", "points")
AXES = ("left", "right")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
VERSION = 1


class ChartError(ValueError):
    """A dashboard that cannot be drawn as declared."""


def _names(value):
    return (value,) if isinstance(value, str) else tuple(value)


class Trace:
    """One series of a chart.

    source: column of the run rows, or aliases in order of preference.
    views: dashboard views that show it while a physical system is attached (None: all).
    alone: views that show it when the twin runs alone, with no physical system (None: same as views).
    axis "left" | "right" (the chart needs unit_right). style "line" | "dashed" | "points".
    above: values at or below it are gaps (a sensor reading nothing).
    fresh: counter column; with style "points" only the samples where it changes are drawn (None: where the value changes).
    near: (target column or aliases, tolerance): the panel can keep only the points within tolerance of the target.
    merge: with several aliases, take row by row the first one that has a value (default: the first column with data).
    hold: gaps repeat the last value. smooth: centered moving mean over this many seconds.
    Values are prepared in this order: merge, hold, above, smooth.
    only_with / unless: column (or aliases) that must / must not have data for the trace to be drawn.
    role: free tag for panels that compute with the trace (e.g. "physical" and "twin" in a reaction table).
    """

    def __init__(self, label, source, color, views=None, alone=None, axis="left", style="line", above=None, fresh=None,
                 near=None, merge=False, hold=False, smooth=None, only_with=None, unless=None, role=None):
        self.label, self.source, self.color = label, _names(source), color
        self.views = None if views is None else tuple(views)
        self.alone = None if alone is None else tuple(alone)
        self.axis, self.style, self.above, self.fresh = axis, style, above, fresh
        self.near = None if near is None else (_names(near[0]), float(near[1]))
        self.merge, self.hold, self.smooth, self.role = bool(merge), bool(hold), smooth, role
        self.only_with = None if only_with is None else _names(only_with)
        self.unless = None if unless is None else _names(unless)

    def to_dict(self, views) -> dict:
        shown = views if self.views is None else self.views
        out = {"label": self.label, "source": list(self.source), "color": self.color, "axis": self.axis,
               "style": self.style, "views": list(shown), "alone": list(shown if self.alone is None else self.alone)}
        if self.above is not None:
            out["above"] = float(self.above)
        if self.fresh is not None:
            out["fresh"] = self.fresh
        if self.near is not None:
            out["near"] = {"source": list(self.near[0]), "tolerance": self.near[1]}
        for key in ("merge", "hold"):
            if getattr(self, key):
                out[key] = True
        if self.smooth is not None:
            out["smooth"] = float(self.smooth)
        for key in ("only_with", "unless"):
            if getattr(self, key) is not None:
                out[key] = list(getattr(self, key))
        if self.role is not None:
            out["role"] = self.role
        return out


class Chart:
    """Traces against time on one plot. unit: left axis, unit_right: right axis.
    replace: {view: name} views where the panel shows one of its own plots (e.g. a heat map) instead of the lines.
    companion: name of a plot of the panel drawn next to the chart (e.g. "heatmap")."""

    def __init__(self, title, unit, traces=(), unit_right="", replace=None, companion=""):
        self.title, self.unit, self.unit_right = title, unit, unit_right
        self.traces = list(traces)
        self.replace = dict(replace or {})
        self.companion = companion

    def add_trace(self, trace) -> "Chart":
        self.traces.append(trace)
        return self

    def remove_trace(self, label) -> "Chart":
        if label not in [trace.label for trace in self.traces]:
            raise KeyError(f"chart {self.title!r} has no trace {label!r}")
        self.traces = [trace for trace in self.traces if trace.label != label]
        return self

    def to_dict(self, views) -> dict:
        return {"title": self.title, "unit": self.unit, "unit_right": self.unit_right, "replace": dict(self.replace),
                "companion": self.companion, "traces": [trace.to_dict(views) for trace in self.traces]}


class Dashboard:
    """Views (which traces are shown together), sections (rows of the panel) and their charts, in order."""

    def __init__(self, name="dashboard"):
        self.name = name
        self.views = {}
        self.sections = []
        self.heights = {}

    def add_view(self, view, label=None) -> "Dashboard":
        self.views[view] = label or view
        return self

    def add_section(self, title, height=1.0) -> "Dashboard":
        """height: share of the panel next to the other open sections (2 = twice as tall as a section with 1)."""
        if title in [section for section, _ in self.sections]:
            raise ChartError(f"section {title!r} is declared twice")
        if isinstance(height, bool) or not isinstance(height, (int, float)) or not height > 0:
            raise ChartError(f"section {title!r}: height must be a positive number, got {height!r}")
        self.sections.append((title, []))
        self.heights[title] = float(height)
        return self

    def add_chart(self, chart, section=None) -> "Dashboard":
        """Appends to the named section (default: the last one declared)."""
        if not self.sections:
            raise ChartError("add_section() before add_chart()")
        if chart.title in [c.title for c in self.charts]:
            raise ChartError(f"chart {chart.title!r} is declared twice")
        self._section(section)[1].append(chart)
        return self

    def remove_chart(self, title) -> "Dashboard":
        self.chart(title)
        for _, charts in self.sections:
            charts[:] = [chart for chart in charts if chart.title != title]
        return self

    def remove_section(self, title) -> "Dashboard":
        self._section(title)
        self.sections = [(section, charts) for section, charts in self.sections if section != title]
        self.heights.pop(title, None)
        return self

    def _section(self, title):
        if title is None:
            return self.sections[-1]
        for section in self.sections:
            if section[0] == title:
                return section
        raise KeyError(f"no section {title!r}")

    @property
    def charts(self) -> list:
        return [chart for _, charts in self.sections for chart in charts]

    def chart(self, title) -> Chart:
        for chart in self.charts:
            if chart.title == title:
                return chart
        raise KeyError(f"no chart {title!r}")

    def sources(self) -> set:
        """Every column the dashboard can read."""
        out = set()
        for chart in self.charts:
            for trace in chart.traces:
                out.update(trace.source)
                out.update(trace.near[0] if trace.near else ())
                out.update((trace.fresh,) if trace.fresh else ())
                out.update(trace.only_with or ())
                out.update(trace.unless or ())
        return out

    def check(self):
        if not self.views:
            raise ChartError("the dashboard has no views: add_view()")
        for chart in self.charts:
            where = f"chart {chart.title!r}"
            if not chart.traces:
                raise ChartError(f"{where} has no traces")
            shown = [(trace.label, view) for trace in chart.traces for view in (trace.views or self.views)]
            if len(set(shown)) != len(shown):
                raise ChartError(f"{where} has two traces with the same label in one view")
            for view in chart.replace:
                if view not in self.views:
                    raise ChartError(f"{where} replaces the unknown view {view!r}")
            for trace in chart.traces:
                what = f"{where}, trace {trace.label!r}"
                if not trace.source or not all(isinstance(name, str) and name for name in trace.source):
                    raise ChartError(f"{what}: source must be a column name or a tuple of names")
                if not isinstance(trace.color, str) or not COLOR.match(trace.color):
                    raise ChartError(f"{what}: color must look like #1f5fbf, got {trace.color!r}")
                if trace.style not in STYLES:
                    raise ChartError(f"{what}: style must be one of {STYLES}, got {trace.style!r}")
                if trace.axis not in AXES:
                    raise ChartError(f"{what}: axis must be one of {AXES}, got {trace.axis!r}")
                if trace.smooth is not None and not float(trace.smooth) > 0:
                    raise ChartError(f"{what}: smooth must be a positive number of seconds")
                if trace.axis == "right" and not chart.unit_right:
                    raise ChartError(f"{what}: uses the right axis but the chart has no unit_right")
                for view in (trace.views or ()) + (trace.alone or ()):
                    if view not in self.views:
                        raise ChartError(f"{what}: unknown view {view!r} (views: {', '.join(self.views)})")

    def compile(self) -> dict:
        """Checked dashboard as a JSON-ready dict: {version, name, views, sections: [{title, height, charts: [...]}]}."""
        self.check()
        views = tuple(self.views)
        return {"version": VERSION, "name": self.name,
                "views": [{"id": view, "label": label} for view, label in self.views.items()],
                "sections": [{"title": title, "height": self.heights.get(title, 1.0),
                              "charts": [chart.to_dict(views) for chart in charts]}
                             for title, charts in self.sections]}
