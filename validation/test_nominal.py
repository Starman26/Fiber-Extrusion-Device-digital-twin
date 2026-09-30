"""Nominal behaviour with V3.0 gains and measured/assumed geometry.

Two firmware limitations are expected and asserted: the temperature loop settles below the setpoint
(integral clamp +-50 with Ki = 0.05 gives at most 2.5 PWM of integral action) and the PD diameter loop
(Ki = 0) cannot track the take-up speed increase caused by the growing spool radius (r0 = 5 mm).
"""
import pytest

from twin import FrEDTwin


@pytest.fixture(scope="module")
def nominal():
    return FrEDTwin(seed=1, t_end=400.0).run()


def test_temperature_settles_near_setpoint(nominal):
    steady = nominal[nominal.t > 150]
    assert 110.0 < steady.hot_end_temperature.mean() < 125.0
    assert steady.heater_pwm.max() < 15


def test_diameter_reaches_setpoint_after_startup(nominal):
    window = nominal[(nominal.t > 60) & (nominal.t < 150)]
    assert abs(window.fiber_diameter.mean() - 1.00) < 0.05


def test_motor_not_saturated(nominal):
    assert nominal[nominal.t > 60].motor_pwm.max() < 250


def test_firmware_sign_makes_diameter_loop_unstable():
    df = FrEDTwin(seed=1, t_end=250.0, diameter_sign=1.0).run()
    assert df.attrs["fail_t"] is not None
    assert df.target_rpm.iloc[-1] > 30.0 and df.fiber_diameter.iloc[-1] < 0.90


def test_pd_loop_drifts_as_spool_fills(nominal):
    early = nominal[(nominal.t > 80) & (nominal.t < 120)].fiber_diameter.mean()
    late = nominal[nominal.t > nominal.t.iloc[-1] - 20.0].fiber_diameter.mean()
    assert nominal.spool_radius.iloc[-1] > nominal.spool_radius.iloc[0] + 1.0
    assert late < early - 0.03
