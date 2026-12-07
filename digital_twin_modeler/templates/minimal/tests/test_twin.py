"""python -m pytest      (from the project folder)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from twin.charts import build_dashboards  # noqa: E402
from twin.graph import build_graph  # noqa: E402


def run(twin, seconds, setpoint=60.0, dt=0.1):
    signals = {}
    for _ in range(int(seconds / dt)):
        signals = twin.step({"setpoint": setpoint}, dt)
    return signals


def test_the_loop_reaches_the_setpoint():
    signals = run(build_graph(), 300.0)
    assert abs(signals["measured_temperature"] - 60.0) < 0.5
    assert 0.0 < signals["duty"] < 100.0


def test_the_observer_learns_the_gain_of_the_real_system():
    """Another twin with a weaker heater plays the real system; both get the same duty."""
    real, twin = build_graph(), build_graph()
    real.blocks["heater"].params["K"] = 60.0
    dt = 0.1
    for k in range(4000):
        measured = real.step({"setpoint": 60.0}, dt)
        twin.blocks["controller"].state = dict(real.blocks["controller"].state)
        twin.set_feedback(measured_temperature=real.memory["measured_temperature"])
        twin.step({"setpoint": 60.0}, dt)
        twin.correct({"measured_temperature": measured["measured_temperature"]}, dt=dt, t=k * dt)
    assert abs(twin.blocks["heater"].params["K"] - 60.0) < 3.0


def test_the_dashboards_compile_and_read_signals_of_the_graph():
    twin = build_graph()
    signals = set(twin.step({"setpoint": 60.0}, 0.1)) | {"t"}
    for dashboard in build_dashboards().values():
        dashboard.compile()
        unknown = {name for name in dashboard.sources() if name not in signals and not name.endswith("_real")}
        assert not unknown
