"""Agent workflows: the schema, the model-answer parser and the runner's pieces that need no machine."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "apps", "scripts"))

import llm  # noqa: E402
import workflow  # noqa: E402
import workflow_run  # noqa: E402

EXAMPLE = os.path.join(ROOT, "examples", "workflows", "feed_slip_fake.json")


def test_the_example_workflow_is_valid():
    definition, errors = workflow.load(EXAMPLE)
    assert errors == []
    assert [s["type"] for s in definition["steps"]][0] == "connect"


def test_validation_names_the_problems():
    bad = {"name": "", "agent": {"provider": "anthropic"},
           "steps": [{"type": "set", "values": {"nope": 1}}, {"type": "agent"}, {"type": "wait"},
                     {"type": "inject", "fault": "", "after_s": 0}, {"type": "trigger"}, {"type": "nothing"}]}
    errors = workflow.validate(bad)
    assert "name: give the workflow a name" in errors
    assert "agent.model: the model id is required" in errors
    assert "steps[0]: the first step must be connect" in errors
    assert "steps: an agent step needs a trigger step before it" in errors
    assert any(e.startswith("steps[0].values.nope") for e in errors)
    assert "steps[2].seconds, until or steady is required" in errors
    assert "steps[3].fault: id from the fault list" in errors
    assert "steps[3].after_s: 1..3600" in errors
    assert "steps[4].after_fault_s, anomaly or timeout_s is required" in errors
    assert any(e.startswith("steps[5].type") for e in errors)
    assert workflow.validate("x") == ["the workflow must be a JSON object"]


def test_the_answer_parser_finds_the_json_object():
    assert llm.parse_json('Sure. {"fault": "feed_slip", "action": {"set": {"motor_setpoint_rpm": 30}}} done') == \
        {"fault": "feed_slip", "action": {"set": {"motor_setpoint_rpm": 30}}}
    assert llm.parse_json("no json here") is None
    assert llm.parse_json("{broken} {\"ok\": 1}") == {"ok": 1}


def test_the_fake_provider_answers_the_fault_named_by_the_environment(monkeypatch):
    monkeypatch.setenv("TWIN_FAKE_FAULT", "fan_degraded")
    text, usage = llm.complete("fake", "", "system", "user")
    assert json.loads(text)["fault"] == "fan_degraded"
    assert usage == {"input_tokens": 0, "output_tokens": 0}


class StubShadow:
    """Rows of a run where the diameter drops at t = 60 and ig_* / fault columns exist."""

    def __init__(self):
        self.meta = {"ok": True, "meta": {"device": "FrED 3.0"}}
        self.rows = []
        for i in range(0, 1200):
            t = i / 10.0
            row = {"t_s": t, "diameter_mm": 0.35 if t < 60 else 0.25, "fiber_diameter_mm_twin": 0.35,
                   "innovation_mm": 0.0 if t < 60 else -0.1, "ig_mm_latest": 0.34, "fault": "feed_slip", "fault_twin": "feed_slip",
                   "fault_id": 1, "label": "x"}
            self.rows.append((t, row))

    def window(self, seconds, before=None):
        end = before if before is not None else self.rows[-1][0]
        return [(t, r) for t, r in self.rows if end - seconds <= t <= end]


def test_the_agent_context_hides_the_truth_and_shows_the_residual_change(tmp_path):
    definition, _ = workflow.load(EXAMPLE)
    run = workflow_run.Run(definition, str(tmp_path), emit=lambda obj: None)
    run.shadow = StubShadow()
    run.trigger = {"reason": "anomaly", "t": 119.9, "latency_s": 59.9}
    run.faults_list = [{"id": "feed_slip", "label": "Feed slip"}]
    run.inputs = {"motor_setpoint_rpm": 40}
    agent_step = next(s for s in definition["steps"] if s["type"] == "agent")
    run.do_agent(9, agent_step)
    user = run.agent["user"]
    for hidden in ("ig_", "fault_twin", "fault_id", ",fault", "label"):
        assert hidden not in user
    assert "feed_slip: Feed slip" in user
    assert "motor_setpoint_rpm" in user
    residuals = run._residuals(60)
    assert residuals["innovation_mm"]["last_window_mean"] == -0.1
    assert residuals["innovation_mm"]["earlier_window_mean"] == 0.0
    telemetry = run._telemetry(60)
    assert telemetry.splitlines()[0].startswith("t_s,diameter_mm,fiber_diameter_mm_twin,innovation_mm")
    assert len(telemetry.splitlines()) <= workflow_run.MAX_POINTS + 2
    run.injected = [{"kind": "feed_slip", "id": 1, "start_t": 60.0, "end_t": 150.0}]
    run.shadow.faults = []
    run.shadow.lock = __import__("threading").Lock()
    run.do_evaluate(11, {"type": "evaluate"})
    assert run.verdict["correct"] is True and run.verdict["said"] == "feed_slip"


def test_the_validate_command_answers_the_app():
    import subprocess
    script = os.path.join(ROOT, "apps", "scripts", "workflow.py")
    request = json.dumps({"definition": {"name": "x", "agent": {"provider": "fake"}, "steps": [{"type": "wait", "seconds": 1}]}})
    out = subprocess.run([sys.executable, script, "validate"], input=request, capture_output=True, text=True, timeout=60)
    answer = json.loads(out.stdout.strip().splitlines()[-1])
    assert answer["ok"] is False
    assert answer["errors"] == ["steps[0]: the first step must be connect"]
    assert answer["steps"] == ["wait"]


def test_a_stop_ends_the_run_and_still_closes_before_the_record(tmp_path):
    definition = {"name": "stop", "agent": {"provider": "fake"}, "save_cloud": False,
                  "steps": [{"type": "connect", "host": "127.0.0.1"}, {"type": "wait", "seconds": 60}]}
    events = []
    run = workflow_run.Run(definition, str(tmp_path), emit=events.append)
    order = []
    run.do_connect = lambda i, step: None
    run.fault_list = lambda: []
    run.close = lambda: order.append("close")
    real_finish = run.finish
    run.finish = lambda ok, error="": (order.append("finish"), real_finish(ok, error))[1]
    run.abort.set()
    result = run.run()
    assert result["ok"] is False and result["error"] == "stopped by the user"
    assert order == ["close", "finish"]
    assert any(e.get("status") == "stopped" for e in events)
