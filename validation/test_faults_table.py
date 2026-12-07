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
    assert list(catalog.FAULTS) == ["only_one"]
    assert "heater_degraded" in catalog.DEFAULT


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
    assert list(catalog.FAULTS) == ["ok"]
    assert catalog.FAULTS["ok"]["twin"] == [("heater", "efficiency", 0.5)]


def test_the_loader_falls_back_to_the_catalog_without_supabase(monkeypatch):
    monkeypatch.setattr(cloud, "settings", lambda: ("", ""))
    result = faults_table.load(write=False)
    assert result["source"] == "catalog"
    ids = [f["id"] for f in result["faults"]]
    assert ids == list(catalog.DEFAULT)
    physical = {f["id"] for f in result["faults"] if f["physical"]}
    assert physical == faults_table.physical_ids()
    assert "nozzle_clog" not in physical and "belt_slip" not in physical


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
