"""digital_twin_modeler: twin graph wiring and Luenberger observers."""
import math

import numpy as np
import pytest

from digital_twin_modeler import (Block, GraphError, LuenbergerObserver, ParameterObserver, TwinGraph, acker,
                                  is_observable)


class Gain(Block):
    INPUTS = ("u",)
    OUTPUTS = ("v",)

    def default_params(self):
        return {"k": 2.0}

    def step(self, u, dt):
        return {"v": self.params["k"] * u["u"]}


class Lag(Block):
    """x' = (K * v - x) / tau"""
    INPUTS = ("v",)
    OUTPUTS = ("x",)

    def default_params(self):
        return {"K": 1.0, "tau": 2.0}

    def initial_state(self):
        return {"x": 0.0}

    def step(self, u, dt):
        self.state["x"] += (self.params["K"] * u["v"] - self.state["x"]) / self.params["tau"] * dt
        return {"x": self.state["x"]}


class Accumulator(Block):
    """Reads its own output of the previous step."""
    INPUTS = ("u", "total")
    OUTPUTS = ("total",)

    def step(self, u, dt):
        return {"total": u["total"] + u["u"]}


def test_graph_runs_nodes_in_order_and_infers_edges():
    graph = TwinGraph("demo").add_input("u").add_node("gain", Gain()).add_node("lag", Lag())
    twin = graph.compile()
    signals = twin.step({"u": 3.0}, 0.1)
    assert signals["v"] == 6.0 and signals["x"] == pytest.approx(0.3)
    assert ("input", "gain", "u", False) in twin.edges and ("gain", "lag", "v", False) in twin.edges


def test_feedback_reads_the_previous_step():
    twin = TwinGraph().add_input("u").add_node("acc", Accumulator()).add_feedback("total", initial=10.0).compile()
    assert twin.step({"u": 1.0}, 0.1)["total"] == 11.0
    assert twin.step({"u": 1.0}, 0.1)["total"] == 12.0
    twin.set_feedback(total=0.0)
    assert twin.step({"u": 1.0}, 0.1)["total"] == 1.0


def test_compile_rejects_bad_wiring():
    with pytest.raises(GraphError):
        TwinGraph().add_node("lag", Lag()).compile()                                    # v is never produced
    with pytest.raises(GraphError):
        TwinGraph().add_input("u").add_node("acc", Accumulator()).compile()             # loop without add_feedback
    with pytest.raises(GraphError):
        TwinGraph().add_input("u").add_node("a", Gain()).add_node("b", Gain()).compile()   # v produced twice
    with pytest.raises(GraphError, match="observer 'lag': .*no parameter 'missing'"):
        graph = TwinGraph().add_input("v").add_node("lag", Lag())
        graph.add_observer("lag", ParameterObserver("lag", "x", "missing", "x", poles=(-1.0, -0.1)))
        graph.compile()


def test_ackermann_places_the_observer_poles():
    A = [[-2.0, -0.02], [1.0, -10.0]]
    C = [[0.0, 1.0]]
    assert is_observable(A, C) and not is_observable(A, [[0.0, 0.0]])
    L = acker(A, C, (-15.0, -25.0))
    assert sorted(np.linalg.eigvals(np.array(A) - L @ np.array(C)).real) == pytest.approx([-25.0, -15.0])
    with pytest.raises(ValueError):
        acker([[-1.0, 0.0], [0.0, -2.0]], [[1.0, 0.0]], (-5.0, -6.0))                   # second state not observable


def test_dc_motor_observer_converges_from_a_bad_initial_state():
    """DC motor of the OC-DTF reference simulation: only the speed is measured, the current is estimated."""
    R_a, L_a, K_b, K_t, J, B = 1.0, 0.5, 0.01, 0.01, 0.01, 0.1
    A = np.array([[-R_a / L_a, -K_b / L_a], [K_t / J, -B / J]])
    B_mat = np.array([1.0 / L_a, 0.0])
    C = np.array([0.0, 1.0])
    observer = LuenbergerObserver(A, B_mat, C, poles=(-15.0, -25.0), x0=(0.5, 2.0))
    assert sorted(observer.error_poles.real) == pytest.approx([-25.0, -15.0])
    rng = np.random.default_rng(42)
    dt, x, errors = 1e-4, np.zeros(2), []
    for k in range(20000):
        t = k * dt
        u = 12.0 if t < 1.0 else 0.0
        y = C @ x + 0.03 * rng.standard_normal()
        errors.append(x - observer.x_hat)
        observer.step(u, y, dt)
        x = x + dt * (A @ x + B_mat * u + np.array([0.05, 0.02]) * rng.standard_normal(2))
    settled = np.array(errors[3000:])
    rms_current, rms_speed = np.sqrt((settled ** 2).mean(axis=0))
    assert rms_current < 0.15 and rms_speed < 0.02          # the current is not measured: noisier estimate
    assert np.linalg.norm(errors[-1]) < 0.05 < np.linalg.norm(errors[0])


def test_parameter_observer_gains_match_the_closed_form():
    observer = ParameterObserver("lag", "x", "K", "x", poles=(-1.0, -0.05))
    for a, e, dt in ((0.0, 0.14, 0.1), (-0.5, 3.0, 0.25)):
        phi = math.exp(a * dt)
        gamma = e * dt if a == 0 else e * (phi - 1.0) / a
        z1, z2 = math.exp(-1.0 * dt), math.exp(-0.05 * dt)
        k1, k2 = observer.gains(a, e, dt)
        assert k1 == pytest.approx(1.0 - z1 * z2 / phi) and k2 == pytest.approx((1.0 - z1) * (1.0 - z2) / gamma)
        F = np.array([[phi, gamma], [0.0, 1.0]])
        closed = F @ (np.eye(2) - np.array([[k1], [k2]]) @ np.array([[1.0, 0.0]]))
        assert sorted(np.linalg.eigvals(closed).real) == pytest.approx(sorted((z1, z2)))


def lag_twin(K, observer=None):
    graph = TwinGraph().add_input("v").add_node("lag", Lag(K=K))
    if observer is not None:
        graph.add_observer("lag", observer)
    return graph.compile()


def test_parameter_observer_recovers_state_and_parameter():
    real = lag_twin(K=1.6)
    observer = ParameterObserver("lag", "x", "K", "x", poles=(-2.0, -0.2), bounds=(0.5, 2.0))
    twin = lag_twin(K=1.0, observer=observer)
    for k in range(6000):
        v = 1.0 + 0.5 * math.sin(k * 0.01 * 0.3)
        y = real.step({"v": v}, 0.01)["x"]
        twin.step({"v": v}, 0.01)
        if k % 10 == 9:
            twin.correct({"x": y}, dt=0.1, t=k * 0.01)
    assert observer.learning
    assert twin.blocks["lag"].params["K"] == pytest.approx(1.6, rel=0.02)
    assert twin.blocks["lag"].state["x"] == pytest.approx(real.blocks["lag"].state["x"], abs=0.01)


def test_parameter_is_frozen_without_excitation_on_hold_and_out_of_bounds():
    observer = ParameterObserver("lag", "x", "K", "x", poles=(-2.0, -0.2), bounds=(0.5, 1.2), min_sensitivity=0.05)
    twin = lag_twin(K=1.0, observer=observer)
    twin.step({"v": 0.0}, 0.01)                         # no input: d(x')/dK = v / tau = 0
    twin.correct({"x": 1.0}, dt=0.1, t=0.0)
    assert not observer.learning and twin.blocks["lag"].params["K"] == 1.0
    assert twin.blocks["lag"].state["x"] > 0.0          # the state is still corrected
    observer.hold, observer.t_change = True, None
    twin.step({"v": 1.0}, 0.01)
    twin.correct({"x": 5.0}, dt=0.1, t=0.1)
    assert not observer.learning and twin.blocks["lag"].params["K"] == 1.0
    observer.hold = False
    for k in range(200):
        twin.step({"v": 1.0}, 0.01)
        twin.correct({"x": 5.0}, dt=0.1, t=1.0 + k * 0.1)
    assert twin.blocks["lag"].params["K"] == pytest.approx(1.2)    # clamped at bounds[1] * nominal
    twin.correct({"x": None}, dt=0.1, t=30.0)
    assert math.isnan(observer.innovation)


def test_observe_declares_a_parameter_observer_in_one_line():
    graph = TwinGraph().add_input("v").add_node("lag", Lag())
    graph.observe("x", corrects="lag.x", learns="K", poles=(-1.0, -0.1), needs="v", bounds=(0.5, 1.5))
    twin = graph.compile()
    observer = twin.observers["lag"]
    assert isinstance(observer, ParameterObserver) and (observer.block, observer.state, observer.param) == ("lag", "x", "K")
    assert observer.needs == "v" and observer.bounds == (0.5, 1.5)
    described = twin.describe()["observers"][0]
    assert described == {"name": "lag", "type": "ParameterObserver", "output": "x", "needs": "v", "block": "lag", "state": "x",
                         "param": "K", "corrects": "lag.x", "learns": "lag.K", "poles": [-1.0, -0.1]}
    twin.observe("x", corrects="lag.x", learns="lag.K", poles=(-2.0, -0.2), name="fast")       # bound at once
    assert set(twin.observers) == {"lag", "fast"} and twin.observers["fast"].poles == (-2.0, -0.2)
    twin.observe("x", corrects="lag.x", learns="lag.K", poles=(-3.0, -0.3))                     # replaces "lag"
    assert twin.observers["lag"].poles == (-3.0, -0.3)


@pytest.mark.parametrize("call, message", [
    (dict(corrects="lag", learns="K", poles=(-1, -0.1)), 'corrects must look like "block.name"'),
    (dict(corrects="lag.x", learns="other.K", poles=(-1, -0.1)), "names another block"),
    (dict(corrects="lag.x", learns="K", poles=(1, -0.1)), "two negative numbers"),
    (dict(corrects="lag.x", learns="K", poles=(-1, -0.1), nonsense=1), "nonsense"),
    (dict(corrects="lag.x", learns="missing", poles=(-1, -0.1)), "no parameter 'missing'"),
    (dict(corrects="lagg.x", learns="K", poles=(-1, -0.1)), "no block 'lagg'"),
])
def test_observe_says_what_is_wrong(call, message):
    graph = TwinGraph().add_input("v").add_node("lag", Lag())
    with pytest.raises(GraphError, match=message):
        graph.observe("x", **call).compile()
