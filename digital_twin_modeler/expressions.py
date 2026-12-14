"""Safe evaluator for MathJSON expressions and conversion to/from restricted Python expressions. No eval, no code execution."""
import ast
import math

__all__ = ["ExpressionError", "evaluate", "from_python", "normalize_source", "symbols", "to_python"]

CONSTANTS = {"Pi": math.pi, "ExponentialE": math.e, "True": 1.0, "False": 0.0}


def _clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


FUNCTIONS = {
    "Add": lambda *a: sum(a),
    "Subtract": lambda a, b: a - b,
    "Multiply": lambda *a: math.prod(a),
    "Divide": lambda a, b: a / b,
    "Negate": lambda a: -a,
    "Power": lambda a, b: a ** b,
    "Square": lambda a: a * a,
    "Sqrt": math.sqrt,
    "Root": lambda a, n: a ** (1.0 / n),
    "Exp": math.exp,
    "Ln": math.log,
    "Log": lambda a, b=10.0: math.log(a, b),
    "Abs": abs,
    "Sin": math.sin,
    "Cos": math.cos,
    "Min": min,
    "Max": max,
    "Clamp": _clamp,
    "Rational": lambda a, b: a / b,
    "Delimiter": lambda a: a,
    "Sequence": lambda a: a,
}


class ExpressionError(ValueError):
    pass


def evaluate(node, env: dict) -> float:
    """Evaluates a MathJSON node with the values in env (symbol name -> number)."""
    if isinstance(node, bool):
        return float(node)
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, str):
        if node in env:
            return float(env[node])
        if node in CONSTANTS:
            return CONSTANTS[node]
        try:
            return float(node)
        except ValueError:
            raise ExpressionError(f"unknown symbol '{node}'") from None
    if isinstance(node, dict):
        if "num" in node:
            return float(node["num"])
        if "sym" in node:
            return evaluate(node["sym"], env)
        if "fn" in node:
            return evaluate(node["fn"], env)
        raise ExpressionError(f"unsupported node {node}")
    if isinstance(node, list) and node:
        head, args = node[0], node[1:]
        if head not in FUNCTIONS:
            raise ExpressionError(f"unsupported function '{head}'")
        return FUNCTIONS[head](*(evaluate(a, env) for a in args))
    raise ExpressionError(f"unsupported node {node!r}")


def symbols(node) -> set:
    """All symbol names referenced by an expression."""
    if isinstance(node, str):
        return set() if node in CONSTANTS else {node}
    if isinstance(node, dict):
        return symbols(node.get("sym", node.get("fn", [])))
    if isinstance(node, list):
        return set().union(*(symbols(a) for a in node[1:])) if len(node) > 1 else set()
    return set()


PY_FUNCTIONS = {"sqrt": "Sqrt", "exp": "Exp", "log": "Ln", "ln": "Ln", "abs": "Abs", "min": "Min", "max": "Max", "clip": "Clamp",
                "sin": "Sin", "cos": "Cos"}
PY_CONSTANTS = {"pi": "Pi", "e": "ExponentialE"}
BINARY = {ast.Add: "Add", ast.Sub: "Subtract", ast.Mult: "Multiply", ast.Div: "Divide", ast.Pow: "Power"}


def normalize_source(source: str) -> str:
    """Replace ^ (MATLAB power) with **."""
    return source.replace("^", "**").strip()


def from_python(source: str):
    """Restricted Python arithmetic to MathJSON: + - * / ** (or ^), known functions, names, numbers."""
    source = normalize_source(source)
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"invalid expression '{source}': {exc.msg}") from None
    return _convert(tree.body)


def _convert(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        return PY_CONSTANTS.get(node.id, node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return ["Negate", _convert(node.operand)]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _convert(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        return [BINARY[type(node.op)], _convert(node.left), _convert(node.right)]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in PY_FUNCTIONS and not node.keywords:
        return [PY_FUNCTIONS[node.func.id], *(_convert(a) for a in node.args)]
    raise ExpressionError(f"unsupported syntax: {ast.dump(node)[:60]}")


_PY_NAMES = {"Sqrt": "sqrt", "Exp": "exp", "Ln": "log", "Abs": "abs", "Min": "min", "Max": "max", "Clamp": "clip",
             "Sin": "sin", "Cos": "cos"}


def to_python(node, min_prec: int = 0) -> str:
    """Serializes MathJSON back to a Python expression string."""
    if isinstance(node, bool):
        return "1" if node else "0"
    if isinstance(node, (int, float)):
        return repr(node) if not isinstance(node, float) or not node.is_integer() else str(int(node)) if abs(node) < 1e15 else repr(node)
    if isinstance(node, str):
        return {"Pi": "pi", "ExponentialE": "e"}.get(node, node)
    if isinstance(node, dict):
        return to_python(node.get("num", node.get("sym", node.get("fn"))), min_prec)
    head, args = node[0], node[1:]

    def wrap(text, prec):
        return f"({text})" if prec < min_prec else text

    if head == "Add":
        return wrap(" + ".join(to_python(a, 1) for a in args), 1)
    if head == "Subtract":
        return wrap(f"{to_python(args[0], 1)} - {to_python(args[1], 2)}", 1)
    if head == "Multiply":
        return wrap(" * ".join(to_python(a, 2) for a in args), 2)
    if head in ("Divide", "Rational"):
        return wrap(f"{to_python(args[0], 2)} / {to_python(args[1], 3)}", 2)
    if head == "Negate":
        return wrap(f"-{to_python(args[0], 3)}", 3)
    if head == "Power":
        return wrap(f"{to_python(args[0], 5)}**{to_python(args[1], 4)}", 4)
    if head == "Square":
        return wrap(f"{to_python(args[0], 5)}**2", 4)
    if head in ("Delimiter", "Sequence") and len(args) == 1:
        return to_python(args[0], min_prec)
    if head in _PY_NAMES:
        return f"{_PY_NAMES[head]}({', '.join(to_python(a) for a in args)})"
    raise ExpressionError(f"cannot serialize '{head}'")
