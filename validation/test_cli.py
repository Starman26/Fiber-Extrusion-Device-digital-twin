"""dtm (digital_twin_modeler/cli.py): a project generated from each template builds, runs and is the code that runs."""
import csv
import json
import os
import sys

import pytest

from digital_twin_modeler import cli


@pytest.fixture
def clean_imports():
    """Each generated project brings its own twin package: forget it, and its folder, after the test."""
    path, modules = list(sys.path), dict(sys.modules)
    for name in [name for name in sys.modules if name == "twin" or name.startswith("twin.")]:
        del sys.modules[name]
    yield
    sys.path[:] = path
    for name in [name for name in sys.modules if name == "twin" or name.startswith("twin.")]:
        del sys.modules[name]
    sys.modules.update({name: module for name, module in modules.items() if name == "twin" or name.startswith("twin.")})


def rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_new_fred_project_is_an_editable_copy_of_the_twin(tmp_path, capsys, clean_imports):
    project = tmp_path / "my-fred"
    assert cli.main(["new", str(project), "--machine", "fred3"]) == 0
    config = json.loads((project / "twin.json").read_text(encoding="utf-8"))
    assert config["name"] == "my-fred" and config["args"] == {"machine": "fred3"}
    for name in (".gitignore", "README.md", "pytest.ini", "tests/test_twin.py", "twin/graph.py", "twin/charts/twin_panel.py",
                 "twin/model_definition.py", "twin/run.py"):
        assert (project / name).is_file(), name
    assert not list(project.rglob("__pycache__"))
    graph = project / "twin" / "graph.py"
    graph.write_text(graph.read_text(encoding="utf-8").replace('TwinGraph(f"FrED ({machine})")', 'TwinGraph("edited")'),
                     encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["check", "--project", str(project)]) == 0
    out = capsys.readouterr().out
    assert "graph 'edited'" in out and "Fred3Controller" in out and "shadow    twin.shadow:main" in out
    assert "dashboard twin: no charts yet (rows Temperature Analysis, Actuator Analysis, Extrusion Analysis" in out
    assert cli.main(["run", "--project", str(project), "--t-end", "5", "--set", "temperature_setpoint=95"]) == 0
    table = rows(project / "outputs" / "run.csv")
    assert len(table) == 50 and float(table[-1]["target_temperature_C"]) == 95.0
    capsys.readouterr()
    assert cli.main(["run", "--project", str(project), "--t-end", "5", "--set", "temperature_setpont=95"]) == 1
    assert "no run argument 'temperature_setpont'; did you mean 'temperature_setpoint'?" in capsys.readouterr().err
    assert float(table[-1]["temperature_filtered_C"]) > float(table[0]["temperature_filtered_C"])


def session_csv(path, rows=300):
    """A short session in the device format (twin/contract.json columns), closed loops, fiber from 10 s."""
    names = ["t_s", "event", "label", "device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled",
             "dc_motor_close_loop_enabled", "camera_feedback_enabled", "target_temperature_C", "temperature_kp", "temperature_ki",
             "temperature_kd", "extrusion_motor_rpm", "fan_duty_pct", "target_diameter_mm", "motor_setpoint_rpm", "motor_kp",
             "motor_ki", "motor_kd", "temperature_filtered_C", "heater_duty_pct", "spooler_rpm", "spooler_duty_pct", "diameter_mm"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=names)
        writer.writeheader()
        for i in range(rows):
            t = i / 10
            writer.writerow({"t_s": t, "event": "", "label": "", "device_started": 1, "heater_open_loop_enabled": 0,
                             "dc_motor_open_loop_enabled": 0, "dc_motor_close_loop_enabled": 1, "camera_feedback_enabled": 0,
                             "target_temperature_C": 95, "temperature_kp": 1, "temperature_ki": 0.001, "temperature_kd": 0.05,
                             "extrusion_motor_rpm": 0.2, "fan_duty_pct": 30, "target_diameter_mm": 0.35, "motor_setpoint_rpm": 30,
                             "motor_kp": 0.5, "motor_ki": 0.5, "motor_kd": 0.05, "temperature_filtered_C": round(90 + 0.1 * t, 3),
                             "heater_duty_pct": 14, "spooler_rpm": 30, "spooler_duty_pct": 40, "diameter_mm": 0.4 if t > 10 else 0})
    return path


def test_new_fred_project_starts_with_skeleton_dashboards_and_shadows_a_session(tmp_path, capsys, clean_imports):
    """The project's charts are its own: views and rows with no charts (the FrED repository keeps ours). dtm shadow runs
    the project's twin on a session (twin.json "shadow")."""
    project = tmp_path / "my-fred"
    assert cli.main(["new", str(project), "--machine", "mit", "--no-git"]) == 0
    config = json.loads((project / "twin.json").read_text(encoding="utf-8"))
    assert config["shadow"] == "twin.shadow:main"
    for name in ("twin_panel.py", "app_panel.py"):
        text = (project / "twin" / "charts" / name).read_text(encoding="utf-8")
        assert "my-fred" in text and 'machine="mit"' in text and "Your charts go here" in text
    boards = cli.build_dashboards(cli.load_project(str(project))[1])      # the project's twin/charts, not this repository's
    assert [section["title"] for section in boards["twin"]["sections"]] == ["Temperature Analysis", "Actuator Analysis", "Extrusion Analysis"]
    assert [view["id"] for view in boards["playback"]["views"]] == ["real", "twin", "compare"]
    assert all(not section["charts"] for spec in boards.values() for section in spec["sections"])
    panel = project / "twin" / "charts" / "twin_panel.py"
    skeleton = panel.read_text(encoding="utf-8")
    edited = skeleton.replace("    # Your charts go here: dashboard.add_chart(Chart(...), section=\"Temperature Analysis\")",
                              '    dashboard.add_chart(Chart("Temperature", "°C", traces=[Trace("twin", "temperature_filtered_C", INK)]), '
                              'section="Temperature Analysis")')
    assert edited != skeleton
    panel.write_text(edited, encoding="utf-8")
    for name in [name for name in sys.modules if name == "twin" or name.startswith("twin.")]:   # dtm check reimports the project
        del sys.modules[name]
    capsys.readouterr()
    assert cli.main(["check", "--project", str(project)]) == 0
    assert "dashboard twin: Temperature" in capsys.readouterr().out

    session = session_csv(str(tmp_path / "session_test.csv"))
    out = tmp_path / "out" / "shadow.csv"
    assert cli.main(["shadow", "--project", str(project), "--replay", session, "--speed", "0", "--no-stdin", "--save", str(out)]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert lines[0]["ok"] and lines[0]["live"] and "twin" in lines[0]["groups"] and lines[-1] == {"end": True, "rows": 300}
    table = rows(out)
    assert len(table) == 300 and float(table[-1]["temperature_filtered_C_twin"]) > 80.0
    assert float(table[-1]["fiber_diameter_mm_sync"]) > 0.3 and table[-1]["twin_run"] == "shadow"
    assert cli.main(["shadow", "--project", str(project), "--replay", session, "--nonsense"]) == 2      # the shadow's own parser
    assert "unrecognized arguments: --nonsense" in capsys.readouterr().err
    assert cli.main(["run", "--project", str(project), "--nonsense"]) == 2                            # dtm's parser
    assert "unrecognized arguments: --nonsense" in capsys.readouterr().err


def test_new_minimal_project_steps_its_graph(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--template", "minimal", "--name", "Test rig"]) == 0
    assert json.loads((project / "twin.json").read_text(encoding="utf-8"))["name"] == "Test rig"
    assert cli.main(["check", "--project", str(project)]) == 0
    assert cli.main(["run", "--project", str(project / "twin"), "--set", "setpoint=80", "--t-end", "600"]) == 0
    last = rows(project / "outputs" / "run.csv")[-1]
    assert abs(float(last["measured_temperature"]) - 80.0) < 0.5 and float(last["setpoint"]) == 80.0


def test_errors_are_one_line_and_exit_1(tmp_path, capsys, clean_imports):
    assert cli.main(["check", "--project", str(tmp_path)]) == 1
    assert "no twin.json" in capsys.readouterr().err
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "file.txt").write_text("x", encoding="utf-8")
    assert cli.main(["new", str(tmp_path / "taken")]) == 1
    assert "not empty" in capsys.readouterr().err
    project = tmp_path / "rig"
    cli.main(["new", str(project), "--template", "minimal"])
    capsys.readouterr()
    (project / "twin.json").write_text(json.dumps({"name": "rig", "graph": "twin.graph:missing"}), encoding="utf-8")
    assert cli.main(["check", "--project", str(project)]) == 1
    assert "has no missing" in capsys.readouterr().err
    (project / "twin.json").write_text(json.dumps({"name": "rig", "graph": "twin.graph:build_graph", "run": {"inputs": {}}}),
                                       encoding="utf-8")
    assert cli.main(["run", "--project", str(project)]) == 1
    assert "needs the inputs ['setpoint']" in capsys.readouterr().err


# ---- dtm studio ---------------------------------------------------------------------------------------------------
import threading
import urllib.error
import urllib.request

from digital_twin_modeler import studio


@pytest.fixture
def served(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--template", "minimal"]) == 0
    server = studio.make_server(str(project), port=8760)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield project, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def fetch(url, body=None, headers=None):
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def test_studio_serves_the_project_and_sees_edits(served):
    project, url = served
    status, page = fetch(url + "/")
    assert status == 200 and "dtm studio" in page and "./chartSpec.js" in page
    described = json.loads(fetch(url + "/api/project")[1])
    assert described["ok"] and [node["name"] for node in described["graph"]["nodes"]] == ["controller", "heater", "thermometer"]
    heater = described["graph"]["nodes"][1]
    assert heater["params"]["K"] > 0 and described["graph"]["observers"][0]["node"] == "thermometer"
    assert list(described["dashboards"]) == ["twin"]
    graph = project / "twin" / "graph.py"
    graph.write_text(graph.read_text(encoding="utf-8") + "\nraise RuntimeError('broken on purpose')\n", encoding="utf-8")
    broken = json.loads(fetch(url + "/api/project")[1])
    assert broken["ok"] and broken["graph"] is None and "broken on purpose" in broken["graph_error"]


def test_studio_runs_the_twin(served):
    _, url = served
    result = json.loads(fetch(url + "/api/run", {"set": {"setpoint": 80}, "t_end": 600})[1])
    assert result["ok"] and result["rows"] == 6000 and len(result["t"]) == 3000
    assert abs(result["series"]["measured_temperature"][-1] - 80.0) < 0.5
    failed = json.loads(fetch(url + "/api/run", {"set": {"nonsense": 1}, "t_end": 1})[1])
    assert failed["ok"] or "nonsense" in failed["error"]


def test_studio_only_answers_its_own_host(served):
    _, url = served
    assert fetch(url + "/api/project", headers={"Host": "evil.example"})[0] == 403
    assert fetch(url + "/api/run", {"set": {}}, headers={"Host": "evil.example"})[0] == 403
    assert fetch(url + "/nothing")[0] == 404


def test_the_studio_copy_of_chart_spec_matches_the_app():
    """digital_twin_modeler/studio_app/chartSpec.js is a copy of apps/gui/src/chartSpec.js: copy it again after editing."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "apps", "gui", "src", "chartSpec.js"), encoding="utf-8") as a, \
            open(os.path.join(studio.APP, "chartSpec.js"), encoding="utf-8") as b:
        assert a.read() == b.read()


# ---- twin.json validation, messages, public names -------------------------------------------------------------------
import importlib

import digital_twin_modeler
from digital_twin_modeler import GraphError, TwinGraph, validate_config


def test_validate_config_reports_every_problem():
    assert validate_config({"graph": "twin.graph:build_graph"}) == ([], [])
    assert validate_config([])[0] == ["twin.json must be a JSON object, got list"]
    errors, warnings = validate_config({"grap": "twin.graph:build_graph", "dashboards": "twin/charts.py", "args": [],
                                        "run": {"t_end": -1, "input": {}, "inputs": {"setpoint": "hot"}}})
    assert any('"graph" is missing' in e for e in errors)
    assert any('"dashboards" must look like "package.module:function"' in e for e in errors)
    assert any('"args" must be an object' in e for e in errors)
    assert any('"t_end" must be a positive number' in e for e in errors)
    assert any('input "setpoint" must be a number' in e for e in errors)
    assert any('unknown key "grap"' in w and "did you mean 'graph'?" in w for w in warnings)
    assert any('unknown key "input"' in w and "did you mean 'inputs'?" in w for w in warnings)
    assert validate_config({"graph": "a.b:c", "runner": "a.r:run", "run": {"anything": 1}}) == ([], [])


def test_dtm_validate_and_messages_that_name_the_fix(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    cli.main(["new", str(project), "--template", "minimal"])
    config = json.loads((project / "twin.json").read_text(encoding="utf-8"))
    write = lambda **changes: (project / "twin.json").write_text(json.dumps({**config, **changes}), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["validate", "--project", str(project)]) == 0
    assert "twin.json ok" in capsys.readouterr().out

    write(dashbords="twin.charts:build_dashboards")
    assert cli.main(["validate", "--project", str(project)]) == 0
    assert "did you mean 'dashboards'?" in capsys.readouterr().out
    assert cli.main(["check", "--project", str(project)]) == 0
    assert "warning: twin.json: unknown key" in capsys.readouterr().err

    write(graph="twin/graph.py", run={"dt": 0})
    assert cli.main(["validate", "--project", str(project)]) == 1
    err = capsys.readouterr().err
    assert '"graph" must look like' in err and '"dt" must be a positive number' in err

    write()
    assert cli.main(["shadow", "--project", str(project), "--replay", "x.csv"]) == 1
    assert 'declares no "shadow"' in capsys.readouterr().err
    write(shadow="twin.shadow")
    assert cli.main(["validate", "--project", str(project)]) == 1
    assert '"shadow" must look like' in capsys.readouterr().err

    write(graph="twin.graph:build_grph")
    assert cli.main(["check", "--project", str(project)]) == 1
    assert "twin.graph has no build_grph; did you mean 'build_graph'?" in capsys.readouterr().err
    write(graph="twin.grph:build_graph")
    assert cli.main(["check", "--project", str(project)]) == 1
    assert "there is no module twin.grph" in capsys.readouterr().err

    write()
    assert cli.main(["run", "--project", str(project), "--set", "setpont=80"]) == 1
    assert "the graph has no input 'setpont'; did you mean 'setpoint'?" in capsys.readouterr().err
    (project / "twin.json").write_text("{not json", encoding="utf-8")
    assert cli.main(["validate", "--project", str(project)]) == 1
    assert "is not valid JSON" in capsys.readouterr().err


def test_observers_declared_in_twin_json_are_added_or_replace_the_graphs(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    cli.main(["new", str(project), "--template", "minimal"])
    config = json.loads((project / "twin.json").read_text(encoding="utf-8"))
    write = lambda **changes: (project / "twin.json").write_text(json.dumps({**config, **changes}), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["check", "--project", str(project)]) == 0
    out = capsys.readouterr().out
    assert "observer  heater (ParameterObserver) <- measured_temperature: corrects heater.T, learns heater.K, needs duty" in out
    assert "[twin.json]" not in out

    write(observers={"heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "K", "poles": [-1, -0.1]},
                     "slow": {"output": "measured_temperature", "corrects": "heater.T", "learns": "heater.K", "poles": [-0.5, -0.01],
                              "needs": "duty", "settle_s": 5}})
    assert cli.main(["check", "--project", str(project)]) == 0
    out = capsys.readouterr().out
    assert "observer  heater (ParameterObserver) <- measured_temperature: corrects heater.T, learns heater.K  [twin.json]" in out
    assert "observer  slow (ParameterObserver) <- measured_temperature: corrects heater.T, learns heater.K, needs duty  [twin.json]" in out
    graph = cli.build_graph(cli.load_project(str(project))[1])
    assert graph.observers["heater"].poles == (-1.0, -0.1) and graph.observers["heater"].needs is None
    assert graph.observers["slow"].settle_s == 5
    described = cli.describe_project(str(project))["graph"]["observers"]
    assert [(o["name"], o["declared"], o["node"]) for o in described] == [("heater", True, "thermometer"), ("slow", True, "thermometer")]

    write(observers={"heater": {"use": "digital_twin_modeler.observers:ParameterObserver",
                                "args": {"block": "heater", "state": "T", "param": "K", "output": "measured_temperature", "poles": [-2, -0.2]}}})
    assert cli.main(["check", "--project", str(project)]) == 0
    assert cli.build_graph(cli.load_project(str(project))[1]).observers["heater"].poles == (-2.0, -0.2)

    write(observers={"heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "K", "poles": [1, -0.1], "need": "duty"},
                     "bad": {"use": "twin/observers.py"}, "list": []})
    assert cli.main(["validate", "--project", str(project)]) == 1
    err = capsys.readouterr().err
    assert '"heater": "poles" must be two negative numbers' in err and '"bad": "use" must look like' in err
    assert '"list" must be an object' in err
    write(observers={"heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "K", "poles": [-1, -0.1], "need": "duty"}})
    assert cli.main(["validate", "--project", str(project)]) == 0
    assert "did you mean 'needs'?" in capsys.readouterr().out
    write(observers={"heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "missing", "poles": [-1, -0.1]}})
    assert cli.main(["check", "--project", str(project)]) == 1
    assert "\"observers\": \"heater\": observer 'heater': block 'heater' has no parameter 'missing'" in capsys.readouterr().err
    write(observers={"heater": {"use": "twin.graph:nothing"}})
    assert cli.main(["check", "--project", str(project)]) == 1
    assert "twin.graph has no nothing" in capsys.readouterr().err


class _Node:
    def __init__(self, inputs, outputs):
        self.INPUTS, self.OUTPUTS = inputs, outputs

    def step(self, u, dt):
        return {name: 0.0 for name in self.OUTPUTS}


def test_graph_errors_say_what_to_do():
    graph = TwinGraph().add_input("setpoint")
    graph.add_node("controller", _Node(("setpoint", "measured_temp"), ("duty",)))
    graph.add_node("plant", _Node(("duty",), ("measured_temperature",)))
    with pytest.raises(GraphError, match="did you mean 'measured_temperature'"):
        graph.compile()
    graph = TwinGraph().add_input("setpoint")
    graph.add_node("controller", _Node(("setpoint", "measured_temperature"), ("duty",)))
    graph.add_node("plant", _Node(("duty",), ("measured_temperature",)))
    with pytest.raises(GraphError, match=r"produced later by 'plant'.*add_feedback\('measured_temperature'\)"):
        graph.compile()
    graph.add_feedback("measured_temperatur")
    with pytest.raises(GraphError, match="not produced by any node; did you mean 'measured_temperature'"):
        graph.compile()


def test_the_public_names_are_the_ones_documented():
    """Changing this list changes the API of the library: bump the version and say it in docs/library.md."""
    assert sorted(digital_twin_modeler.__all__) == [
        "Block", "Chart", "ChartError", "CompiledGraph", "Dashboard", "ExpressionBlock", "ExpressionError", "GraphError",
        "LuenbergerObserver", "Observer", "ParameterObserver", "ProjectError", "Trace", "TwinGraph", "acker",
        "is_observable", "observability_matrix", "validate_config"]
    root = os.path.dirname(digital_twin_modeler.__file__)
    assert os.path.isfile(os.path.join(root, "py.typed"))
    for name in ("block", "charts", "cli", "expression_block", "expressions", "graph", "project", "studio",
                 "observers", "observers.base", "observers.luenberger", "observers.parameter"):
        module = importlib.import_module(f"digital_twin_modeler.{name}")
        assert module.__all__ and all(hasattr(module, item) for item in module.__all__), name
    assert all(hasattr(digital_twin_modeler, item) for item in digital_twin_modeler.__all__)


# ---- templates and the two packages ---------------------------------------------------------------------------------
from digital_twin_modeler.scaffold import Template, available_templates, create_project

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_templates_are_listed_and_take_options(tmp_path, capsys, clean_imports):
    templates = available_templates()
    assert set(templates) >= {"minimal", "fred"} and templates["fred"].options["machine"]["choices"] == ("mit", "v3", "fred3")
    assert cli.main(["templates"]) == 0
    assert "-o machine=" in capsys.readouterr().out
    assert cli.main(["new", str(tmp_path / "a"), "-o", "machine=v3"]) == 0
    assert json.loads((tmp_path / "a" / "twin.json").read_text(encoding="utf-8"))["args"] == {"machine": "v3"}
    for left_out in ("scaffold.py", "template", "pyproject.toml"):
        assert not (tmp_path / "a" / "twin" / left_out).exists()
    assert cli.main(["new", str(tmp_path / "b"), "-o", "machine=fred4"]) == 1
    assert "did you mean 'fred3'?" in capsys.readouterr().err
    assert cli.main(["new", str(tmp_path / "c"), "--template", "minimal", "--machine", "mit"]) == 1
    assert "template 'minimal' has no option 'machine'" in capsys.readouterr().err
    assert cli.main(["new", str(tmp_path / "d"), "--template", "fredd"]) == 1
    assert "no template 'fredd'; did you mean 'fred'?" in capsys.readouterr().err


def test_a_package_can_bring_its_own_template(tmp_path):
    files = tmp_path / "files"
    files.mkdir()
    (files / "twin.json").write_text('{"name": "{{name}}", "graph": "rig.graph:build", "args": {"size": "{{size}}"}}', encoding="utf-8")
    seen = []
    template = Template("rig", "a test rig", str(files), options={"size": {"choices": ("s", "l"), "default": "s"}},
                        finish=lambda target, values: seen.append(values))
    values = create_project(template, str(tmp_path / "out"), "My rig", {"size": "l"})
    assert values == {"name": "My rig", "size": "l"} and seen == [values]
    assert json.loads((tmp_path / "out" / "twin.json").read_text(encoding="utf-8")) == {
        "name": "My rig", "graph": "rig.graph:build", "args": {"size": "l"}}


def test_the_library_and_the_fred_twin_are_two_packages():
    """pyproject.toml: digital-twin-modeler (no FrED, no pandas). twin/pyproject.toml: fred-twin, every subpackage listed."""
    with open(os.path.join(REPO, "pyproject.toml"), encoding="utf-8") as fh:
        library = fh.read()
    assert 'name = "digital-twin-modeler"' in library and 'dependencies = ["numpy"]' in library
    assert 'include = ["digital_twin_modeler*"]' in library
    with open(os.path.join(REPO, "twin", "pyproject.toml"), encoding="utf-8") as fh:
        fred = fh.read()
    assert 'name = "fred-twin"' in fred and 'fred = "twin.scaffold:TEMPLATE"' in fred
    listed = json.loads(next(line for line in fred.splitlines() if line.startswith("packages = ")).split(" = ", 1)[1])
    twin = os.path.join(REPO, "twin")
    on_disk = sorted("twin." + os.path.relpath(root, twin).replace(os.sep, ".")
                     for root, _, names in os.walk(twin) if "__init__.py" in names and root != twin)
    assert sorted(listed) == ["twin", *on_disk]
    for name in os.listdir(os.path.join(REPO, "digital_twin_modeler")):
        if name.endswith(".py") and name != "scaffold.py":
            with open(os.path.join(REPO, "digital_twin_modeler", name), encoding="utf-8") as fh:
                source = fh.read()
            assert "import twin" not in source and "from twin" not in source, name


from digital_twin_modeler import versions

needs_git = pytest.mark.skipif(not versions.available(), reason="git is not installed")


@needs_git
def test_a_new_project_is_versioned_and_an_old_version_comes_back(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--template", "minimal"]) == 0
    assert "version " in capsys.readouterr().out
    first = versions.history(str(project))
    assert len(first) == 1 and first[0]["message"] == "Project created from template minimal"
    assert cli.main(["save", "nothing new", "--project", str(project)]) == 0
    assert "nothing changed" in capsys.readouterr().out

    charts = project / "twin" / "charts.py"
    original = charts.read_text(encoding="utf-8")
    charts.write_text(original + "\nEXTRA = 1\n", encoding="utf-8")
    (project / "notes.txt").write_text("gain 0.4 tried", encoding="utf-8")
    assert cli.main(["restore", first[0]["id"], "--project", str(project)]) == 1
    assert "save them first" in capsys.readouterr().err
    assert cli.main(["history", "--project", str(project)]) == 0
    assert "2 file(s) changed" in capsys.readouterr().out
    assert cli.main(["save", "extra constant", "--project", str(project)]) == 0
    assert not versions.changes(str(project))

    assert cli.main(["restore", first[0]["id"], "--project", str(project)]) == 0
    assert charts.read_text(encoding="utf-8") == original and not (project / "notes.txt").exists()
    messages = [entry["message"] for entry in versions.history(str(project))]
    assert messages[1:] == ["extra constant", "Project created from template minimal"]
    assert messages[0].startswith("Restore version " + first[0]["id"])
    second = versions.history(str(project))[1]["id"]
    assert cli.main(["restore", second, "--project", str(project)]) == 0
    assert (project / "notes.txt").read_text(encoding="utf-8") == "gain 0.4 tried"
    assert cli.main(["restore", "zzzzzzz", "--project", str(project)]) == 1
    assert "no version 'zzzzzzz'" in capsys.readouterr().err


@needs_git
def test_save_refuses_a_broken_project_and_starts_versions_when_missing(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--template", "minimal", "--no-git"]) == 0
    assert versions.owner(str(project)) is None
    assert cli.main(["history", "--project", str(project)]) == 1
    assert "no versions yet" in capsys.readouterr().err
    assert cli.main(["save", "first", "--project", str(project)]) == 0
    assert [entry["message"] for entry in versions.history(str(project))] == ["first"]

    graph = project / "twin" / "graph.py"
    graph.write_text(graph.read_text(encoding="utf-8") + "\nraise RuntimeError('broken on purpose')\n", encoding="utf-8")
    assert cli.main(["save", "broken", "--project", str(project)]) == 1
    assert "--no-check" in capsys.readouterr().err and len(versions.history(str(project))) == 1
    assert cli.main(["save", "work in progress", "--project", str(project), "--no-check"]) == 0
    assert len(versions.history(str(project))) == 2


@needs_git
def test_a_project_inside_another_repository_gets_no_repository_of_its_own(tmp_path, capsys, clean_imports):
    versions.git(str(tmp_path), "init", "-q")
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--template", "minimal"]) == 0
    assert "no repository of its own" in capsys.readouterr().out and not (project / ".git").exists()
    assert cli.main(["save", "x", "--project", str(project), "--no-check"]) == 1
    assert "inside another git repository" in capsys.readouterr().err
