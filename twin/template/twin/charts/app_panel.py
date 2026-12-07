"""Dashboards of the App panel of your project ({{name}}): what is drawn when a saved session is opened.

Two dashboards, both skeletons with no charts yet; the panel shows their rows with a "Charts code" button that edits
this file.

    playback   build_playback_dashboard   the session: views Physical Device, Twin, Compare
               rows Fiber Quality, Temperature Analysis, Control Effort
    reaction   build_reaction_dashboard   sessions with a fault column: one row, Failure Reaction; the reaction
               table compares, per chart, the trace with role "physical" and the one with role "twin"

A chart is traces (columns of the session CSV) against time:

    dashboard.add_chart(Chart("Diameter", "mm", traces=[
        Trace("camera", "diameter_mm", INK, views=("real", "compare"), hold=True),
        Trace("twin (synced)", "fiber_diameter_mm_sync", TWIN, views=("twin", "compare")),
        Trace("setpoint", "target_diameter_mm", RED, style="dashed"),
    ]), section="Fiber Quality")

Columns: twin/contract.json (the session; <column>_twin and <column>_sync when it was recorded with the twin).
A chart with companion="heatmap" gets the temperature heat map drawn next to it. The Digital Twin panel has its own
file: twin/charts/twin_panel.py.
"""
from digital_twin_modeler import Chart, Dashboard, Trace

from twin.charts.palette import AMBER, BLUE, CYAN, GREEN, GREY, INK, MAGENTA, PURPLE, RED, TWIN  # noqa: F401

PLAYBACK_VIEWS = (("real", "Physical Device"), ("twin", "Twin"), ("compare", "Compare"))
PLAYBACK_SECTIONS = ("Fiber Quality", "Temperature Analysis", "Control Effort")


def build_playback_dashboard(machine="{{machine}}") -> Dashboard:
    """Dashboard of a saved session: the views and rows above, and the charts you add below."""
    dashboard = Dashboard(f"{{name}} session ({machine})")
    for view, label in PLAYBACK_VIEWS:
        dashboard.add_view(view, label)
    for title in PLAYBACK_SECTIONS:
        dashboard.add_section(title)

    # Your charts go here: dashboard.add_chart(Chart(...), section="Fiber Quality")

    return dashboard


def build_reaction_dashboard(machine="{{machine}}") -> Dashboard:
    """Failure Reaction of a session with faults: give each chart a trace with role="physical" and one with role="twin"."""
    dashboard = Dashboard(f"{{name}} failure reaction ({machine})").add_view("reaction", "Failure Reaction")
    dashboard.add_section("Failure Reaction")

    # Your charts go here: dashboard.add_chart(Chart(...))

    return dashboard
