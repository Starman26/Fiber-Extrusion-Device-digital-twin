import pytest

from twin import FrEDTwin
from digital_twin_modeler.expressions import evaluate, symbols, ExpressionError
from digital_twin_modeler import ExpressionBlock
from twin.model_io import load_model, save_model
from digital_twin_modeler.expressions import from_python, normalize_source, to_python


def test_evaluate_basic_mathjson():
    expr = ["Sqrt", ["Divide", ["Multiply", 4, "Q"], ["Multiply", "Pi", "v"]]]
    assert evaluate(expr, {"Q": 9.9, "v": 15.7}) == pytest.approx((4 * 9.9 / (3.141592653589793 * 15.7)) ** 0.5)
    assert symbols(expr) == {"Q", "v"}
    with pytest.raises(ExpressionError):
        evaluate(["Foo", 1], {})
    with pytest.raises(ExpressionError):
        evaluate("unknown", {})


def test_definition_file_matches_hand_coded_physics():
    a = FrEDTwin(seed=1, t_end=120.0, physics="handcoded").run()
    b = FrEDTwin(seed=1, t_end=120.0).run()
    for col in ("hot_end_temperature", "rpm", "flow_rate", "take_up_speed", "spool_radius", "fiber_diameter", "filament_temperature"):
        assert (a[col] - b[col]).abs().max() < 1e-9, col


def test_validation_rejects_unknown_symbols():
    bad = {"id": "x", "inputs": ["a"], "outputs": ["y"], "params": {}, "health": {}, "state": {},
           "equations": [{"target": "y", "kind": "value", "expr": ["Add", "a", "b"]}]}
    with pytest.raises(ExpressionError):
        ExpressionBlock(bad)


def test_python_expression_round_trip():
    for src in ["pi / 4 * D_r**2 * v_f * (1 - clog)", "clip((T - T_melt) / (T_ok - T_melt), 0, 1)", "sqrt(4 * Q / (pi * max(v_t, 1e-09)))", "-a + b * (c - d)"]:
        assert to_python(from_python(src)) == src


def test_caret_is_stored_as_python_power():
    assert from_python("a^2") == ["Power", "a", 2]
    assert from_python("a^b^c") == from_python("a**(b**c)")
    assert normalize_source(" sqrt(a^2) ") == "sqrt(a**2)"


def test_save_preserves_the_typed_source(tmp_path):
    model = load_model()
    typed = "sqrt(4 * flow_rate/(pi * max(take_up_speed, 1e-9)))"
    model["blocks"][-1]["equations"][0]["source"] = "flow_rate^0.5"
    path = save_model(model, str(tmp_path / "caret.py"))
    text = open(path, encoding="utf-8").read()
    assert "flow_rate**0.5" in text
    assert "flow_rate^0.5" not in text

    model = load_model()
    model["blocks"][-1]["equations"][0]["source"] = typed
    path = save_model(model, str(tmp_path / "spacing.py"))
    text = open(path, encoding="utf-8").read()
    assert typed in text


def test_definition_render_round_trip(tmp_path):
    model = load_model()
    path = save_model(model, str(tmp_path / "definition.py"))
    source = open(path, encoding="utf-8").read()
    namespace = {}
    exec(compile(source, path, "exec"), namespace)
    rebuilt = [{**b, "equations": [{**e, "expr": from_python(e["expr"])} for e in b["equations"]]} for b in namespace["BLOCKS"]]
    for original, again in zip(model["blocks"], rebuilt):
        assert [e["expr"] for e in original["equations"]] == [e["expr"] for e in again["equations"]]
        assert original["params"] == again["params"] and original["symbols"] == again["symbols"]
