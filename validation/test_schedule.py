"""Timed run inputs: the schedule changes setpoints, gains and loop modes during a run, like the operator in the GUI."""
import pytest

from twin import FrEDTwin


def test_open_loop_preheat_then_closed_loop_without_windup():
    df = FrEDTwin(seed=1, t_end=260.0, fail_hold=float("inf"), schedule=[
        {"t": 0, "set": {"heater_mode": "open", "heater_pwm": 40, "temperature_kp": 1.5, "temperature_ki": 0.01, "label": "preheat"}},
        {"t": 170, "set": {"heater_pwm": 12, "label": "settle"}},
        {"t": 180, "set": {"heater_mode": "closed", "label": "closed"}},
    ]).run()
    before = df[(df.t > 100) & (df.t < 169)]
    assert (before.heater_pwm == 40.0).all() and (before.heater_mode == "open").all()
    assert df[df.t.between(171, 179)].heater_pwm.eq(12.0).all()
    after = df[df.t > 182]
    assert (after.heater_mode == "closed").all()
    assert after.heater_pwm.max() < 60.0  # the loop clock was kept by the open loop: no windup burst
    assert df.label.iloc[-1] == "closed"
    assert df.hot_end_temperature.max() < 100.0


def test_spooler_setpoint_and_mode_changes_are_logged_and_followed():
    df = FrEDTwin(seed=1, t_end=120.0, fail_hold=float("inf"), schedule=[
        {"t": 0, "set": {"heater_mode": "off", "feed_rpm": 0, "motor_mode": "open", "motor_pwm": 50}},
        {"t": 40, "set": {"motor_mode": "closed", "rpm_setpoint": 30}},
        {"t": 80, "set": {"rpm_setpoint": 45}},
    ]).run()
    assert df[df.t.between(20, 39)].motor_pwm.eq(50.0).all()
    assert df[df.t.between(20, 39)].rpm.mean() == pytest.approx(0.468 * 50 + 13.2, rel=0.03)
    assert df[df.t.between(60, 79)].rpm.mean() == pytest.approx(30.0, abs=1.0)
    assert df[df.t.between(100, 119)].rpm.mean() == pytest.approx(45.0, abs=1.0)
    assert (df[df.t > 80].rpm_setpoint == 45.0).all()
    assert df.heater_pwm.max() == 0.0


def test_unknown_run_input_is_rejected():
    with pytest.raises(KeyError):
        FrEDTwin(seed=1, t_end=1.0, schedule=[{"t": 0, "set": {"not_a_knob": 1}}]).run()
