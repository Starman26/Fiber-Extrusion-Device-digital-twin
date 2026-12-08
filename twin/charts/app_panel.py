"""Dashboards of the App panel (one saved session CSV).

    playback (build_playback_dashboard)
        Temperature Analysis   Temperature          (next to the heat map)
        Actuator Analysis      Diameter, Spooler
        Extrusion Analysis     Extruder, Fan
    reaction (build_reaction_dashboard, sessions with a fault column)
        Failure Reaction       Heater duty, Temperature reading, Spool duty, Spool rpm (measured), Diameter
        The reaction table compares, per chart, the trace with role "physical" and the one with role "twin".

Add a chart with dashboard.add_chart(Chart(...)), a line with Trace(...) inside a chart, a row with add_section().
Columns are the ones of the session CSV (apps/device/data_retrieval.py; <column>_twin and <column>_sync when it was
recorded with the twin). Trace options: hold (gaps repeat the last value), merge (first alias with a value, row by
row), smooth (moving mean, s), only_with / unless (drawn only with / without another column).
The Digital Twin panel has its own file: twin/charts/twin_panel.py, with the same colours and names: measurement in
INK, free twin (inputs only) in TWIN, twin synced to the camera in AMBER dashed, setpoints in RED dashed. Compare puts
each measurement against the free twin only (the synced one copies the camera, so it compares nothing).
"""
from digital_twin_modeler import Chart, Dashboard, Trace

from twin.charts.palette import AMBER, BLUE, CYAN, GREEN, GREY, INK, RED, TWIN

PLAYBACK_VIEWS = (("real", "Physical Device"), ("twin", "Twin"), ("compare", "Compare"))
DEVICE, BOTH = ("real", "compare"), ("twin", "compare")
INDIGO = "#3c3489"


def build_playback_dashboard(machine="mit") -> Dashboard:
    """Dashboard of the App panel: fiber quality first, all duty cycles in one chart."""
    dashboard = Dashboard(f"FrED session ({machine})")
    for view, label in PLAYBACK_VIEWS:
        dashboard.add_view(view, label)

    dashboard.add_section("Fiber Quality")
    dashboard.add_chart(Chart("Diameter", "mm", traces=[
        Trace("camera", "diameter_mm", GREY, views=("real",), hold=True),
        Trace("camera (5 s mean)", "diameter_mm", INK, views=DEVICE, hold=True, smooth=5.0),
        Trace("calibrator", "ig_mm_mean_window", INDIGO, style="dashed", views=("real",)),
        Trace("twin", "fiber_diameter_mm_twin", TWIN, views=BOTH),
        Trace("twin (synced)", "fiber_diameter_mm_sync", AMBER, style="dashed", views=("twin",)),
        Trace("setpoint", ("diameter_setpoint_logged_mm", "target_diameter_mm"), RED, style="dashed", merge=True),
    ]))

    dashboard.add_section("Temperature Analysis")
    dashboard.add_chart(Chart("Temperature", "°C", companion="heatmap", traces=[
        Trace("raw", ("temperature_raw_C", "temperature_raw"), GREY, views=("real",)),
        Trace("filtered", ("temperature_filtered_C", "measured_temperature"), INK, views=DEVICE),
        Trace("twin", "temperature_filtered_C_twin", TWIN, views=BOTH),
        Trace("setpoint", ("temperature_setpoint_logged_C", "temperature_setpoint", "target_temperature_C"), RED, style="dashed"),
    ]))

    dashboard.add_section("Control Effort")
    dashboard.add_chart(Chart("Duty cycles", "%", traces=[
        Trace("heater", ("heater_duty_pct", "heater_duty"), RED, views=DEVICE),
        Trace("spooler", "spooler_duty_pct", BLUE, views=DEVICE, hold=True),
        Trace("fan", ("fan_duty_logged_pct", "fan_duty_pct", "fan_duty"), CYAN, views=("real",), hold=True),
        Trace("heater (twin)", "heater_duty_pct_twin", RED, style="dashed", views=BOTH),
        Trace("spooler (twin)", "spooler_duty_pct_twin", BLUE, style="dashed", views=BOTH),
    ]))
    dashboard.add_chart(Chart("Speeds", "rpm", traces=[
        Trace("spooler", "spooler_rpm", INK, views=DEVICE, hold=True),
        Trace("spooler (twin)", "spooler_rpm_twin", TWIN, views=BOTH),
        Trace("spooler setpoint", ("spooler_setpoint_rpm", "motor_setpoint_rpm"), RED, style="dashed", merge=True),
        Trace("extruder", ("extruder_rpm_logged", "extrusion_motor_rpm", "feed_rpm"), GREEN, hold=True),
    ]))
    return dashboard
    
  

SMOOTH_S = 5.0


def build_reaction_dashboard(machine="mit") -> Dashboard:
    """Failure Reaction of the App panel: physical (5 s mean) against the free and the synced twin, one band per fault."""
    def physical(source, label="physical (5 s mean)", **options):
        return Trace(label, source, INK, smooth=SMOOTH_S, role="physical", **options)

    def free(source):
        return Trace("twin", source, TWIN, role="twin")

    dashboard = Dashboard(f"FrED failure reaction ({machine})").add_view("reaction", "Failure Reaction")
    dashboard.add_section("Failure Reaction")
    dashboard.add_chart(Chart("Heater duty", "%", traces=[
        physical(("heater_duty_pct", "heater_duty")), free("heater_duty_pct_twin")]))
    dashboard.add_chart(Chart("Temperature reading", "°C", traces=[
        physical(("temperature_filtered_C", "measured_temperature")), free("temperature_filtered_C_twin"),
        Trace("setpoint", ("temperature_setpoint_logged_C", "temperature_setpoint", "target_temperature_C"), RED, style="dashed")]))
    dashboard.add_chart(Chart("Spool duty", "%", traces=[
        physical("spooler_duty_pct", hold=True), free("spooler_duty_pct_twin")]))
    dashboard.add_chart(Chart("Spool rpm (measured)", "rpm", traces=[
        physical("spooler_rpm", hold=True), free("spooler_rpm_twin"),
        Trace("setpoint", ("spooler_setpoint_rpm", "motor_setpoint_rpm"), RED, style="dashed", merge=True)]))
    dashboard.add_chart(Chart("Diameter", "mm", traces=[
        physical("diameter_mm", label="camera (5 s mean)", hold=True, above=0.05),
        Trace("IG-028 (5 s mean)", "ig_mm_mean_window", CYAN, style="dashed", above=0.1, smooth=SMOOTH_S, role="physical"),
        free("fiber_diameter_mm_twin"),
        Trace("twin (synced)", "fiber_diameter_mm_sync", AMBER, style="dashed")]))
    return dashboard