"""Nominal MIT profile (Work Station 8): 93 degC / 30 rpm / 0.35 mm, identified heater and motor."""
import math

import pytest

from twin import FrEDTwin
from twin.control.mit_loops import TEMPERATURE_GAINS

FAST_GAINS = {"kp": 1.5, "ki": 0.01, "kd": 0.05}


@pytest.fixture(scope="module")
def nominal():
    return FrEDTwin(seed=1, t_end=900.0, temperature_gains=FAST_GAINS, fail_hold=float("inf")).run()


def test_temperature_settles_at_setpoint_with_identified_duty(nominal):
    steady = nominal[nominal.t > 700]
    assert abs(steady.hot_end_temperature.mean() - 93.0) < 2.0
    assert 9.0 < steady.heater_pwm.mean() < 15.0
    assert nominal.hot_end_temperature.max() < 105.0


def test_lab_gains_are_slow_but_do_not_overshoot():
    df = FrEDTwin(seed=1, t_end=600.0, temperature_gains=TEMPERATURE_GAINS, fail_hold=float("inf")).run()
    assert df.hot_end_temperature.max() < 94.0
    assert df.hot_end_temperature.iloc[-1] > 80.0


def test_windup_replica_overshoots_like_the_real_session():
    df = FrEDTwin(seed=1, t_end=600.0, first_dt=1140.0, fail_hold=float("inf")).run()
    assert df.heater_pwm.iloc[0] > 80.0
    assert df.hot_end_temperature.max() > 115.0


def test_spooler_tracks_setpoint_with_identified_duty(nominal):
    steady = nominal[nominal.t > 30]
    assert abs(steady.rpm.mean() - 30.0) < 1.0
    assert 24.0 < steady.motor_pwm.mean() < 30.0   # 26.8 % measured with fiber at 30 rpm, run 2026-11-09
    assert steady.measured_rpm.std() < 3.0


def test_spooler_dead_zone_blocks_low_setpoints():
    df = FrEDTwin(seed=1, t_end=60.0, rpm_setpoint=8.0, fail_hold=float("inf")).run()
    assert df[df.t > 20].rpm.max() < 25.0
    assert df[df.t > 20].rpm.std() > 1.0  # dead-zone limit cycle, seen at 15-20 rpm on the machine


def test_fiber_diameter_follows_mass_conservation(nominal):
    p, D, r0, k_flow = 30.9, 7.0, 7.6, 0.39  # k_flow: IG-028 run 2026-10-22
    v_f = 0.2 / 60.0 * p
    Q = math.pi / 4.0 * D ** 2 * v_f * k_flow
    v_t = 2.0 * math.pi * r0 * 30.0 / 60.0
    d_mass = math.sqrt(4.0 * Q / (math.pi * v_t))
    window = nominal[(nominal.t > 250) & (nominal.t < 300)]  # after the 25 s draw lag
    # level-1 draw factor, IG-028 run 2026-10-22 22:06
    T_hot = window.hot_end_temperature.mean()
    d_expected = d_mass * (1.0 + 0.0018 * (T_hot - 97.0) + (-0.117) * (30.0 / 100.0 - 0.3))
    assert window.fiber_diameter.mean() == pytest.approx(d_expected, rel=0.02)
    assert abs(window.measured_diameter.mean() - d_expected) < 0.02


def test_v3_profile_still_runs():
    df = FrEDTwin(seed=1, t_end=30.0, machine="v3", fail_hold=float("inf")).run()
    assert len(df) == 300
    assert df.heater_pwm.max() <= 15
