"""The names the code editors offer after an @ (apps/scripts/twin_symbols.py) and the preset blocks that use them."""
import ast
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "apps", "scripts", "twin_symbols.py")
BLOCKS_JS = os.path.join(ROOT, "apps", "gui", "src", "codeRefs.js")


def symbols(file):
    run = subprocess.run([sys.executable, SCRIPT], input=json.dumps({"file": file}), capture_output=True, text=True,
                         encoding="utf-8", cwd=ROOT, timeout=120)
    result = json.loads(run.stdout.strip().split("\n")[-1])
    assert result["ok"], result
    return {s["ref"]: s for s in result["symbols"]}


@pytest.fixture(scope="module")
def charts():
    return symbols("charts")


@pytest.fixture(scope="module")
def graph():
    return symbols("graph")


def test_chart_symbols_are_the_contract_columns_and_the_twins_columns(charts):
    assert charts["physical.measured_temperature"]["insert"] == '"temperature_filtered_C"'
    assert ast.literal_eval(charts["physical.temperature_setpoint"]["insert"]) == ("target_temperature_C", "temperature_setpoint")
    assert ast.literal_eval(charts["physical.heater_pwm_open"]["insert"]) == ("heater_open_loop_pwm_pct", "heater_duty_pct")
    assert charts["physical.measured_diameter"]["insert"] == '"diameter_mm"'
    assert charts["physical.ig_diameter"]["insert"] == '"ig_mm_mean_window"'
    assert charts["twin.measured_temperature"]["insert"] == '"temperature_filtered_C_twin"'
    assert charts["sync.fiber_diameter"]["insert"] == '"fiber_diameter_mm_sync"'
    assert charts["sync.heater_K2"]["insert"] == '"heater_K2_sync"'
    assert charts["sync.innovation_heater"]["insert"] == '"innovation_temperature_C"'
    assert charts["twin.flow_rate"]["insert"] == '"flow_rate_mm3_s_twin"'
    assert "twin.heater.K2" not in charts
    for symbol in charts.values():
        value = ast.literal_eval(symbol["insert"])
        assert isinstance(value, str) or (isinstance(value, tuple) and all(isinstance(v, str) for v in value)), symbol
        assert set(symbol["files"]) == {"charts", "charts_app"}


def test_graph_symbols_are_blocks_states_parameters_and_signals(graph):
    assert graph["twin.heater"]["insert"] == '"heater"'
    assert graph["twin.heater.T"] == {"ref": "twin.heater.T", "insert": '"heater.T"', "about": "state", "files": ["graph"]}
    assert graph["twin.heater.K2"]["about"] == "parameter"
    assert graph["signal.measured_temperature"]["about"] == "output of thermistor"
    assert graph["signal.feed_rpm"]["about"] == "input of the graph"
    assert "physical.measured_temperature" not in graph


def blocks_js():
    text = open(BLOCKS_JS, encoding="utf-8").read()
    found = {}
    for file, body in re.findall(r"\n  (\w+): \[(.*?)\n  \],", text, re.S):
        found[file] = re.findall(r"code: `(.*?)`", body, re.S)
    assert set(found) == {"charts", "charts_app", "graph"}
    return found


@pytest.mark.parametrize("file", ["charts", "charts_app", "graph"])
def test_every_preset_block_resolves_on_the_fred_and_is_python(file, charts, graph):
    names = graph if file == "graph" else charts
    for code in blocks_js()[file]:
        refs = re.findall(r"@([\w.]+)", code)
        assert refs, code
        missing = [ref for ref in refs if ref not in names]
        assert not missing, missing
        resolved = re.sub(r"@([\w.]+)", lambda m: names[m.group(1)]["insert"], code)
        compile(resolved, f"{file} block", "exec")
