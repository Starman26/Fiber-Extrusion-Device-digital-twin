"""A Block whose physics is defined by data: equations in MathJSON evaluated in order at every step."""
from collections import deque

from digital_twin_modeler.block import Block, _copy
from digital_twin_modeler.expressions import evaluate, symbols, ExpressionError

__all__ = ["ExpressionBlock", "definition_params"]


class ExpressionBlock(Block):
    """definition: {id, inputs, outputs, params, health, health_range, state, equations}.

    Equation: {"target", "kind", "expr" (MathJSON)}.
    value: target = expr. rate: target += expr * dt. delay: target = expr from `delay` s ago
    (number or param name, rounded to steps of dt). rate and delay targets must be states.
    """

    def __init__(self, definition: dict, **overrides):
        self.definition = definition
        self.INPUTS = tuple(definition["inputs"])
        self.OUTPUTS = tuple(definition["outputs"])
        self.HEALTH_RANGE = {k: tuple(v) for k, v in definition.get("health_range", {}).items()}
        self.delays = {}
        super().__init__(**overrides)
        self.validate()

    def default_params(self):
        return dict(definition_params(self.definition))

    def default_health(self):
        return dict(self.definition.get("health", {}))

    def initial_state(self):
        env = {**self.params, **self.health}
        return {k: evaluate(v, env) for k, v in self.definition.get("state", {}).items()}

    def reset(self):
        super().reset()
        self.delays = {}

    def snapshot(self):
        return {**super().snapshot(), "delays": _copy(self.delays)}

    def restore(self, snapshot):
        super().restore(snapshot)
        self.delays = _copy(snapshot["delays"])

    def validate(self):
        known = set(self.INPUTS) | set(self.params) | set(self.health) | set(self.state) | {"dt"}
        for eq in self.definition["equations"]:
            missing = symbols(eq["expr"]) - known
            if missing:
                raise ExpressionError(f"{self.definition['id']}: '{eq['target']}' uses unknown symbols {sorted(missing)}")
            if eq["kind"] in ("rate", "delay") and eq["target"] not in self.state:
                raise ExpressionError(f"{self.definition['id']}: {eq['kind']} target '{eq['target']}' is not a state")
            if eq["kind"] == "delay":
                delay = eq.get("delay")
                if not isinstance(delay, (int, float)) and delay not in self.params:
                    raise ExpressionError(f"{self.definition['id']}: delay of '{eq['target']}' must be a number or a parameter name")
            known.add(eq["target"])
        for out in self.OUTPUTS:
            if out not in known:
                raise ExpressionError(f"{self.definition['id']}: output '{out}' is never computed")

    def _delayed(self, target: str, value: float, delay: float, dt: float) -> float:
        steps = int(round(delay / dt))
        if steps <= 0:
            return value
        buffer = self.delays.get(target)
        if buffer is None or buffer.maxlen != steps:
            buffer = deque([self.state[target]] * steps, maxlen=steps)
            self.delays[target] = buffer
        out = buffer[0]
        buffer.append(value)
        return out

    def step(self, u, dt):
        env = {**self.params, **self.health, **self.state, "dt": dt}
        env.update({k: u[k] for k in self.INPUTS})
        for eq in self.definition["equations"]:
            value = evaluate(eq["expr"], env)
            if eq["kind"] == "rate":
                self.state[eq["target"]] += value * dt
                env[eq["target"]] = self.state[eq["target"]]
            elif eq["kind"] == "delay":
                delay = eq["delay"]
                delay = delay if isinstance(delay, (int, float)) else env[delay]
                out = self._delayed(eq["target"], value, delay, dt)
                self.state[eq["target"]] = out
                env[eq["target"]] = out
            else:
                env[eq["target"]] = value
                if eq["target"] in self.state:
                    self.state[eq["target"]] = value
        return {k: env[k] for k in self.OUTPUTS}


def definition_params(definition: dict) -> dict:
    return {k: (v["value"] if isinstance(v, dict) else v) for k, v in definition.get("params", {}).items()}
