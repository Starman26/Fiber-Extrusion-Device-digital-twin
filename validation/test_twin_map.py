"""Modelation page: the block diagram view gets the twin graph of each machine."""
import pytest

from apps.scripts import twin_map


@pytest.mark.parametrize("machine", ["fred3", "mit"])
def test_page_carries_the_block_diagram(machine):
    blocks = twin_map.build(machine)["blocks"]
    names = {node["name"] for node in blocks["nodes"]}
    assert {"controller", "heater", "spinline"} <= names
    assert any(edge["late"] for edge in blocks["edges"])
    for observer in blocks["observers"]:
        assert observer["node"] in names


def test_template_has_the_block_diagram_view():
    with open(twin_map.TEMPLATE, encoding="utf-8") as handle:
        page = handle.read()
    assert 'id="tabBlocks"' in page and 'id="blockDiagram"' in page and "function renderBlocks" in page


def test_a_project_of_another_template_gets_only_the_block_diagram(tmp_path):
    """twin_map.py on a dtm new --template minimal project: its graph drawn, no variable map, the page says why."""
    import json
    import os
    import re
    import subprocess
    import sys

    from digital_twin_modeler.scaffold import MINIMAL, create_project

    folder = str(tmp_path / "mini")
    create_project(MINIMAL, folder, "mini")
    env = {**os.environ, "DTM_PROJECT": folder}
    script = os.path.join(os.path.dirname(twin_map.__file__), "twin_map.py")
    out = subprocess.run([sys.executable, script, "--stdout"], capture_output=True, text=True, env=env, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-800:]
    data = json.loads(re.search(r"const DATA = (.*)\n", out.stdout).group(1).replace("<\/", "</"))
    assert data["project"]["name"] == "mini" and data["stages"] == []
    blocks = data["machines"]["project"]["blocks"]
    assert {node["name"] for node in blocks["nodes"]} == {"controller", "heater", "thermometer"}
    assert [(o["name"], o["node"], o["param"]) for o in blocks["observers"]] == [("heater", "heater", "K")]
