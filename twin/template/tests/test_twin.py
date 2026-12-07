"""python -m pytest      (from the project folder; about a minute)"""
import json
import os

import pytest

from twin.charts import build_dashboards
from twin.graph import OBSERVERS, PLANT, build_graph
from twin.run import run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "twin.json"), encoding="utf-8") as fh:
    MACHINE = json.load(fh)["args"]["machine"]


def test_the_graph_is_wired():
    described = build_graph(MACHINE).describe()
    assert [node["name"] for node in described["nodes"]] == ["controller", *PLANT]
    assert [observer["name"] for observer in described["observers"]] == list(OBSERVERS)


@pytest.fixture(scope="module")
def columns():
    return run(machine=MACHINE, t_end=120.0)


def test_the_heater_warms_the_hot_end(columns):
    temperature = columns["temperature_filtered_C"]
    assert temperature[-1] > temperature[0] + 10.0
    assert temperature[-1] < columns["target_temperature_C"][-1] + 10.0


def test_the_spooler_follows_its_setpoint(columns):
    assert abs(columns["spooler_rpm"][-1] - columns["motor_setpoint_rpm"][-1]) < 3.0


def test_the_dashboards_compile_and_their_charts_read_columns_of_the_run(columns):
    """The project starts with the rows of each panel and no charts; every chart you add must read a run column."""
    for name, dashboard in build_dashboards(MACHINE).items():
        spec = dashboard.compile()
        assert spec["views"] and spec["sections"], name
        for chart in dashboard.charts:
            assert any(column in columns for trace in chart.traces for column in trace.source), (name, chart.title)


def test_the_shadow_twin_follows_a_session(tmp_path, capsys):
    """dtm shadow --replay: the twin runs on the rows of a session CSV (twin/contract.json columns)."""
    import csv

    from twin.contract import CONTRACT
    from twin.shadow import main

    path = tmp_path / "session.csv"
    names = ["t_s", "device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled", "dc_motor_close_loop_enabled",
             "camera_feedback_enabled", "target_temperature_C", "motor_setpoint_rpm", "target_diameter_mm", "extrusion_motor_rpm",
             "fan_duty_pct", "temperature_filtered_C", "spooler_rpm", "diameter_mm"]
    assert CONTRACT.missing(names) == {"follow": ["heater_duty_pct", "spooler_duty_pct"]}    # duties only matter with follow
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=names)
        writer.writeheader()
        for i in range(200):
            writer.writerow({"t_s": i / 10, "device_started": 1, "heater_open_loop_enabled": 0, "dc_motor_open_loop_enabled": 0,
                             "dc_motor_close_loop_enabled": 1, "camera_feedback_enabled": 0, "target_temperature_C": 95,
                             "motor_setpoint_rpm": 30, "target_diameter_mm": 0.35, "extrusion_motor_rpm": 0.2, "fan_duty_pct": 30,
                             "temperature_filtered_C": 90,
                             "spooler_rpm": 30, "diameter_mm": 0.4 if i > 50 else 0})
    assert main(["--replay", str(path), "--speed", "0", "--no-stdin", "--follow", "off", "--save", str(tmp_path / "shadow.csv")]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[0]["ok"] and lines[-1] == {"end": True, "rows": 200}
    last = next(line for line in reversed(lines) if "row" in line)["row"]
    assert last["temperature_filtered_C_twin"] > 0 and last["fiber_diameter_mm_sync"] > 0.3
