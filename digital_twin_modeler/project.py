"""twin.json: the file that makes a folder a twin project, and its validation.

    {"name": "my-twin",
     "graph": "twin.graph:build_graph",            module:function returning a TwinGraph or a CompiledGraph (required)
     "dashboards": "twin.charts:build_dashboards", module:function returning {name: Dashboard}
     "args": {"machine": "mit"},                   passed to both (only the arguments each one takes)
     "runner": "twin.run:run",                     function(**args, **run) -> {column: list} or rows
     "run": {"t_end": 600},                        arguments of the runner
     "shadow": "twin.shadow:main",                 function(argv) -> exit code: dtm shadow, the twin next to the real system
     "observers": {                                added to the compiled graph, or replacing the one of that name
       "heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "K2", "poles": [-0.2, -0.005],
                  "needs": "heater_pwm", "bounds": [0.5, 2.0], "settle_s": 60},      -> graph.observe(...)
       "diameter": {"use": "twin.observers:DiameterObserver", "args": {"tau_fast": 3.0}}}}   -> any Observer

Without "runner", dtm run steps the graph: "run": {"dt": s, "t_end": s, "inputs": {signal: value}}.
"""
import difflib
import re

__all__ = ["KEYS", "OBSERVER_KEYS", "PROJECT_FILE", "ProjectError", "suggestion", "validate_config"]

PROJECT_FILE = "twin.json"
KEYS = ("name", "graph", "dashboards", "runner", "args", "run", "shadow", "observers")
ENTRIES = ("graph", "dashboards", "runner", "shadow")
STEP_KEYS = ("dt", "t_end", "inputs")
OBSERVER_KEYS = ("output", "corrects", "learns", "poles", "needs", "bounds", "min_sensitivity", "settle_s", "valid", "filter_s",
                 "use", "args")
ENTRY = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")


class ProjectError(Exception):
    """A project that cannot be loaded or run as it is. The message is what dtm prints."""


def suggestion(name: str, known) -> str:
    """"; did you mean 'x'?" for the closest known name, or ""."""
    close = difflib.get_close_matches(str(name), [str(k) for k in known], n=1, cutoff=0.6)
    return f"; did you mean '{close[0]}'?" if close else ""


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_config(config) -> tuple:
    """(errors, warnings) of a twin.json already parsed. Errors stop dtm; warnings are printed and it goes on."""
    if not isinstance(config, dict):
        return [f"{PROJECT_FILE} must be a JSON object, got {type(config).__name__}"], []
    errors, warnings = [], []
    for key in config:
        if key not in KEYS:
            warnings.append(f'unknown key "{key}" is ignored{suggestion(key, KEYS)}')
    if "graph" not in config:
        errors.append('"graph" is missing: the function that builds the twin, e.g. "twin.graph:build_graph"')
    for key in ENTRIES:
        if key in config and not (isinstance(config[key], str) and ENTRY.match(config[key])):
            errors.append(f'"{key}" must look like "package.module:function", got {config[key]!r}')
    if "name" in config and not isinstance(config["name"], str):
        errors.append(f'"name" must be text, got {config["name"]!r}')
    for key in ("args", "run"):
        if key in config and not isinstance(config[key], dict):
            errors.append(f'"{key}" must be an object, got {type(config[key]).__name__}')
    observers = config.get("observers")
    if "observers" in config and not isinstance(observers, dict):
        errors.append(f'"observers" must be an object {{name: {{...}}}}, got {type(observers).__name__}')
    elif isinstance(observers, dict):
        for name, spec in observers.items():
            where = f'"observers": "{name}"'
            if not isinstance(spec, dict):
                errors.append(f"{where} must be an object, got {type(spec).__name__}")
                continue
            for key in spec:
                if key not in OBSERVER_KEYS:
                    warnings.append(f'{where}: unknown key "{key}" is ignored{suggestion(key, OBSERVER_KEYS)}')
            if "use" in spec:
                if not (isinstance(spec["use"], str) and ENTRY.match(spec["use"])):
                    errors.append(f'{where}: "use" must look like "package.module:function", got {spec["use"]!r}')
                if "args" in spec and not isinstance(spec["args"], dict):
                    errors.append(f'{where}: "args" must be an object, got {type(spec["args"]).__name__}')
                continue
            for key in ("output", "corrects", "learns"):
                if not isinstance(spec.get(key), str) or not spec.get(key):
                    errors.append(f'{where}: "{key}" is missing or not text (an observer is "output", "corrects", "learns" '
                                  f'and "poles", or "use" with "args")')
            if isinstance(spec.get("corrects"), str) and spec["corrects"].count(".") != 1:
                errors.append(f'{where}: "corrects" must look like "block.state", got {spec["corrects"]!r}')
            poles = spec.get("poles")
            if not (isinstance(poles, list) and len(poles) == 2 and all(_number(p) and p < 0 for p in poles)):
                errors.append(f'{where}: "poles" must be two negative numbers [state pole, parameter pole], got {poles!r}')
            if "needs" in spec and not isinstance(spec["needs"], str):
                errors.append(f'{where}: "needs" must be the name of an actuator signal, got {spec["needs"]!r}')
    run = config.get("run")
    if isinstance(run, dict):
        for key in ("dt", "t_end"):
            if key in run and not (_number(run[key]) and run[key] > 0):
                errors.append(f'"run": "{key}" must be a positive number of seconds, got {run[key]!r}')
        if "runner" not in config:
            for key in run:
                if key not in STEP_KEYS:
                    warnings.append(f'"run": unknown key "{key}" is ignored without a "runner"{suggestion(key, STEP_KEYS)}'
                                    ' (graph inputs go in "inputs")')
            inputs = run.get("inputs", {})
            if not isinstance(inputs, dict):
                errors.append(f'"run": "inputs" must be an object {{signal: value}}, got {type(inputs).__name__}')
            else:
                for signal, value in inputs.items():
                    if not _number(value):
                        errors.append(f'"run": input "{signal}" must be a number, got {value!r}')
    return errors, warnings
