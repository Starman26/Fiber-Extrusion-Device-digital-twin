"""The example sessions of examples/sessions: they satisfy the machine contract and replay through the shadow twin."""
import csv
import glob
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SESSIONS = sorted(glob.glob(os.path.join(ROOT, "examples", "sessions", "*.csv")))


@pytest.mark.parametrize("path", SESSIONS, ids=os.path.basename)
def test_the_example_has_its_meta_and_satisfies_the_contract(path):
    from twin.contract import CONTRACT

    meta = json.load(open(path[:-4] + ".meta.json", encoding="utf-8"))
    with open(path, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    assert meta["columns"] == header
    assert CONTRACT.missing(header) == {}
    assert CONTRACT.diameter_column("ig") in header


@pytest.mark.parametrize("path", SESSIONS, ids=os.path.basename)
def test_the_shadow_twin_replays_the_example(path, tmp_path):
    out = tmp_path / "shadow.csv"
    run = subprocess.run([sys.executable, "-m", "twin.shadow", "--replay", path, "--speed", "0", "--no-stdin", "--save", str(out)],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    assert run.returncode == 0, run.stderr[-2000:]
    with open(out, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) > 100
    synced = [r for r in rows if r.get("fiber_diameter_mm_sync") not in ("", None)]
    assert synced, "the synced twin never produced a diameter"
    assert all(r["temperature_filtered_C_twin"] != "" for r in rows[10:])
