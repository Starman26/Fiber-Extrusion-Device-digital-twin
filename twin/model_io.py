"""Reads twin/model_definition.py into a model dict (MathJSON) and writes a model dict back as Python source."""
import importlib
import os

from digital_twin_modeler.expressions import from_python, normalize_source, to_python

DEFINITION_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_definition.py")

HEADER = '''"""Editable physics of the FrED digital twin (source of truth).

Equations are Python expressions over block symbols. rate: target += expr * dt. delay: expr from `delay` s ago.
symbols maps Python names to LaTeX.

Heater and DC motor: level 1, Work Station 8 MIT FrED (2026-10-05, validation/data/exp1_thermal_fit.json,
exp2b_motor_fit.json). Spinline: level 1, IG-028 run 2026-10-22. Rest: level 0.
Sources: "identified <exp>", "firmware", "measured" (by hand), "estimated" (from firmware constants), "assumed".
"""


def p(value, unit, source):
    return {"value": value, "unit": unit, "source": source}


def eq(target, expr, kind="value", delay=None):
    out = {"target": target, "kind": kind, "expr": expr}
    if delay is not None:
        out["delay"] = delay
    return out


BLOCKS = [
'''


def load_model() -> dict:
    """Model dict with equations as MathJSON, built from the current model_definition.py."""
    import twin.model_definition as definition
    importlib.reload(definition)
    blocks = []
    for block in definition.BLOCKS:
        copy = {k: v for k, v in block.items() if k != "equations"}
        copy["state"] = {k: from_python(str(v)) for k, v in block.get("state", {}).items()}
        copy["equations"] = [{**e, "source": e["expr"], "expr": from_python(e["expr"])} for e in block["equations"]]
        blocks.append(copy)
    return {"version": 1, "blocks": blocks}


def _py(value):
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_py(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_py(k)}: {_py(v)}" for k, v in value.items()) + "}"
    raise TypeError(type(value))


def _params(params: dict) -> str:
    items = [f'"{name}": p({_py(v["value"])}, {_py(v["unit"])}, {_py(v["source"])})' for name, v in params.items()]
    return "{" + ", ".join(items) + "}"


def _state(state: dict) -> str:
    return "{" + ", ".join(f'"{k}": {_py(to_python(v) if not isinstance(v, str) else v)}' for k, v in state.items()) + "}"


def bind_sources(model: dict) -> dict:
    """Normalize each typed source and reparse its MathJSON."""
    for block in model["blocks"]:
        for equation in block.get("equations", []):
            source = equation.get("source")
            if isinstance(source, str) and source.strip():
                equation["source"] = normalize_source(source)
                equation["expr"] = from_python(equation["source"])
    return model


def _equation(e: dict) -> str:
    expr = e["source"] if isinstance(e.get("source"), str) and e["source"].strip() else to_python(e["expr"])
    kind = "" if e.get("kind", "value") == "value" else f', kind="{e["kind"]}"'
    delay = f', delay={_py(e["delay"])}' if e.get("delay") is not None else ""
    return f'            eq({_py(e["target"])}, {_py(expr)}{kind}{delay}),\n'


def render(model: dict) -> str:
    out = [HEADER]
    for b in model["blocks"]:
        out.append("    {\n")
        out.append(f'        "id": {_py(b["id"])},\n')
        out.append(f'        "title": {_py(b["title"])},\n')
        out.append(f'        "inputs": {_py(b["inputs"])},\n')
        out.append(f'        "outputs": {_py(b["outputs"])},\n')
        out.append(f'        "symbols": {_py(b.get("symbols", {}))},\n')
        out.append(f'        "params": {_params(b.get("params", {}))},\n')
        out.append(f'        "health": {_py(b.get("health", {}))},\n')
        out.append(f'        "health_range": {_py(b.get("health_range", {}))},\n')
        out.append(f'        "state": {_state(b.get("state", {}))},\n')
        out.append('        "equations": [\n')
        out.extend(_equation(e) for e in b["equations"])
        out.append("        ],\n")
        out.append("    },\n")
    out.append("]\n")
    return "".join(out)


def save_model(model: dict, path: str = DEFINITION_PATH) -> str:
    bind_sources(model)
    source = render(model)
    compile(source, path, "exec")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(source)
    return path
