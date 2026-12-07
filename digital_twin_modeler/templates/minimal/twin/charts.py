"""{{name}} dashboards: the charts of the twin, declared in one place.

    twin
        Temperature   temperature, measured temperature, setpoint | duty on the right axis

A Trace reads one signal of the run rows (any input or block output of twin/graph.py, or "<signal>_real" when real
data is recorded next to the twin). Add a chart with dashboard.add_chart(Chart(...)), a row with add_section().
"""
from digital_twin_modeler import Chart, Dashboard, Trace

INK, GREY, RED, GREEN, BLUE = "#1a1a1a", "#c9c9cf", "#c8322b", "#0f6e56", "#1f5fbf"


def build_dashboard() -> Dashboard:
    dashboard = Dashboard("{{name}}")
    dashboard.add_view("twin", "Twin").add_view("real", "Physical system").add_view("compare", "Compare")

    dashboard.add_section("Temperature")
    dashboard.add_chart(Chart("Temperature", "°C", unit_right="duty %", traces=[
        Trace("true", "temperature", GREY, views=("twin",)),
        Trace("measured", "measured_temperature", INK, views=("twin", "compare")),
        Trace("real", "measured_temperature_real", BLUE, views=("real", "compare")),
        Trace("setpoint", "setpoint", RED, style="dashed"),
        Trace("duty", "duty", GREEN, axis="right", views=("twin",)),
    ]))
    return dashboard


def build_dashboards() -> dict:
    """Every dashboard by name."""
    return {"twin": build_dashboard()}
