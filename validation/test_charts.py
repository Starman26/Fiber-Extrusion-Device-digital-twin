"""digital_twin_modeler.charts and twin/charts: the dashboards of the app declared in code."""
import json

import pytest

from apps.scripts import twin_charts
from digital_twin_modeler import Chart, ChartError, Dashboard, Trace
from twin.charts import build_dashboard, build_dashboards


def demo():
    dashboard = Dashboard("demo").add_view("twin", "Twin").add_view("real", "Machine")
    dashboard.add_section("Motor")
    dashboard.add_chart(Chart("Speed", "rpm", unit_right="duty %", traces=[
        Trace("rpm", ("spooler_rpm", "measured_rpm"), "#1f5fbf", views=("real",), alone=("twin",)),
        Trace("duty", "spooler_duty_pct", "#0f6e56", axis="right"),
    ]))
    return dashboard


def test_compile_gives_a_json_ready_spec():
    spec = demo().compile()
    assert json.loads(json.dumps(spec)) == spec
    assert spec["views"] == [{"id": "twin", "label": "Twin"}, {"id": "real", "label": "Machine"}]
    chart = spec["sections"][0]["charts"][0]
    assert (chart["title"], chart["unit"], chart["unit_right"]) == ("Speed", "rpm", "duty %")
    rpm, duty = chart["traces"]
    assert rpm["source"] == ["spooler_rpm", "measured_rpm"] and rpm["views"] == ["real"] and rpm["alone"] == ["twin"]
    assert duty["views"] == duty["alone"] == ["twin", "real"] and duty["axis"] == "right"      # default: every view


def test_charts_and_traces_are_added_and_removed():
    dashboard = demo()
    dashboard.add_section("Heater").add_chart(Chart("Temperature", "C", traces=[Trace("T", "temperature_filtered_C", "#1a1a1a")]))
    dashboard.add_chart(Chart("Gain", "-", traces=[Trace("K", "motor_K_sync", "#7b3fa0")]), section="Motor")
    assert [(title, [c.title for c in charts]) for title, charts in dashboard.sections] == [
        ("Motor", ["Speed", "Gain"]), ("Heater", ["Temperature"])]
    dashboard.chart("Speed").remove_trace("duty").add_trace(Trace("setpoint", "motor_setpoint_rpm", "#c8322b", style="dashed"))
    dashboard.remove_chart("Gain").remove_section("Heater")
    spec = dashboard.compile()
    assert [t["label"] for t in spec["sections"][0]["charts"][0]["traces"]] == ["rpm", "setpoint"]
    assert len(spec["sections"]) == 1
    assert dashboard.sources() == {"spooler_rpm", "measured_rpm", "motor_setpoint_rpm"}
    with pytest.raises(KeyError):
        dashboard.remove_chart("Gain")


@pytest.mark.parametrize("trace, message", [
    (Trace("x", "col", "blue"), "color"),
    (Trace("x", "col", "#1f5fbf", style="dotted"), "style"),
    (Trace("x", "col", "#1f5fbf", axis="top"), "axis"),
    (Trace("x", "col", "#1f5fbf", views=("replay",)), "unknown view"),
    (Trace("x", (), "#1f5fbf"), "source"),
])
def test_compile_rejects_a_trace_that_cannot_be_drawn(trace, message):
    dashboard = Dashboard().add_view("twin").add_section("s").add_chart(Chart("c", "u", traces=[trace]))
    with pytest.raises(ChartError, match=message):
        dashboard.compile()


def test_compile_rejects_bad_dashboards():
    with pytest.raises(ChartError, match="add_section"):
        Dashboard().add_chart(Chart("c", "u"))
    with pytest.raises(ChartError, match="no views"):
        Dashboard().add_section("s").compile()
    with pytest.raises(ChartError, match="no traces"):
        Dashboard().add_view("twin").add_section("s").add_chart(Chart("c", "u")).compile()
    with pytest.raises(ChartError, match="twice"):
        demo().add_chart(Chart("Speed", "rpm"))
    with pytest.raises(ChartError, match="unit_right"):
        Dashboard().add_view("twin").add_section("s").add_chart(
            Chart("c", "u", traces=[Trace("x", "col", "#1f5fbf", axis="right")])).compile()


@pytest.mark.parametrize("machine", ["mit", "v3", "fred3"])
def test_fred_dashboard_compiles_for_every_machine(machine):
    spec = build_dashboard(machine).compile()
    assert [s["title"] for s in spec["sections"]] == ["Temperature Analysis", "Actuator Analysis", "Extrusion Analysis"]
    titles = [c["title"] for s in spec["sections"] for c in s["charts"]]
    assert titles == ["Temperature", "Diameter", "DC Spooling Motor", "Extrusion and fan"]
    temperature = spec["sections"][0]["charts"][0]
    assert temperature["replace"] == {"twin": "heatmap", "real": "heatmap"}
    samples = next(t for t in spec["sections"][1]["charts"][0]["traces"] if t["style"] == "points")
    assert samples["fresh"] == "n_diameter" and samples["near"]["tolerance"] == 0.05


def test_trace_options_reach_the_spec():
    trace = Trace("x", ("a", "b"), "#1f5fbf", merge=True, hold=True, smooth=5, above=0.1, only_with="c", unless=("d", "e"),
                  role="physical")
    spec = Dashboard().add_view("v").add_section("s").add_chart(Chart("c", "u", traces=[trace], companion="heatmap")).compile()
    chart = spec["sections"][0]["charts"][0]
    assert chart["companion"] == "heatmap"
    assert {k: chart["traces"][0][k] for k in ("merge", "hold", "smooth", "above", "only_with", "unless", "role")} == {
        "merge": True, "hold": True, "smooth": 5.0, "above": 0.1, "only_with": ["c"], "unless": ["d", "e"], "role": "physical"}
    plain = Trace("x", "a", "#1f5fbf").to_dict(("v",))
    assert not {"merge", "hold", "smooth", "only_with", "unless", "role"} & set(plain)
    with pytest.raises(ChartError, match="smooth"):
        Dashboard().add_view("v").add_section("s").add_chart(
            Chart("c", "u", traces=[Trace("x", "a", "#1f5fbf", smooth=0)])).compile()
    with pytest.raises(ChartError, match="same label in one view"):
        Dashboard().add_view("v").add_view("w").add_section("s").add_chart(Chart("c", "u", traces=[
            Trace("x", "a", "#1f5fbf", views=("v",)), Trace("x", "b", "#1f5fbf")])).compile()


@pytest.mark.parametrize("machine", ["mit", "v3", "fred3"])
def test_every_app_dashboard_compiles(machine):
    specs = {name: board.compile() for name, board in build_dashboards(machine).items()}
    titles = {name: [c["title"] for s in spec["sections"] for c in s["charts"]] for name, spec in specs.items()}
    assert titles == {"twin": ["Temperature", "Diameter", "DC Spooling Motor", "Extrusion and fan"],
                      "playback": ["Diameter", "Temperature", "Duty cycles", "Speeds"],
                      "reaction": ["Heater duty", "Temperature reading", "Spool duty", "Spool rpm (measured)", "Diameter"]}
    assert specs["playback"]["sections"][1]["charts"][0]["companion"] == "heatmap"
    for chart in specs["reaction"]["sections"][0]["charts"]:
        roles = [t.get("role") for t in chart["traces"]]
        assert "physical" in roles and "twin" in roles          # what the reaction table compares


def test_the_fallback_bundled_with_the_gui_matches_twin_charts():
    """apps/gui/src/defaultCharts.json is what the panel draws when the app cannot ask Python.
    Out of date: python apps/scripts/twin_charts.py --write-default"""
    with open(twin_charts.DEFAULT_FILE, encoding="utf-8") as fh:
        assert fh.read() == twin_charts.default_text()
