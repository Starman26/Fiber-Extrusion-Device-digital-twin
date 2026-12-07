"""FrED 3.0 machine profile: ESP32 firmware loops in %, diameter loop inputs, plant override, machine from session meta."""
import json
import os
import sys

import pytest

from twin.control.fred3_loops import Fred3TemperatureLoop, Fred3MotorLoop, Fred3DiameterLoop, pct
from twin.pipeline import twin as twin_module
from twin.pipeline.twin import FrEDTwin
from twin.sync import row_inputs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "scripts"))


def test_temperature_loop_counts_cut_and_truncation():
    loop = Fred3TemperatureLoop(setpoint=120.0, kp=1.0, ki=0.05, kd=0.3)
    assert loop.update(0.0, 22.0) == pytest.approx(pct(15))            # saturates at 15/255
    assert loop.update(0.1, 22.0) == pytest.approx(pct(15))            # holds between samples (Ts 0.2 s)
    integral = loop.integral
    assert loop.update(0.2, 131.0) == 0.0                              # cut at setpoint + 10
    assert loop.integral == integral                                   # cut branch does not touch the state
    small = Fred3TemperatureLoop(setpoint=100.0, kp=1.0, ki=0.0, kd=0.0)
    assert small.update(0.0, 96.3) == pytest.approx(pct(3))            # 3.7 -> int 3 counts


def test_motor_loop_resets_when_idle():
    loop = Fred3MotorLoop(kp=1.5, ki=0.8, kd=0.0)
    for k in range(100):
        loop.update(k * 0.01, 30.0, 0.0)
    assert loop.integral > 0
    loop.idle(1.0, 5.0)
    assert loop.integral == 0.0 and loop.counts == 0.0


def test_diameter_loop_firmware_sign_and_base():
    loop = Fred3DiameterLoop(setpoint=0.40, kp=30.0, ki=0.0, kd=0.0)
    assert loop.update(0.0, 0.50) == pytest.approx(30.0 - 3.0)         # thicker -> slower spool (firmware sign)
    loop.update(2.0, 3.0)
    assert loop.target == 1.0                                          # clamped 1..60


def test_twin_fred3_heats_within_esp32_limits():
    tw = FrEDTwin(machine="fred3", t_end=1500.0, temperature_setpoint=100.0, motor_mode="off", feed_rpm=0.0,
                  temperature_gains={"kp": 1.0, "ki": 0.05, "kd": 0.3}, fail_hold=float("inf"))
    df = tw.run()
    assert df["heater_pwm"].max() <= pct(15) + 1e-9
    assert df["measured_temperature"].iloc[-1] == pytest.approx(100.0, abs=5.0)


def test_diameter_mode_drives_the_spool_setpoint():
    tw = FrEDTwin(machine="fred3", t_end=60.0, initial_temperature=100.0, diameter_setpoint=0.30, diameter_mode="closed",
                  diameter_gains={"kp": 30.0, "ki": 0.0, "kd": 0.0}, motor_gains={"kp": 1.5, "ki": 0.8, "kd": 0.0})
    df = tw.run()
    assert df["target_rpm"].nunique() > 1
    tw.apply({"diameter_mode": "off", "rpm_setpoint": 25.0})
    assert tw.modes["diameter_mode"] == "off" and tw.setpoints["rpm"] == 25.0


def test_row_inputs_diameter_loop():
    want = row_inputs({"camera_feedback_enabled": 1, "diameter_kp": 0.4, "diameter_ki": 0.4, "diameter_kd": 0.4})
    assert want["diameter_mode"] == "closed" and want["diameter_kp"] == 0.4
    assert row_inputs({"camera_feedback_enabled": 0})["diameter_mode"] == "off"


def test_mit_twin_ignores_diameter_inputs():
    tw = FrEDTwin(machine="mit", t_end=1.0)
    tw.apply({"diameter_mode": "closed", "diameter_kp": 5.0})
    assert tw.diameter_loop is None


def test_plant_file_overrides_placeholder(tmp_path, monkeypatch):
    path = tmp_path / "fred3_plant.json"
    path.write_text(json.dumps({"plant": {"heater": {"K2": 7.5}, "motor": {"K": 0.6}}}))
    monkeypatch.setattr(twin_module, "FRED3_PLANT_FILE", str(path))
    tw = FrEDTwin(machine="fred3", t_end=1.0)
    assert tw.blocks["heater"].params["K2"] == 7.5 and tw.blocks["motor"].params["K"] == 0.6
    monkeypatch.setattr(twin_module, "FRED3_PLANT_FILE", str(tmp_path / "missing.json"))
    assert FrEDTwin(machine="fred3", t_end=1.0).blocks["heater"].params["K2"] == 4.85


def test_shadow_twin_machine_from_meta():
    from shadow_twin import machine_for
    assert machine_for(None, {"twin_machine": "fred3"}) == "fred3"
    assert machine_for(None, {}) == "mit"
    assert machine_for("mit", {"twin_machine": "fred3"}) == "mit"
