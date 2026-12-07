"""Dashboard of the Digital Twin panel (live twin, alone or next to a FrED).

    Temperature Analysis   Temperature          (heat map in the Twin and Physical Device views, lines in Compare)
    Actuator Analysis      Diameter, DC Spooling Motor
    Extrusion Analysis     Extrusion and fan

Add a chart with dashboard.add_chart(Chart(...)), a line with Trace(...) inside a chart, a row with add_section().
Columns are the ones of the run rows: the device CSV (apps/device/data_retrieval.py), the twin alone
(apps/scripts/simulate_json.py TWIN_COLUMNS) and the shadow twin (<column>_twin free, <column>_sync synced, twin/sync.py).
views: what is shown with a FrED attached; alone: what is shown when the twin runs with no machine.
The App panel has its own file: twin/charts/app_panel.py.
"""
from digital_twin_modeler import Chart, Dashboard, Trace

from twin.charts.palette import AMBER, BLUE, CYAN, GREEN, GREY, INK, MAGENTA, PURPLE, RED, TWIN

VIEWS = (("twin", "Twin"), ("real", "Physical Device"), ("compare", "Compare"))
MEASURED = dict(views=("real", "compare"), alone=("twin", "compare"))
DUTY = dict(axis="right", views=("real",), alone=("twin",))
ON_TARGET_MM = 0.05


def temperature() -> Chart:
    return Chart("Temperature", "°C", unit_right="heater duty %", replace={"twin": "heatmap", "real": "heatmap"}, traces=[
        Trace("raw", ("temperature_raw_C", "temperature_raw"), GREY, views=("real",)),
        Trace("hot-end (true)", "hot_end_temperature_C", GREY, views=("real",)),
        Trace("T filtered", ("temperature_filtered_C", "measured_temperature"), INK, **MEASURED),
        Trace("twin", "temperature_filtered_C_twin", TWIN, views=("twin", "compare"), alone=("twin",)),
        Trace("setpoint", ("target_temperature_C", "temperature_setpoint"), RED, style="dashed"),
        Trace("heater duty", ("heater_duty_pct", "heater_duty"), GREEN, **DUTY),
        Trace("twin duty", "heater_duty_pct_twin", GREEN, axis="right", views=("twin",)),
    ])


def diameter() -> Chart:
    camera = ("diameter_mm", "measured_diameter")
    target = ("target_diameter_mm", "diameter_setpoint")
    return Chart("Diameter", "mm", traces=[
        Trace("fiber (true)", "fiber_diameter_mm", GREY, views=("real",)),
        Trace("camera", camera, INK, views=("real", "compare"), above=0.05),
        Trace("IG-028 (extra)", "ig_mm_mean_window", CYAN, style="dashed", views=("real", "compare"), above=0.1),
        Trace("twin (inputs only)", "fiber_diameter_mm_twin", AMBER, views=("twin",), alone=("twin", "compare")),
        Trace("twin (synced to camera)", "fiber_diameter_mm_sync", TWIN, views=("twin", "compare")),
        Trace("camera samples", camera, BLUE, style="points", views=("real",), fresh="n_diameter",
              near=(target, ON_TARGET_MM)),
        Trace("target", target, RED, style="dashed"),
    ])


def spooler() -> Chart:
    return Chart("DC Spooling Motor", "rpm", unit_right="motor duty %", traces=[
        Trace("spooler rpm", ("spooler_rpm", "measured_rpm"), BLUE, **MEASURED),
        Trace("twin", "spooler_rpm_twin", TWIN, views=("twin", "compare")),
        Trace("open loop rpm", "spooler_rpm_open_loop", PURPLE, views=("real",)),
        Trace("setpoint", ("motor_setpoint_rpm", "rpm_setpoint"), RED, style="dashed"),
        Trace("duty", ("spooler_duty_pct", "motor_duty"), GREEN, **DUTY),
    ])


def extrusion() -> Chart:
    return Chart("Extrusion and fan", "rpm", unit_right="fan duty %", traces=[
        Trace("extrusion rpm", ("extrusion_motor_rpm", "feed_rpm"), MAGENTA),
        Trace("fan", ("fan_duty_pct", "fan_duty"), CYAN, axis="right"),
    ])


def build_dashboard(machine="mit") -> Dashboard:
    """Dashboard of the Digital Twin panel for a machine ("mit", "v3", "fred3")."""
    dashboard = Dashboard(f"FrED ({machine})")
    for view, label in VIEWS:
        dashboard.add_view(view, label)

    dashboard.add_section("Temperature Analysis")
    dashboard.add_chart(temperature())

    dashboard.add_section("Actuator Analysis")
    dashboard.add_chart(diameter())
    dashboard.add_chart(spooler())

    dashboard.add_section("Extrusion Analysis")
    dashboard.add_chart(extrusion())

    return dashboard
