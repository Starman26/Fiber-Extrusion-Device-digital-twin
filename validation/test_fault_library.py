"""Fault library (Table 7): the twin shows the observable signature of each fault that needed a new health parameter.

F2 speed spikes, readings above 65 rpm discarded (MIT GUI); F6 diameter sawtooth with the actuators still; F9 camera
reading steps while the fiber does not; F11 heater stuck on and fiber break; on the FrED 3.0: F3, F4, F7, F8. The retired
preform and low-speed faults still work. Plus: the new parameters are neutral at their nominal values, and the editable
model and the hand-coded components agree with the faults on. Values: outputs/fault_audit/fault_options.md.
"""
import random

import numpy as np
import pytest

from twin import FrEDTwin
from twin.components import Camera, Encoder
from twin.faults import Fault
from twin.faults.catalog import DEFAULT, FAULTS, TwinFaults

T_ON = 200.0


def faults(kind, t_start=T_ON):
    return [Fault(block, param, t_start, value) for block, param, value in DEFAULT[kind]["twin"]]


def run(kind=None, t_end=500.0, **kw):
    kw.setdefault("initial_temperature", 93.0)
    return FrEDTwin(faults=faults(kind) if kind else (), seed=1, t_end=t_end, fail_hold=1e9, **kw).run()


def window(df, a, b):
    return df[(df.t >= a) & (df.t < b)]


def test_f2_speed_spikes_and_readings_above_65_rpm_discarded_on_the_mit():
    df = run("encoder_fault", t_end=400.0)
    before, after = window(df, 100.0, T_ON), window(df, T_ON + 1.0, 400.0)
    true_rpm = after.rpm.median()
    assert 20.0 < true_rpm < 40.0
    assert (before.measured_rpm > 1.3 * before.rpm.median()).sum() == 0 and (before.measured_rpm == 0.0).sum() == 0
    spikes = ((after.measured_rpm > 1.3 * true_rpm) & (after.measured_rpm <= 65.0)).sum()
    discarded = (after.measured_rpm == 0.0).sum()
    assert spikes > 5 and discarded > 2
    assert after.measured_rpm.max() <= 65.0


def test_f2_the_fred3_firmware_discards_nothing():
    random.seed(3)
    enc = Encoder(Ts=0.01)            # FrED 3.0 profile: rpm_discard 0
    enc.health["glitch_rate"] = 0.5
    readings = [enc.step({"rpm": 40.0, "t": k * 0.01}, 0.01)["measured_rpm"] for k in range(2000)]
    assert max(readings) > 65.0 and min(r for r in readings[10:]) > 0.0


def test_f6_feed_surging_swings_the_diameter_above_and_below_nominal():
    nominal, faulted = run(), run("feed_surging")
    a, b = window(nominal, 300.0, 500.0), window(faulted, 300.0, 500.0)
    assert b.fiber_diameter.max() - b.fiber_diameter.min() > 0.05               # mm, peak to peak
    assert b.fiber_diameter.max() > a.fiber_diameter.max() + 0.005 and b.fiber_diameter.min() < a.fiber_diameter.min() - 0.03
    assert abs(b.feed_speed.mean() / a.feed_speed.mean() - 1.0) < 0.05           # mean feed kept: not a feed loss
    for actuator in ("heater_pwm", "motor_pwm"):
        assert abs(b[actuator].std() - a[actuator].std()) < 0.2 * a[actuator].std() + 0.05, actuator


def test_retired_preform_variation_still_oscillates_the_diameter():
    nominal, faulted = run(), run("preform_variation")
    a, b = window(nominal, 300.0, 500.0), window(faulted, 300.0, 500.0)
    assert b.fiber_diameter.std() > 5.0 * a.fiber_diameter.std()
    assert b.fiber_diameter.max() - b.fiber_diameter.min() > 0.01               # mm, peak to peak
    for actuator in ("heater_pwm", "motor_pwm"):                                # the loops do not cause it
        assert abs(b[actuator].std() - a[actuator].std()) < 0.2 * a[actuator].std() + 0.05, actuator


def test_f9_camera_wobble_swings_the_reading_with_a_fixed_period():
    nominal, faulted = run(), run("camera_wobble")
    diff = (faulted.measured_diameter - nominal.measured_diameter)
    up = diff[(faulted.t > T_ON + 6.0) & (faulted.t < T_ON + 10.0)].mean()       # first half period: up
    down = diff[(faulted.t > T_ON + 16.0) & (faulted.t < T_ON + 20.0)].mean()    # second half: down
    again = diff[(faulted.t > T_ON + 26.0) & (faulted.t < T_ON + 30.0)].mean()   # one period later: up again
    assert up > 0.1 and down < -0.1 and again > 0.1, (up, down, again)
    assert abs(diff[faulted.t < T_ON].abs().max()) < 1e-9                        # nothing before the fault


def test_retired_camera_shift_still_steps_the_reading():
    nominal, faulted = run(), run("camera_shift")
    a, b = window(nominal, T_ON + 10.0, 400.0), window(faulted, T_ON + 10.0, 400.0)
    assert 0.07 < b.measured_diameter.mean() - a.measured_diameter.mean() < 0.09
    assert abs(b.fiber_diameter.mean() - a.fiber_diameter.mean()) < 1e-6
    early = window(faulted, T_ON + 4.0, T_ON + 6.0).measured_diameter.mean() - window(nominal, T_ON + 4.0, T_ON + 6.0).measured_diameter.mean()
    assert early > 0.04                                                          # a step, faster than the spinline


def test_retired_low_speed_fault_still_stops_the_camera():
    slow = [{"t": 300.0, "set": {"rpm_setpoint": 10.0}}]                         # ~8 mm/s take-up, below 12 mm/s
    nominal, faulted = run(schedule=slow), run("camera_low_speed", schedule=slow)
    a, b = window(nominal, 320.0, 500.0), window(faulted, 320.0, 500.0)
    assert b.take_up_speed.max() < DEFAULT["camera_low_speed"]["twin"][0][2]
    assert b.measured_diameter.nunique() == 1                                    # held: no new reading
    assert a.measured_diameter.nunique() > 10
    fast = window(faulted, T_ON + 5.0, 300.0)                                    # fault on, still fast: reads normally
    assert fast.measured_diameter.nunique() > 10


def test_f11_runaway_then_fiber_break_and_rethreading_when_cleared():
    df = run("thermal_runaway", t_end=600.0, machine="fred3", initial_temperature=100.0)   # stuck at the FrED 3.0 limit, 15/255
    before, after = window(df, 100.0, T_ON), window(df, 550.0, 600.0)
    assert before.hot_end_temperature.max() < 105.0
    assert df.hot_end_temperature.max() > 127.0                                  # T_break
    assert window(df, T_ON + 30.0, 600.0).heater_pwm.max() == 0.0                # the controller commands nothing
    assert window(df, T_ON + 10.0, T_ON + 20.0).measured_temperature.mean() < 110.0   # a climb, not a jump
    assert after.fiber_diameter.max() < 0.01
    assert window(df, 150.0, T_ON).fiber_diameter.min() > 0.2

    twin = FrEDTwin(seed=1, t_end=1.0)
    spin = twin.blocks["spinline"]
    tf = TwinFaults([twin])
    tf.set("thermal_runaway")
    spin.state["broken"] = 1.0
    tf.set("")
    assert spin.health["can_break"] == 0
    spin.step({"flow_rate": 0.0, "take_up_speed": 20.0, "hot_end_temperature": 150.0, "fan_level": 0.3,
               "filament_temperature": 90.0}, 0.01)
    assert spin.state["broken"] == 0.0                                           # threaded again


@pytest.mark.parametrize("kind", ["preform_variation", "feed_surging", "thermal_runaway"])
def test_model_and_hand_coded_physics_agree_with_the_fault_on(kind):
    a = run(kind, t_end=320.0, physics="handcoded")
    b = run(kind, t_end=320.0)
    for col in ("hot_end_temperature", "flow_rate", "fiber_diameter"):
        assert np.max(np.abs(a[col].to_numpy() - b[col].to_numpy())) < 1e-9, col


def test_new_health_parameters_are_neutral_at_their_nominal_values():
    twin = FrEDTwin(seed=1, t_end=1.0)
    for block, param in (("nozzle", "preform_var"), ("stepper", "surge"), ("heater", "stuck_on"), ("spinline", "can_break"),
                         ("encoder", "glitch_rate"), ("camera", "min_speed")):
        assert twin.blocks[block].health[param] == 0, (block, param)
    cam = Camera()
    random.seed(0)
    out = [cam.step({"fiber_diameter": 0.3, "t": k / cam.params["fps"], "take_up_speed": 0.0}, 0.01) for k in range(20)]
    assert out[-1]["measured_diameter"] > 0.25                                    # min_speed 0: reads even at rest


def test_every_library_fault_is_enabled_and_moves_the_twin():
    library = {fid: spec for fid, spec in DEFAULT.items() if spec["code"]}
    assert len(library) == 11
    for fid, spec in library.items():
        assert spec["enabled"] and spec["twin"], fid
        assert fid in FAULTS


def fred3(kind=None, t_end=420.0):
    return FrEDTwin(faults=faults(kind, 150.0) if kind else (), seed=1, t_end=t_end, fail_hold=1e9, machine="fred3",
                    initial_temperature=100.0).run()


def test_f4_heater_at_its_limit_and_temperature_below_the_set_point_on_the_fred3():
    """Severity sweep 2026-12-13: at x0.6 the PID hid the fault; x0.3 pins the duty and the temperature falls."""
    nominal, faulted = fred3(), fred3("heater_power_loss")
    a, b = window(nominal, 255.0, 285.0), window(faulted, 255.0, 285.0)
    assert a.measured_temperature.mean() - b.measured_temperature.mean() > 3.0
    late = window(faulted, 370.0, 420.0)
    assert late.heater_pwm.min() == late.heater_pwm.max() > window(nominal, 370.0, 420.0).heater_pwm.max()
    assert window(nominal, 370.0, 420.0).measured_temperature.mean() - late.measured_temperature.mean() > 5.0


def test_f8_camera_reading_freezes_on_the_fred3():
    nominal, faulted = fred3(), fred3("camera_degraded")
    a, b = window(nominal, 160.0, 420.0), window(faulted, 160.0, 420.0)
    assert b.measured_diameter.nunique() == 1 and a.measured_diameter.nunique() > 3


def test_f3_supply_sag_raises_the_spool_duty_and_pins_the_heater_on_the_fred3():
    gains = {"kp": 1.5, "ki": 0.8, "kd": 0.0}                                       # firmware defaults: no derivative
    kw = dict(seed=1, t_end=300.0, fail_hold=1e9, machine="fred3", initial_temperature=100.0, motor_gains=gains)
    nominal, faulted = FrEDTwin(**kw).run(), FrEDTwin(faults=faults("supply_sag", 150.0), **kw).run()
    a, b = window(nominal, 240.0, 300.0), window(faulted, 240.0, 300.0)
    assert 10.0 < b.motor_pwm.mean() - a.motor_pwm.mean() < 20.0
    assert abs(b.measured_rpm.mean() - a.measured_rpm.mean()) < 0.5
    assert b.heater_pwm.min() == b.heater_pwm.max() > a.heater_pwm.max()            # heater at its limit


def test_f7_feeder_slip_thins_the_fiber_beyond_the_natural_variation_on_the_fred3():
    nominal, faulted = fred3(t_end=300.0), fred3("feeder_slip", t_end=300.0)
    a, b = window(nominal, 240.0, 270.0), window(faulted, 240.0, 270.0)
    assert a.measured_diameter.mean() - b.measured_diameter.mean() > 0.05           # mm: the rule of fault_options.md
    assert abs(b.motor_pwm.mean() - a.motor_pwm.mean()) < 1.0 and abs(b.heater_pwm.mean() - a.heater_pwm.mean()) < 0.01
