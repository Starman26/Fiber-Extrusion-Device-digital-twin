"""The fault list: code catalog, table rows merged by extend(), and the loader's fallback."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "apps", "scripts"))

from apps.scripts import cloud, faults_table  # noqa: E402
from twin.faults import catalog  # noqa: E402


@pytest.fixture(autouse=True)
def restore_catalog():
    yield
    catalog.FAULTS.clear()
    catalog.FAULTS.update({k: dict(v) for k, v in catalog.DEFAULT.items()})


def test_the_code_catalog_is_kept_apart_from_the_live_list():
    assert set(catalog.DEFAULT) == set(catalog.FAULTS)
    catalog.extend([{"id": "only_one", "label": "x", "twin": [["heater", "efficiency", 0.5]]}])
    assert list(catalog.listed()) == ["only_one"]
    assert "heater_degraded" in catalog.DEFAULT
    assert catalog.FAULTS["heater_degraded"]["enabled"] is False   # left out by the rows: hidden, still replayable


def test_extend_skips_rows_the_graph_cannot_play_and_disabled_rows():
    graph = faults_table.project_graph()
    assert graph is not None
    rows = [{"id": "ok", "group": "Thermal", "label": "x", "twin": [["heater", "efficiency", 0.5]], "physical": True},
            {"id": "bad_block", "label": "y", "twin": [["nope", "efficiency", 0.5]]},
            {"id": "bad_param", "label": "z", "twin": [["heater", "nope", 0.5]]},
            {"id": "malformed", "label": "m", "twin": [["heater", "efficiency"]]},
            {"id": "off", "label": "w", "twin": [], "enabled": False}]
    skipped = catalog.extend(rows, graph)
    assert skipped == ["bad_block", "bad_param", "malformed"]
    assert list(catalog.listed()) == ["ok"]
    assert catalog.FAULTS["off"]["enabled"] is False
    assert catalog.FAULTS["ok"]["injection"] == "S"     # no injection column (old table): S when physical, else T
    assert catalog.FAULTS["off"]["injection"] == "T"
    assert catalog.FAULTS["ok"]["twin"] == [("heater", "efficiency", 0.5)]


def test_the_loader_falls_back_to_the_catalog_without_supabase(monkeypatch):
    monkeypatch.setattr(cloud, "settings", lambda: ("", ""))
    result = faults_table.load(write=False)
    assert result["source"] == "catalog"
    ids = [f["id"] for f in result["faults"]]
    assert ids == [fid for fid, spec in catalog.DEFAULT.items() if spec["enabled"]]
    physical = {f["id"] for f in result["faults"] if f["physical"]}
    assert physical == {fid for fid in ids if catalog.DEFAULT[fid]["physical"]}
    assert physical <= faults_table.physical_ids()
    assert "spool_friction" in physical and "thermal_runaway" not in physical
    first = result["faults"][0]
    assert (first["code"], first["injection"], first["operator"]) == ("F1", "S", "")


def test_the_loader_uses_table_rows_when_the_table_answers(monkeypatch):
    rows = [{"id": "heater_degraded", "group": "Thermal", "label": "Heater at half power", "twin": [["heater", "efficiency", 0.5]],
             "physical": True, "enabled": True, "sort": 1, "notes": "edited in Supabase"},
            {"id": "my_new_fault", "group": "Cooling", "label": "Fans off", "twin": [["fans", "efficiency", 0.0]],
             "physical": True, "enabled": True, "sort": 2, "notes": ""},
            {"id": "hidden", "group": "x", "label": "x", "twin": [], "physical": False, "enabled": False, "sort": 3, "notes": ""}]
    monkeypatch.setattr(cloud, "configured", lambda: True)
    monkeypatch.setattr(cloud, "select", lambda table, query="": rows)
    result = faults_table.load(write=False)
    assert result["source"] == "supabase"
    by_id = {f["id"]: f for f in result["faults"]}
    assert set(by_id) == {"heater_degraded", "my_new_fault"}
    assert by_id["heater_degraded"]["label"] == "Heater at half power"
    assert by_id["heater_degraded"]["effect"] == "edited in Supabase"
    assert by_id["my_new_fault"]["physical"] is False     # the FrED 3.0 GUI has no such effect
    assert catalog.FAULTS["my_new_fault"]["twin"] == [("fans", "efficiency", 0.0)]


def test_the_fault_library_is_table_7():
    by_code = {spec["code"]: fid for fid, spec in catalog.DEFAULT.items() if spec["code"]}
    assert sorted(by_code, key=lambda c: int(c[1:])) == ["F%d" % i for i in range(1, 12)]
    injection = {code: catalog.DEFAULT[fid]["injection"] for code, fid in by_code.items()}
    assert injection == {"F1": "S", "F2": "S", "F3": "S", "F4": "S", "F5": "S", "F6": "S", "F7": "S", "F8": "S",
                         "F9": "S", "F10": "S", "F11": "T"}
    for fid, spec in catalog.DEFAULT.items():
        assert set(spec) == set(catalog.FIELDS), fid
        assert spec["injection"] in catalog.INJECTIONS, fid
        assert spec["enabled"] == bool(spec["twin"]) or not spec["code"], fid   # a library fault is on once the twin plays it
        if spec["injection"] == "P" and spec["code"]:
            assert spec["operator"], fid
    assert catalog.DEFAULT["thermal_runaway"]["physical"] is False   # F11 is never induced on the machine


def test_every_physical_fault_has_an_effect_on_the_fred3():
    physical = {fid for fid, spec in catalog.DEFAULT.items() if spec["physical"]}
    assert physical <= faults_table.physical_ids()


def test_the_sql_seed_matches_the_code_catalog():
    import json
    import re
    sql = open(os.path.join(ROOT, "supabase", "faults_library.sql"), encoding="utf-8").read()
    rows = re.findall(r"^  \('(\w+)', '(F?\d*)', '[^']*', '[^']*', '(\[.*?\])'::jsonb, '([PST])', (true|false),.*?, (true|false), (\d+)\),?$",
                      sql, re.M)
    assert [r[0] for r in rows] == list(catalog.DEFAULT)
    for fid, code, twin, injection, physical, enabled, _ in rows:
        spec = catalog.DEFAULT[fid]
        assert code == spec["code"] and injection == spec["injection"], fid
        assert json.loads(twin) == [list(t) for t in spec["twin"]], fid
        assert (physical == "true") == spec["physical"] and (enabled == "true") == spec["enabled"], fid


def test_generated_files_are_up_to_date():
    """supabase/faults_library.sql and the fallback list in faults.js: run `python apps/scripts/faults_table.py sql`."""
    with open(faults_table.SQL_FILE, encoding="utf-8") as fh:
        assert fh.read() == faults_table.library_sql()
    with open(faults_table.JS_FILE, encoding="utf-8") as fh:
        text = fh.read()
    assert faults_table.fallback_js(text) == text
