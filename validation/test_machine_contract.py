"""twin/contract.json and twin/contract.py: the one place that names the columns a FrED session and the twin share."""
import csv
import glob
import json
import os

import pytest

from twin import columns
from twin.contract import CONTRACT, FILE, Contract, load_contract
from twin.pipeline.twin import SETTABLE
from twin import sync

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_file_is_valid_and_loads_once():
    with open(FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["version"] == 1 and load_contract().data == data
    assert set(CONTRACT.machines) == {"mit", "v3", "fred3"}


def test_every_input_of_the_contract_is_a_run_input_of_the_twin():
    """What row_inputs returns must be something FrEDTwin.apply() accepts."""
    keys = set(CONTRACT.modes) | set(CONTRACT.open_loop) | set(CONTRACT.inputs) | set(CONTRACT.gains)
    assert keys <= set(SETTABLE), keys - set(SETTABLE)
    for signal in list(CONTRACT.measured) + list(CONTRACT.outputs):
        assert signal in columns.COLUMNS, signal          # a twin signal the run also writes
    assert CONTRACT.outputs["measured_temperature"] == columns.COLUMNS["measured_temperature"]


def test_sync_reads_its_names_from_the_contract():
    assert sync.FOLLOW is CONTRACT.follow and sync.GAINS == CONTRACT.gains
    assert sync.DEFAULT_FOLLOW == {"mit": ("heater_pwm",), "v3": (), "fred3": ()}
    assert sync.OUT == CONTRACT.outputs and sync.PHASE_OK == "extrusion_ok"
    row = {"device_started": 1, "dc_motor_open_loop_enabled": 1, "dc_motor_open_loop_pwm_pct": 35, "target_temperature_C": 95,
           "temperature_kp": 1, "motor_kp": 0}
    want = CONTRACT.row_inputs(row)
    assert want == sync.row_inputs(row) == {"heater_mode": "closed", "motor_mode": "open", "diameter_mode": "off",
                                            "motor_pwm": 35.0, "temperature_setpoint": 95.0, "temperature_kp": 1.0}
    assert CONTRACT.measurements({"temperature_filtered_C": "97.5", "spooler_rpm": ""}) == {"measured_temperature": 97.5, "measured_rpm": None}
    assert CONTRACT.measurements({"spooler_rpm_open_loop": 12}) == {"measured_temperature": None, "measured_rpm": 12.0}
    assert CONTRACT.followed({"heater_duty_pct": 14, "spooler_duty_pct": 40}, ("heater_pwm",)) == {"heater_pwm": 14.0, "motor_pwm": None}
    assert CONTRACT.diameter_column() == "diameter_mm" and CONTRACT.diameter_column("ig") == "ig_mm_mean_window"
    with pytest.raises(KeyError, match="camera, ig"):
        CONTRACT.diameter_column("laser")


def test_missing_lists_what_a_session_lacks_by_role():
    header = ["t_s", "device_started", "heater_open_loop_enabled", "dc_motor_close_loop_enabled", "dc_motor_open_loop_enabled",
              "camera_feedback_enabled", "temperature_setpoint", "rpm_setpoint", "diameter_setpoint", "feed_rpm", "fan_duty",
              "temperature_filtered_C", "spooler_rpm", "diameter_mm", "heater_duty_pct", "spooler_duty_pct"]
    assert CONTRACT.missing(header) == {}                                   # aliases count
    lost = CONTRACT.missing(["t_s", "temperature_filtered_C"])
    assert lost["modes"] == ["device_started", "heater_open_loop_enabled", "dc_motor_close_loop_enabled", "dc_motor_open_loop_enabled",
                             "camera_feedback_enabled"]
    assert lost["measured"] == ["spooler_rpm"] and lost["diameter"] == ["diameter_mm"] and "time" not in lost


def test_the_recorded_sessions_carry_the_contract():
    """Session CSVs recorded on the machine (validation/data/retrieval, kept locally) have every required column."""
    paths = glob.glob(os.path.join(REPO, "validation", "data", "retrieval", "session_*.csv"))
    if not paths:
        pytest.skip("no recorded session on this computer")
    for path in paths:
        with open(path, encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh))
        assert CONTRACT.missing(header) == {}, os.path.basename(path)


def test_another_machine_edits_the_file_not_the_twin():
    data = json.loads(json.dumps(CONTRACT.data))
    data["inputs"]["temperature_setpoint"] = ["T_set"]
    data["measured"]["measured_temperature"] = ["T_meas"]
    data["machines"]["mine"] = {"follow": ["motor_pwm"]}
    other = Contract(data)
    assert other.row_inputs({"T_set": 80})["temperature_setpoint"] == 80.0
    assert other.measurements({"T_meas": 79.5})["measured_temperature"] == 79.5
    assert other.default_follow("mine") == ("motor_pwm",) and other.default_follow("v3") == ()
