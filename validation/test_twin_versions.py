"""Saved versions of the twin code in the app: commits that only touch twin/ (apps/scripts/twin_versions.py)."""
import pytest

from apps.scripts import twin_versions
from digital_twin_modeler import versions

pytestmark = pytest.mark.skipif(not versions.available(), reason="git is not installed")

VERSIONING = '''
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
def current():
    path = os.path.join(HERE, "versions.json")
    known = json.load(open(path)) if os.path.exists(path) else []
    code = open(os.path.join(HERE, "graph.py")).read()
    if not known or known[-1]["code"] != code:
        known.append({"version": "0.%d" % (len(known) + 2), "code": code})
        json.dump(known, open(path, "w"))
    return known[-1]
'''


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "twin").mkdir()
    (tmp_path / "twin" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "twin" / "versioning.py").write_text(VERSIONING, encoding="utf-8")
    (tmp_path / "twin" / "graph.py").write_text("GAIN = 1\n", encoding="utf-8")
    (tmp_path / "apps.txt").write_text("app code\n", encoding="utf-8")
    versions.start(str(tmp_path), "first")
    return tmp_path


def test_save_and_restore_only_touch_the_twin_folder(repo):
    root = str(repo)
    assert twin_versions.status(root)["changed"] == []
    (repo / "apps.txt").write_text("app code, being edited\n", encoding="utf-8")
    (repo / "twin" / "graph.py").write_text("GAIN = 2\n", encoding="utf-8")
    (repo / "twin" / "extra.py").write_text("X = 1\n", encoding="utf-8")
    assert sorted(twin_versions.status(root)["changed"]) == ["twin/extra.py", "twin/graph.py"]
    assert twin_versions.save(root, {"message": ""})["ok"] is False

    saved = twin_versions.save(root, {"message": "  gain  2 "})
    assert saved["saved"] and saved["changed"] == [] and saved["history"][0]["message"] == "Twin v0.2: gain 2"
    assert versions.changes(root) == [" M apps.txt"]                      # the rest of the repository is not committed
    assert twin_versions.save(root, {"message": "again"})["note"].startswith("Nothing changed")

    first = saved["history"][-1]["id"]
    (repo / "twin" / "graph.py").write_text("GAIN = 3\n", encoding="utf-8")
    with pytest.raises(versions.ProjectError, match="save them first"):
        twin_versions.restore(root, {"id": first})
    twin_versions.save(root, {"message": "gain 3"})

    restored = twin_versions.restore(root, {"id": first})
    assert restored["restored"] and restored["changed"] == []
    assert (repo / "twin" / "graph.py").read_text(encoding="utf-8") == "GAIN = 1\n" and not (repo / "twin" / "extra.py").exists()
    assert (repo / "apps.txt").read_text(encoding="utf-8") == "app code, being edited\n"
    assert versions.changes(root) == [" M apps.txt"]
    messages = [entry["message"] for entry in restored["history"]]
    assert any(message.startswith("Twin v0.4: Restore version " + first) for message in messages)   # a new number, not v0.2 again
    assert "Twin v0.3: gain 3" in messages and "Twin v0.2: gain 2" in messages
    again = twin_versions.restore(root, {"id": [e["id"] for e in restored["history"] if e["message"] == "Twin v0.3: gain 3"][0]})
    assert again["restored"] and (repo / "twin" / "graph.py").read_text(encoding="utf-8") == "GAIN = 3\n"


def test_without_a_repository_of_its_own_the_app_says_so(tmp_path):
    (tmp_path / "twin").mkdir()
    assert twin_versions.status(str(tmp_path))["git"] is False


def test_in_a_project_a_version_is_the_whole_folder(tmp_path):
    root = str(tmp_path)
    (tmp_path / "twin").mkdir()
    (tmp_path / "twin" / "graph.py").write_text("GAIN = 1\n", encoding="utf-8")
    (tmp_path / "twin.json").write_text("{}\n", encoding="utf-8")
    fresh = twin_versions.status(root, own=False)
    assert fresh["fresh"] and fresh["history"] == []
    assert twin_versions.save(root, {"message": "start"}, own=False)["saved"]
    (tmp_path / "twin.json").write_text('{"name": "rig"}\n', encoding="utf-8")
    assert twin_versions.status(root, own=False)["changed"] == ["twin.json"]
    saved = twin_versions.save(root, {"message": "name"}, own=False)
    assert [entry["message"] for entry in saved["history"]] == ["name", "start"] and saved["changed"] == []


import json
import os
import subprocess
import sys

from apps.scripts import twin_project
from digital_twin_modeler import cli
from validation.test_cli import clean_imports  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_app_helpers_read_the_twin_of_the_opened_project(tmp_path, capsys, clean_imports):
    project = tmp_path / "rig"
    assert cli.main(["new", str(project), "--machine", "mit"]) == 0
    capsys.readouterr()
    assert twin_project.problem(str(project)) == "" and "dtm new" in twin_project.problem(str(tmp_path))
    assert not (project / "twin" / "versions.json").exists()
    panel = project / "twin" / "charts" / "app_panel.py"
    text = panel.read_text(encoding="utf-8")
    first = text.split('PLAYBACK_SECTIONS = ("', 1)[1].split('"', 1)[0]      # the skeleton's first playback row
    panel.write_text(text.replace(f'PLAYBACK_SECTIONS = ("{first}"', 'PLAYBACK_SECTIONS = ("Only in this project"', 1), encoding="utf-8")
    env = dict(os.environ, DTM_PROJECT=str(project), PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run([sys.executable, os.path.join(ROOT, "apps", "scripts", "twin_charts.py")], input="{}", env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    sections = [s["title"] for s in json.loads(done.stdout.strip().splitlines()[-1])["dashboards"]["playback"]["sections"]]
    assert sections[0] == "Only in this project"
