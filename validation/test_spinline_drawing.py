"""The fiber exists only while the spool pulls it: starting the extrusion before the spool must not make the twin's
diameter climb towards the d_max cap (it reached 1.4-2 mm in the Digital Twin view before the drawing gate)."""
import pytest

from twin import FrEDTwin
from twin.physics import spinline

GUI_START = {"temperature_setpoint": 0, "temperature_kp": 1, "temperature_ki": 0.001, "temperature_kd": 0.05,
             "heater_mode": "off", "heater_pwm": 0, "rpm_setpoint": 0, "motor_kp": 0.5, "motor_ki": 0.5, "motor_kd": 0.05,
             "motor_mode": "off", "motor_pwm": 0, "feed_rpm": 0, "fan_pwm": 0, "diameter_setpoint": 0}
HEAT = {"temperature_setpoint": 98, "heater_mode": "closed"}
SPOOL = {"rpm_setpoint": 30, "motor_mode": "closed"}


def run(steps, physics="model", t_end=700.0):
    twin = FrEDTwin(seed=1, t_end=t_end, fail_hold=float("inf"), machine="mit", physics=physics,
                    schedule=[{"t": t, "set": s} for t, s in steps])
    return twin.run()


def test_drawing_gate():
    assert spinline.drawing(0.0) == 0.0
    assert spinline.drawing(3.0) == pytest.approx(0.5)
    assert spinline.drawing(24.0) == 1.0


@pytest.mark.parametrize("physics", ["model", "handcoded"])
def test_extrusion_without_spool_gives_no_fiber(physics):
    df = run([(0, GUI_START), (5, HEAT), (300, {"feed_rpm": 0.2})], physics)
    assert df["fiber_diameter"].max() < 0.01


@pytest.mark.parametrize("physics", ["model", "handcoded"])
def test_start_order_does_not_matter(physics):
    spool_first = run([(0, GUI_START), (5, HEAT), (300, SPOOL), (330, {"feed_rpm": 0.2})], physics)
    feed_first = run([(0, GUI_START), (5, HEAT), (300, {"feed_rpm": 0.2}), (340, SPOOL)], physics)
    # no overshoot above the steady diameter when the spool starts late, and the same final value either way
    steady = spool_first["fiber_diameter"].iloc[-1]
    assert feed_first["fiber_diameter"].max() < 1.1 * steady
    assert feed_first["fiber_diameter"].iloc[-1] == pytest.approx(steady, rel=0.02)
