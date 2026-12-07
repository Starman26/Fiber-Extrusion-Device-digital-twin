"""The FrED 3.0 machine side (apps/fred3): its own checks that need no Qt, and its session columns against the contract."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRED3 = os.path.join(ROOT, "apps", "fred3")


@pytest.mark.parametrize("script", ["test_duty.py", "test_remote_loops.py", "test_remote_permit.py"])
def test_the_gui_checks_that_need_no_qt_pass(script):
    run = subprocess.run([sys.executable, os.path.join("tests", script)], cwd=FRED3, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=900)
    assert run.returncode == 0, (run.stdout[-3000:], run.stderr[-3000:])


def test_the_session_columns_satisfy_the_machine_contract():
    sys.path.insert(0, FRED3)
    try:
        from python.twin import recorder
    finally:
        sys.path.remove(FRED3)
    from twin.contract import CONTRACT

    assert CONTRACT.missing(recorder.COLUMNS) == {}
    assert CONTRACT.diameter_column("camera") in recorder.COLUMNS
    assert CONTRACT.diameter_column("ig") in recorder.COLUMNS
    for column in CONTRACT.follow.values():
        assert column in recorder.COLUMNS
    assert CONTRACT.phase_column in recorder.COLUMNS


def test_the_offline_tools_parse_and_find_the_camera_model():
    for name in ("calibrate_camera.py", "inspect_frame.py", "compare_camera_ig.py"):
        run = subprocess.run([sys.executable, os.path.join("tools", name), "--help"], cwd=FRED3, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120)
        assert run.returncode == 0, (name, run.stderr[-2000:])
