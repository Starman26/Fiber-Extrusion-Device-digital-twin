"""Dashboard of the Digital Twin panel of your project ({{name}}, machine {{machine}}): the charts, declared in code.

This file is the skeleton of the panel: its views and its rows (sections), with no charts yet. The panel shows the
rows with a "Charts code" button; press it to edit this file, add a Chart, save, and the panel redraws.

    Views    Twin                the twin running alone, or what it predicts next to the machine
             Physical Device     what the machine measures (shadow twin, dtm shadow)
             Compare             both on the same axes
    Rows     Temperature Analysis, Actuator Analysis, Extrusion Analysis   (rename, remove or add with add_section)

A chart is traces (columns of the run rows) against time:

    dashboard.add_chart(Chart("Temperature", "°C", unit_right="heater duty %", traces=[
        Trace("measured", ("temperature_filtered_C", "measured_temperature"), INK, views=("real", "compare"), alone=("twin", "compare")),
        Trace("twin", "temperature_filtered_C_twin", TWIN, views=("twin", "compare")),
        Trace("setpoint", ("target_temperature_C", "temperature_setpoint"), RED, style="dashed"),
        Trace("heater duty", ("heater_duty_pct", "heater_duty"), GREEN, axis="right", views=("real",), alone=("twin",)),
    ]), section="Temperature Analysis")

views: where the trace is shown with a machine attached; alone: where, when the twin runs by itself.
Columns: twin/columns.py (a run of the twin), twin/contract.json (a session of the machine; the shadow twin adds
<column>_twin for the free twin and <column>_sync for the synced one). Trace options: axis, style ("line", "dashed",
"points"), above, hold, merge, smooth, only_with, unless, role. Chart options: unit_right, replace, companion.
The App panel (saved sessions) has its own file: twin/charts/app_panel.py.
"""
from digital_twin_modeler import Chart, Dashboard, Trace

from twin.charts.palette import AMBER, BLUE, CYAN, GREEN, GREY, INK, MAGENTA, PURPLE, RED, TWIN  # noqa: F401

VIEWS = (("twin", "Twin"), ("real", "Physical Device"), ("compare", "Compare"))
SECTIONS = ("Temperature Analysis", "Actuator Analysis", "Extrusion Analysis")


def build_dashboard(machine="{{machine}}") -> Dashboard:
    """Dashboard of the Digital Twin panel: the views and rows above, and the charts you add below."""
    dashboard = Dashboard(f"{{name}} ({machine})")
    for view, label in VIEWS:
        dashboard.add_view(view, label)
    for title in SECTIONS:
        dashboard.add_section(title)

    # Your charts go here: dashboard.add_chart(Chart(...), section="Temperature Analysis")

    return dashboard
