"""Dashboard of the Digital Twin panel (live twin, alone or next to a FrED).

    Temperature Analysis   Temperature          (heat map in the Twin and Physical Device views, lines elsewhere)
    Actuator Analysis      Diameter, DC Spooling Motor
    Extrusion Analysis     Extrusion and fan

Add a chart with dashboard.add_chart(Chart(...)), a line with Trace(...) inside a chart, a row with add_section().
Columns are the ones of the run rows: the device CSV (apps/device/data_retrieval.py), the twin alone
(apps/scripts/simulate_json.py TWIN_COLUMNS) and the shadow twin (<column>_twin free, <column>_sync synced, twin/sync.py).
views: what is shown with a FrED attached; alone: what is shown when the twin runs with no machine.
Same reading in every view and panel: the measurement in INK, the free twin (inputs only) in TWIN, the twin synced to
the camera in AMBER dashed, setpoints in RED dashed. Compare puts each measurement against the free twin only: the
synced twin follows the camera by construction, so it would overlap the measurement and compare nothing.
The Failure view draws <column>_change (apps/gui/src/chartSpec.js withChanges): the FrED minus its twin, or the twin
alone minus the same run without failures.
The App panel has its own file: twin/charts/app_panel.py.
"""
from digital_twin_modeler import Chart, Dashboard, Trace

from twin.charts.palette import AMBER, BLUE, CYAN, GREEN, GREY, INK, MAGENTA, PURPLE, RED, TWIN

VIEWS = (("twin", "Twin"), ("real", "Physical Device"), ("compare", "Compare"), ("failure", "Failure"))
MEASURED = dict(views=("real", "compare"), alone=("twin", "compare"))
DUTY = dict(axis="right", views=("real",), alone=("twin",))
ALWAYS = ("twin", "real", "compare")
CHANGE = dict(views=("failure",))
ON_TARGET_MM = 0.05


def temperature() -> Chart:
    return Chart("Temperature", "°C", unit_right="heater duty %", replace={"twin": "heatmap", "real": "heatmap"}, traces=[
        Trace("raw", ("temperature_raw_C", "temperature_raw"), GREY, views=("real",)),
        Trace("hot-end (true)", "hot_end_temperature_C", GREY, views=("real",)),
        Trace("filtered", ("temperature_filtered_C", "measured_temperature"), INK, **MEASURED),
        Trace("twin", "temperature_filtered_C_twin", TWIN, views=("twin", "compare"), alone=("twin",)),
        Trace("setpoint", ("target_temperature_C", "temperature_setpoint"), RED, style="dashed", views=ALWAYS),
        Trace("heater duty", ("heater_duty_pct", "heater_duty"), GREEN, **DUTY),
        Trace("twin duty", "heater_duty_pct_twin", GREEN, axis="right", views=("twin",)),
        Trace("temperature difference", "temperature_filtered_C_change", INK, **CHANGE),
        Trace("heater duty difference", "heater_duty_pct_change", GREEN, axis="right", **CHANGE),
    ])


def diameter() -> Chart:
    camera = ("diameter_mm", "measured_diameter")
    target = ("target_diameter_mm", "diameter_setpoint")
    return Chart("Diameter", "mm", traces=[
        Trace("fiber (true)", "fiber_diameter_mm", GREY, views=("real",)),
        Trace("camera", camera, INK, views=("real", "compare"), alone=(), above=0.05),
        Trace("twin camera", camera, INK, views=(), alone=("twin", "compare"), above=0.05),
        Trace("IG-028 (extra)", "ig_mm_mean_window", CYAN, style="dashed", views=("real", "compare"), above=0.1),
        Trace("twin", "fiber_diameter_mm_twin", TWIN, views=("twin", "compare"), alone=("twin", "compare")),
        Trace("twin (synced)", "fiber_diameter_mm_sync", AMBER, style="dashed", views=("twin",)),
        Trace("camera samples", camera, BLUE, style="points", views=("real",), fresh="n_diameter",
              near=(target, ON_TARGET_MM)),
        Trace("target", target, RED, style="dashed", views=ALWAYS),
        Trace("diameter difference", "diameter_mm_change", INK, **CHANGE),
    ])


def spooler() -> Chart:
    return Chart("DC Spooling Motor", "rpm", unit_right="motor duty %", traces=[
        Trace("spooler rpm", ("spooler_rpm", "measured_rpm"), INK, **MEASURED),
        Trace("twin", "spooler_rpm_twin", TWIN, views=("twin", "compare")),
        Trace("open loop rpm", "spooler_rpm_open_loop", PURPLE, views=("real",)),
        Trace("setpoint", ("motor_setpoint_rpm", "rpm_setpoint"), RED, style="dashed", views=ALWAYS),
        Trace("duty", ("spooler_duty_pct", "motor_duty"), GREEN, **DUTY),
        Trace("rpm difference", "spooler_rpm_change", INK, **CHANGE),
        Trace("motor duty difference", "spooler_duty_pct_change", GREEN, axis="right", **CHANGE),
    ])


def extrusion() -> Chart:
    # Inputs the twin and the FrED share: nothing to compare, so not in Compare
    inputs = dict(views=("twin", "real"), alone=("twin",))
    return Chart("Extrusion and fan", "rpm", unit_right="fan duty %", traces=[
        Trace("extrusion rpm", ("extrusion_motor_rpm", "feed_rpm"), MAGENTA, **inputs),
        Trace("fan", ("fan_duty_pct", "fan_duty"), CYAN, axis="right", **inputs),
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
