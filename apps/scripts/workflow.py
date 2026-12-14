"""Agent workflows: a JSON file that says how a run on the FrED goes, step by step, and what the agent is told.

    {"name": "feed_slip_fake", "version": 1, "machine": "fred3",
     "agent": {"provider": "anthropic", "model": "claude-sonnet-5-5"},
     "steps": [
       {"type": "connect", "host": "127.0.0.1", "port": 5555, "permit": {"control": true, "faults": true}},
       (or {"type": "connect", "via": "mcp", "device": "fred3-lab-1", ...}: through your ORION account)
       {"type": "set", "values": {"target_temperature_C": 100, "motor_setpoint_rpm": 40}},
       {"type": "loops", "on": ["fans", "temperature", "spooler"], "max_s": 900},
       {"type": "wait", "seconds": 25},
       {"type": "wait", "until": {"column": "temperature_filtered_C", "min": 92}, "max_s": 300},
       {"type": "wait", "steady": {"column": "diameter_mm", "band": 0.08, "for_s": 10}, "max_s": 90},
       {"type": "phase", "phase": "extrusion_ok", "note": "workflow"},
       {"type": "inject", "fault": "feed_slip", "after_s": 20, "jitter_s": 10, "duration_s": 90, "twin": true, "physical": true},
       {"type": "trigger", "after_fault_s": 30, "anomaly": {"column": "innovation_mm", "threshold": 0.03, "hold_s": 5}, "timeout_s": 180},
       {"type": "agent", "message": "Something failed. Identify the fault and propose a fix.", "info": ["telemetry_window", "twin_residuals", "fault_catalog", "machine_info", "inputs"], "window_s": 60},
       (or with "agents": [{"provider": "openai", "model": "...", "info": [...], "window_s": 30, "message": "...", "label": "..."}, ...]:
        "agent": the id of an agent skeleton (apps/scripts/agent_skeleton.py), its architecture with this model;
        up to 30, asked at once on the same rows, at most "per_provider" calls at a time to one provider (default 5);
        what one leaves out comes from the workflow's agent and the step)
       {"type": "act", "mode": "propose", "allowed": ["motor_setpoint_rpm", "extrusion_motor_rpm"]},   ("agent": n, 1 = first: the one whose action counts)
       {"type": "evaluate"},
       {"type": "disconnect", "stop_machine": true}]}

validate(definition) returns the problems as a list of strings (empty when the workflow is runnable);
load(path) reads and validates a file. apps/scripts/workflow_run.py plays one.

    python apps/scripts/workflow.py validate < {"definition": {...}}   -> {"ok", "errors": [...]}
"""
import json
import re
import sys

STEP_TYPES = ("connect", "set", "loops", "wait", "phase", "inject", "trigger", "agent", "act", "evaluate", "disconnect")
INFO_BLOCKS = ("telemetry_window", "twin_residuals", "fault_catalog", "machine_info", "inputs")
LOOPS = ("fans", "temperature", "spooler", "extruder")
PHASES = ("waiting", "extrusion_ok", "fiber_broke", "insufficient_material", "other")
SETPOINTS = ("target_temperature_C", "extrusion_motor_rpm", "motor_setpoint_rpm", "fan_duty_pct", "target_diameter_mm")
ACT_MODES = ("propose", "apply", "none")
MAX_AGENTS = 30           # agents of one agent step, asked in parallel
PER_PROVIDER = 5          # calls at a time to one provider; the rest wait their turn (rate limits)
AGENT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")   # agent skeleton ids, agent_skeleton.ID
VIAS = ("ip", "mcp")   # connect: straight to the Pi, or through ORION (twin/saiph.py)
PROVIDERS = ("anthropic", "openai", "google", "xai", "deepseek", "qwen", "mistral", "moonshot", "local", "fake")

DEFAULT_MESSAGE = ("Something went wrong on the fiber extrusion device during the last minute. Identify which fault it is "
                   "and propose one corrective action.")


def _num(value, lo=None, hi=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return (lo is None or value >= lo) and (hi is None or value <= hi)


def validate(definition) -> list:
    errors = []
    if not isinstance(definition, dict):
        return ["the workflow must be a JSON object"]
    if not str(definition.get("name", "")).strip():
        errors.append("name: give the workflow a name")
    agent = definition.get("agent", {})
    if not isinstance(agent, dict):
        errors.append("agent: must be an object {provider, model}")
        agent = {}
    elif agent.get("provider") not in PROVIDERS:
        errors.append("agent.provider: one of %s" % ", ".join(PROVIDERS))
    elif agent.get("provider") != "fake" and not str(agent.get("model", "")).strip():
        errors.append("agent.model: the model id is required")
    steps = definition.get("steps")
    if not isinstance(steps, list) or not steps:
        return errors + ["steps: at least one step"]
    types = [s.get("type") if isinstance(s, dict) else None for s in steps]
    if types[0] != "connect":
        errors.append("steps[0]: the first step must be connect")
    if types.count("connect") > 1:
        errors.append("steps: only one connect step")
    if "agent" in types and "trigger" not in types[:types.index("agent")]:
        errors.append("steps: an agent step needs a trigger step before it")
    if "evaluate" in types and "agent" not in types[:types.index("evaluate")]:
        errors.append("steps: evaluate needs an agent step before it")
    if "act" in types and "agent" in types:
        agents = steps[types.index("agent")].get("agents") or [{}]
        n = steps[types.index("act")].get("agent", 1)
        if isinstance(agents, list) and not (isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(agents)):
            errors.append("steps[%d].agent: which agent acts, 1..%d" % (types.index("act"), len(agents)))
    for i, step in enumerate(steps):
        where = "steps[%d]" % i
        if not isinstance(step, dict):
            errors.append(where + ": must be an object")
            continue
        kind = step.get("type")
        if kind not in STEP_TYPES:
            errors.append("%s.type: one of %s" % (where, ", ".join(STEP_TYPES)))
            continue
        errors.extend(where + "." + e for e in _validate_step(kind, step))
    return errors


def _validate_agent(agent) -> list:
    """One entry of an agent step's "agents"; a missing provider means the workflow's agent."""
    if not isinstance(agent, dict):
        return ["must be an object {agent, provider, model, info, window_s, message, label}"]
    e = []
    if "agent" in agent and not (isinstance(agent["agent"], str) and AGENT_ID.match(agent["agent"])):
        e.append("agent: the id of an agent skeleton (apps/scripts/agent_skeleton.py)")
    elif "agent" in agent:
        import agent_skeleton   # imports this module
        if agent_skeleton.find(agent["agent"])[0] is None:
            e.append("agent: no agent %s in the Agents tab (agents/ of the project or examples/agents)" % agent["agent"])
    if "provider" in agent:
        if agent["provider"] not in PROVIDERS:
            e.append("provider: one of %s" % ", ".join(PROVIDERS))
        elif agent["provider"] != "fake" and not str(agent.get("model", "")).strip():
            e.append("model: the model id is required")
    info = agent.get("info", [])
    if not isinstance(info, list) or any(x not in INFO_BLOCKS for x in info):
        e.append("info: list of %s" % ", ".join(INFO_BLOCKS))
    if "window_s" in agent and not _num(agent["window_s"], 5, 3600):
        e.append("window_s: 5..3600")
    for key in ("message", "label"):
        if key in agent and not isinstance(agent[key], str):
            e.append("%s: text" % key)
    if "max_tokens" in agent and not _num(agent["max_tokens"], 100, 8000):
        e.append("max_tokens: 100..8000")
    return e


def _validate_step(kind, step) -> list:
    e = []
    if kind == "connect":
        via = step.get("via", "ip")
        if via not in VIAS:
            e.append("via: one of %s" % ", ".join(VIAS))
        elif via == "mcp":
            if not str(step.get("device", "")).strip():
                e.append("device: the FrED of your ORION account (e.g. fred3-lab-1)")
        elif not str(step.get("host", "")).strip():
            e.append("host: IP of the FrED (127.0.0.1 for the fake one)")
        if "port" in step and not _num(step["port"], 1, 65535):
            e.append("port: 1..65535")
        if "permit" in step and not isinstance(step["permit"], dict):
            e.append("permit: {control, faults}")
    elif kind == "set":
        values = step.get("values")
        if not isinstance(values, dict) or not values:
            e.append("values: {setpoint: number}")
        else:
            for k, v in values.items():
                if k not in SETPOINTS:
                    e.append("values.%s: one of %s" % (k, ", ".join(SETPOINTS)))
                elif not _num(v):
                    e.append("values.%s: must be a number" % k)
    elif kind == "loops":
        on = step.get("on")
        if not isinstance(on, list) or not on or any(x not in LOOPS for x in on):
            e.append("on: list of %s" % ", ".join(LOOPS))
        if "max_s" in step and not _num(step["max_s"], 10, 7200):
            e.append("max_s: 10..7200")
    elif kind == "wait":
        if "seconds" not in step and "steady" not in step and "until" not in step:
            e.append("seconds, until or steady is required")
        until = step.get("until")
        if until is not None:
            if not isinstance(until, dict) or not str(until.get("column", "")).strip() or ("min" not in until and "max" not in until):
                e.append("until: {column, min and/or max}")
            elif any(k in until and not _num(until[k]) for k in ("min", "max")):
                e.append("until.min / until.max: numbers")
        if "seconds" in step and not _num(step["seconds"], 0, 7200):
            e.append("seconds: 0..7200")
        steady = step.get("steady")
        if (steady is not None or until is not None) and not _num(step.get("max_s", 600), 1, 7200):
            e.append("max_s: 1..7200")
        if steady is not None:
            if not isinstance(steady, dict) or not str(steady.get("column", "")).strip():
                e.append("steady: {column, band, for_s}")
            else:
                if not _num(steady.get("band"), 0):
                    e.append("steady.band: width of the band the signal must stay in")
                if not _num(steady.get("for_s", 10), 1):
                    e.append("steady.for_s: seconds inside the band")
    elif kind == "phase":
        if step.get("phase") not in PHASES:
            e.append("phase: one of %s" % ", ".join(PHASES))
    elif kind == "inject":
        if not str(step.get("fault", "")).strip():
            e.append("fault: id from the fault list")
        if not _num(step.get("after_s", 20), 1, 3600):
            e.append("after_s: 1..3600")
        if not _num(step.get("jitter_s", 0), 0, 3600):
            e.append("jitter_s: 0..3600")
        if not _num(step.get("duration_s", 120), 5, 7200):
            e.append("duration_s: 5..7200")
    elif kind == "trigger":
        if "after_fault_s" not in step and "anomaly" not in step and "timeout_s" not in step:
            e.append("after_fault_s, anomaly or timeout_s is required")
        if "after_fault_s" in step and not _num(step["after_fault_s"], 0, 7200):
            e.append("after_fault_s: 0..7200")
        anomaly = step.get("anomaly")
        if anomaly is not None:
            if not isinstance(anomaly, dict) or not str(anomaly.get("column", "")).strip() or not _num(anomaly.get("threshold"), 0):
                e.append("anomaly: {column, threshold, hold_s}")
            elif not _num(anomaly.get("hold_s", 5), 0):
                e.append("anomaly.hold_s: seconds above the threshold")
        if "timeout_s" in step and not _num(step["timeout_s"], 1, 7200):
            e.append("timeout_s: 1..7200")
    elif kind == "agent":
        info = step.get("info", list(INFO_BLOCKS))
        if not isinstance(info, list) or any(x not in INFO_BLOCKS for x in info):
            e.append("info: list of %s" % ", ".join(INFO_BLOCKS))
        if "window_s" in step and not _num(step["window_s"], 5, 3600):
            e.append("window_s: 5..3600")
        if "message" in step and not isinstance(step["message"], str):
            e.append("message: text")
        agents = step.get("agents")
        if agents is not None:
            if "per_provider" in step and not (isinstance(step["per_provider"], int) and _num(step["per_provider"], 1, MAX_AGENTS)):
                e.append("per_provider: calls at a time to one provider, 1..%d" % MAX_AGENTS)
            if not isinstance(agents, list) or not 1 <= len(agents) <= MAX_AGENTS:
                e.append("agents: a list of 1..%d agents" % MAX_AGENTS)
            else:
                for n, agent in enumerate(agents):
                    e.extend("agents[%d].%s" % (n, x) for x in _validate_agent(agent))
    elif kind == "act":
        if step.get("mode", "propose") not in ACT_MODES:
            e.append("mode: one of %s" % ", ".join(ACT_MODES))
        allowed = step.get("allowed", [])
        if not isinstance(allowed, list) or any(x not in SETPOINTS for x in allowed):
            e.append("allowed: list of %s" % ", ".join(SETPOINTS))
    elif kind == "disconnect":
        if "stop_machine" in step and not isinstance(step["stop_machine"], bool):
            e.append("stop_machine: true or false")
    return e


def load(path) -> tuple:
    """(definition, errors) from a JSON file."""
    try:
        with open(path, encoding="utf-8") as fh:
            definition = json.load(fh)
    except OSError as exc:
        return None, ["cannot read %s: %s" % (path, exc)]
    except ValueError as exc:
        return None, ["%s is not valid JSON: %s" % (path, exc)]
    return definition, validate(definition)


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "validate"
    if command != "validate":
        print(json.dumps({"ok": False, "error": "unknown command %s" % command}))
        return
    try:
        request = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps({"ok": False, "errors": ["the request is not valid JSON"]}))
        return
    definition = request.get("definition", request) if isinstance(request, dict) else request
    errors = validate(definition)
    print(json.dumps({"ok": not errors, "errors": errors, "steps": [s.get("type") for s in definition.get("steps", [])] if isinstance(definition, dict) and isinstance(definition.get("steps"), list) else []}))


if __name__ == "__main__":
    main()
