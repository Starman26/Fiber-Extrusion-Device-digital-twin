import pytest

from twin.faults import Fault


class _Dummy:
    def __init__(self, nominal):
        self.health = {"p": nominal}


@pytest.mark.parametrize("a,b,d0", [(a, b, d0) for a in (0.001, 0.003) for b in (1.4, 1.6) for d0 in (0.0, 0.01)])
@pytest.mark.parametrize("nominal,value", [(1.0, 0.3), (0.0, 0.8)])
def test_saxena_fault_is_monotonic_from_nominal_to_value(a, b, d0, nominal, value):
    blocks = {"x": _Dummy(nominal)}
    f = Fault("x", "p", t_start=100.0, value=value, mode="saxena", a=a, b=b, d0=d0)
    sign = 1.0 if value > nominal else -1.0
    history = []
    for k in range(0, 100 + 250 * 60, 5):
        f.apply(blocks, float(k))
        history.append(blocks["x"].health["p"])
    after = history[20:]
    assert all(v == nominal for v in history[:20])
    assert all(sign * (b_ - a_) >= 0.0 for a_, b_ in zip(after, after[1:]))
    assert after[-1] == pytest.approx(value)


def test_ramp_reaches_value_at_duration():
    blocks = {"x": _Dummy(0.0)}
    f = Fault("x", "p", t_start=10.0, value=0.8, mode="ramp", duration=100.0)
    f.apply(blocks, 60.0)
    assert blocks["x"].health["p"] == pytest.approx(0.4)
    f.apply(blocks, 500.0)
    assert blocks["x"].health["p"] == pytest.approx(0.8)
