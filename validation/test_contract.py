import pytest

from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)

BLOCKS = [FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder, Spool, Fans, FilamentTemperature, Spinline, Camera]
SAMPLE = {"feed_rpm": 0.35, "feed_speed": 0.35, "hot_end_temperature": 120.0, "t": 0.0, "heater_pwm": 8,
          "motor_pwm": 120.0, "rpm": 30.0, "fiber_diameter": 0.9, "fan_pwm": 10.0, "fan_level": 0.04,
          "flow_rate": 9.9, "take_up_speed": 15.7, "filament_temperature": 100.0}


class RecordingDict(dict):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.read = set()

    def __getitem__(self, k):
        self.read.add(k)
        return super().__getitem__(k)


def in_range(v, rng):
    lo, hi = rng
    return (lo is None or v >= lo) and (hi is None or v <= hi)


@pytest.mark.parametrize("cls", BLOCKS)
def test_step_reads_only_declared_inputs_and_returns_declared_outputs(cls):
    u = RecordingDict({k: SAMPLE[k] for k in cls.INPUTS})
    y = cls().step(u, 0.01)
    assert u.read <= set(cls.INPUTS)
    assert set(y) == set(cls.OUTPUTS)


@pytest.mark.parametrize("cls", BLOCKS)
def test_empty_input_raises(cls):
    with pytest.raises(KeyError):
        cls().step({}, 0.01)


@pytest.mark.parametrize("cls", BLOCKS)
def test_health_declared_and_nominal_in_range(cls):
    blk = cls()
    assert set(blk.health) == set(cls.HEALTH_RANGE)
    for k, v in blk.health.items():
        assert in_range(v, cls.HEALTH_RANGE[k]), (cls.__name__, k, v)


def test_unknown_override_is_rejected():
    with pytest.raises(KeyError):
        Heater(not_a_param=1.0)
