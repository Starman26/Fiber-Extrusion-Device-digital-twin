"""Agent skeletons, their knowledge search and the tool loop, without a model or a machine."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "apps", "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agent_loop  # noqa: E402
import agent_skeleton  # noqa: E402
import rag  # noqa: E402
import workflow  # noqa: E402
import workflow_run  # noqa: E402
from test_workflow import EXAMPLE, StubShadow  # noqa: E402


def test_the_example_skeletons_are_valid():
    rows = {row["id"]: row for row in agent_skeleton.listing()}
    for sid in ("baseline", "machine_only", "twin_tools", "twin_machine_tools", "knowledge_twin"):
        assert sid in rows and rows[sid]["errors"] == [], (sid, rows.get(sid))
    agent, errors = agent_skeleton.load("knowledge_twin")
    assert errors == [] and agent["id"] == "knowledge_twin" and agent["rag"]["mode"] == "tool"
    assert agent_skeleton.load("no_such_agent")[0] is None
    assert agent_skeleton.find("../workflows/x") == (None, None)


def test_skeleton_validation_names_the_problems():
    errors = agent_skeleton.validate({"name": "", "info": ["ig"], "tools": {"image": True, "radar": True},
                                      "rag": {"folder": "../outside", "mode": "both", "k": 0}, "max_steps": 99})
    text = " | ".join(errors)
    for part in ("name:", "info:", "tools:", "max_steps:"):
        assert part in text, text
    assert agent_skeleton.validate({"name": "x", "tools": {"image": True}}) == ["tools.image: no camera frames are recorded with the runs yet"]
    assert any("rag.folder" in e for e in agent_skeleton.validate({"name": "x", "rag": {"folder": "../outside"}}))
    assert any("rag.mode" in e for e in agent_skeleton.validate({"name": "x", "rag": {"folder": "k", "mode": "both"}}))


def test_the_knowledge_search_ranks_the_matching_file_first(tmp_path):
    (tmp_path / "feed.md").write_text("# Feed slip\n\nThe filament slips in the feed gear; extrusion drops and the diameter thins.\n", encoding="utf-8")
    (tmp_path / "heater.md").write_text("# Heater\n\nA weak heater lowers the temperature and the melt gets stiff.\n", encoding="utf-8")
    (tmp_path / "_answers.md").write_text("feed slip feed slip diameter thins", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"\x89PNG")
    kb = rag.Knowledge(str(tmp_path))
    assert kb.files() == ["feed.md", "heater.md"]
    found = kb.search("the diameter thins and extrusion drops", k=2)
    assert found[0]["source"] == "feed.md" and found[0]["score"] > (found[1]["score"] if len(found) > 1 else 0)
    assert rag.Knowledge(str(tmp_path / "missing")).search("anything") == []


class FakeChat:
    """A chat model that asks for one tool, then answers; records what it was sent."""

    def __init__(self):
        self.sent = []
        self.tools = None

    def bind_tools(self, specs):
        self.tools = specs
        return self

    def invoke(self, messages):
        from langchain_core.messages import AIMessage
        self.sent.append(list(messages))
        if len(self.sent) == 1:
            return AIMessage(content="", tool_calls=[{"name": "twin_rows", "args": {"seconds": 30}, "id": "c1"},
                                                     {"name": "nope", "args": {}, "id": "c2"}],
                             usage_metadata={"input_tokens": 10, "output_tokens": 3, "total_tokens": 13})
        return AIMessage(content=json.dumps({"fault": "feed_slip", "confidence": 0.7}),
                         usage_metadata={"input_tokens": 20, "output_tokens": 5, "total_tokens": 25})


def test_the_tool_loop_calls_the_tools_and_returns_the_last_answer(monkeypatch):
    chat = FakeChat()
    monkeypatch.setattr(agent_loop, "chat_model", lambda provider, model, max_tokens: chat)
    seen = []
    tool = agent_loop.Tool("twin_rows", "rows", {"type": "object", "properties": {"seconds": {"type": "number"}}},
                           lambda a: seen.append(a) or "t_s,diameter_mm_twin\n1,0.35")
    out = agent_loop.run_agent("openai", "m", "sys", "what failed?", [tool])
    assert json.loads(out["text"])["fault"] == "feed_slip"
    assert seen == [{"seconds": 30}] and [c["name"] for c in out["calls"]] == ["twin_rows", "nope"]
    assert "no tool nope" in out["calls"][1]["result"]
    assert chat.tools[0]["function"]["name"] == "twin_rows"
    assert out["usage"] == {"input_tokens": 30, "output_tokens": 8} and out["steps"] == 1
    tool_messages = [m for m in chat.sent[1] if m.type == "tool"]
    assert [m.tool_call_id for m in tool_messages] == ["c1", "c2"]


def test_the_tool_loop_stops_after_max_steps(monkeypatch):
    from langchain_core.messages import AIMessage

    class Loops(FakeChat):
        def invoke(self, messages):
            self.sent.append(list(messages))
            if messages[-1].type == "human" and messages[-1].content == agent_loop.FINAL:
                return AIMessage(content='{"fault": "none"}')
            return AIMessage(content="", tool_calls=[{"name": "t", "args": {}, "id": "c%d" % len(self.sent)}])

    chat = Loops()
    monkeypatch.setattr(agent_loop, "chat_model", lambda provider, model, max_tokens: chat)
    out = agent_loop.run_agent("openai", "m", "s", "u", [agent_loop.Tool("t", "d", {"type": "object", "properties": {}}, lambda a: "x")], max_steps=3)
    assert len(out["calls"]) == 3 and out["steps"] == 3 and json.loads(out["text"]) == {"fault": "none"}


def test_skeleton_agents_get_their_tools_and_never_the_hidden_columns(tmp_path):
    definition, _ = workflow.load(EXAMPLE)
    agent_step = next(s for s in definition["steps"] if s["type"] == "agent")
    agent_step["agents"] = [{"agent": "twin_machine_tools"}, {"agent": "baseline", "provider": "fake", "label": "plain"},
                           {"agent": "knowledge_twin"}]
    assert workflow.validate(definition) == []
    run = workflow_run.Run(definition, str(tmp_path), emit=lambda obj: None)
    assert run.load_skeletons() == []
    run.shadow = StubShadow()
    run.trigger = {"reason": "anomaly", "t": 119.9, "latency_s": 59.9}
    run.faults_list = [{"id": "feed_slip", "label": "Feed slip"}]
    configs = run.agent_configs(agent_step)
    assert [c["label"] for c in configs] == ["1 · twin_machine_tools · fake", "plain", "3 · knowledge_twin · fake"]
    assert configs[0]["info"] == ["fault_catalog", "machine_info"]
    assert [t.name for t in run.tools(configs[0])] == ["machine_columns", "machine_rows", "twin_residuals", "twin_rows"]
    assert run.tools(configs[1]) == [] and "tools" not in run.system(configs[1]).lower().split("answer")[0]
    assert [t.name for t in run.tools(configs[2])] == ["twin_residuals", "twin_rows", "search_knowledge"]

    run.do_agent(9, agent_step)
    first = run.agents[0]
    assert [c["name"] for c in first["calls"]] == ["machine_columns", "machine_rows", "twin_residuals", "twin_rows"]
    everything = json.dumps([c["result"] for a in run.agents for c in a["calls"]]) + json.dumps([a["user"] for a in run.agents])
    for hidden in ("ig_mm_latest", "fault_twin", "fault_id", '"label"', "feed_slip\\n"):
        assert hidden not in everything, hidden
    machine = json.loads(first["calls"][0]["result"])
    assert "diameter_mm" in machine and "fiber_diameter_mm_twin" not in machine
    assert first["calls"][3]["result"].splitlines()[0].startswith("t_s,")
    assert "diameter_mm," not in first["calls"][3]["result"].splitlines()[0] + ","
    assert run.agents[1]["calls"] == [] and run.agents[1]["tools"] == []

    run.injected = [{"kind": "feed_slip", "id": 1, "start_t": 60.0, "end_t": 150.0}]
    run.shadow.faults = []
    run.shadow.lock = __import__("threading").Lock()
    run.do_evaluate(11, {"type": "evaluate"})
    rows = run.verdict["agents"]
    assert [r["architecture"] for r in rows] == ["twin_machine_tools", "baseline", "knowledge_twin"]
    assert [r["calls"] for r in rows] == [4, 0, 3]


def test_a_workflow_naming_a_missing_skeleton_is_refused_before_the_machine(tmp_path):
    definition, _ = workflow.load(EXAMPLE)
    agent_step = next(s for s in definition["steps"] if s["type"] == "agent")
    agent_step["agents"] = [{"agent": "not_there"}]
    run = workflow_run.Run(definition, str(tmp_path), emit=lambda obj: None)
    assert any("not_there" in e for e in run.load_skeletons())
