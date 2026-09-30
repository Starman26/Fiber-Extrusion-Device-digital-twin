import math

import pytest

from twin.physics import flow, kinematics, spinline, motor, thermal, sensors


def test_nominal_point_gives_target_diameter():
    v_f = flow.feed_speed(0.35, 75.0)
    Q = flow.volumetric_flow(6.0, v_f)
    v_t = kinematics.take_up_speed(30.0, 5.0, 1.0)
    assert spinline.static_diameter(Q, v_t) == pytest.approx(1.00, abs=0.005)


def test_faster_take_up_thins_fiber():
    assert spinline.static_diameter(10.0, 20.0) < spinline.static_diameter(10.0, 10.0)


def test_mass_conservation_round_trip():
    Q, v_t = 9.9, 15.7
    d = spinline.static_diameter(Q, v_t)
    assert math.pi / 4 * d ** 2 * v_t == pytest.approx(Q)


def test_melt_efficiency_ramp():
    assert flow.melt_efficiency(90.0, 100.0, 115.0) == 0.0
    assert flow.melt_efficiency(107.5, 100.0, 115.0) == pytest.approx(0.5)
    assert flow.melt_efficiency(120.0, 100.0, 115.0) == 1.0


def test_first_order_steady_states():
    assert motor.first_order_rpm_rate(rpm=25.0, u_m=100.0, K=0.25, tau=0.15) == 0.0
    assert thermal.first_order_temperature_rate(T=121.0, u_h=8.0, K=12.0, tau=60.0, T_amb=25.0) == 0.0


def test_thermistor_round_trip():
    for T in (25.0, 80.0, 120.0):
        assert sensors.thermistor_temperature(sensors.thermistor_adc(T)) == pytest.approx(T, abs=0.5)
    assert sensors.thermistor_temperature(5) == 10.0


def test_encoder_resolution():
    assert sensors.encoder_rpm(1, 4704.0, 0.01) == pytest.approx(1.2755, abs=1e-3)


def test_arrhenius_viscosity_decreases_with_temperature():
    assert spinline.arrhenius_viscosity(400.0, 1.0, 5e4) < spinline.arrhenius_viscosity(380.0, 1.0, 5e4)
