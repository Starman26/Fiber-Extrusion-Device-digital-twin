"""Agent skeletons: an agent's architecture (role, context, knowledge, tools) without its model, so a workflow can
run the same architecture with several LLMs. One JSON file per agent, its id the file name:
<project>/agents/<id>.json, then examples/agents/<id>.json.

    {"name": "Twin + knowledge", "description": "...",
     "system": "extra role and method text, before the fixed answer format",
     "message": "what the trigger tells it (empty: the agent step's)",
     "info": ["twin_residuals", "fault_catalog"], "window_s": 60,
     "rag": {"folder": "knowledge/fred", "k": 4, "mode": "context" | "tool"},
     "tools": {"physical": true, "dt": true, "image": false},
     "max_steps": 6}

info: the blocks of workflow.INFO_BLOCKS put in the first message. rag: text files (.md, .txt, .json, .csv) of a
folder of the project, searched with BM25 (apps/scripts/rag.py); "context" puts the best k chunks in the first
message, "tool" gives the agent search_knowledge. tools: physical reads the machine's rows, dt the twin and its
residuals (workflow_run.py), always up to the trigger; image needs recorded camera frames, not there yet.

    python apps/scripts/agent_skeleton.py list                      -> {"ok", "agents": [{id, source, name, ...}]}
    python apps/scripts/agent_skeleton.py validate < {"agent": {...}} -> {"ok", "errors": [...]}
    python apps/scripts/agent_skeleton.py knowledge < {"folder": "knowledge/fred"} -> {"ok", "path", "files", "chunks"}
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import rag  # noqa: E402
import workflow  # noqa: E402
from apps.scripts.twin_project import PROJECT  # noqa: E402

TOOLS = ("physical", "dt", "image")
UNAVAILABLE_TOOLS = {"image": "no camera frames are recorded with the runs yet"}
RAG_MODES = ("context", "tool")
MAX_STEPS = 20
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def folders():
    """(source, folder) where skeletons are looked up, in order."""
    return [("project", os.path.join(PROJECT, "agents")), ("examples", os.path.join(ROOT, "examples", "agents"))]


def validate(agent) -> list:
    if not isinstance(agent, dict):
        return ["the agent must be an object"]
    e = []
    if not str(agent.get("name", "")).strip():
        e.append("name: a short name")
    for key in ("description", "system", "message"):
        if key in agent and not isinstance(agent[key], str):
            e.append("%s: text" % key)
    info = agent.get("info", [])
    if not isinstance(info, list) or any(x not in workflow.INFO_BLOCKS for x in info):
        e.append("info: list of %s" % ", ".join(workflow.INFO_BLOCKS))
    if "window_s" in agent and not workflow._num(agent["window_s"], 5, 3600):
        e.append("window_s: 5..3600")
    rag = agent.get("rag")
    if rag is not None:
        if not isinstance(rag, dict) or not str(rag.get("folder", "")).strip():
            e.append("rag: {folder, k, mode} with the folder of the knowledge files")
        else:
            if "k" in rag and not (isinstance(rag["k"], int) and workflow._num(rag["k"], 1, 20)):
                e.append("rag.k: chunks retrieved, 1..20")
            if rag.get("mode", "context") not in RAG_MODES:
                e.append("rag.mode: one of %s" % ", ".join(RAG_MODES))
            if os.path.isabs(str(rag["folder"])) or ".." in str(rag["folder"]).replace("\\", "/").split("/"):
                e.append("rag.folder: a folder inside the project")
    tools = agent.get("tools", {})
    if not isinstance(tools, dict) or any(k not in TOOLS or not isinstance(v, bool) for k, v in tools.items()):
        e.append("tools: {%s: true or false}" % ", ".join(TOOLS))
    else:
        e.extend("tools.%s: %s" % (k, why) for k, why in UNAVAILABLE_TOOLS.items() if tools.get(k))
    if "max_steps" in agent and not (isinstance(agent["max_steps"], int) and workflow._num(agent["max_steps"], 1, MAX_STEPS)):
        e.append("max_steps: model turns with tools, 1..%d" % MAX_STEPS)
    return e


def knowledge_folder(folder):
    """The knowledge folder of a skeleton: inside the project, else inside this repo (the examples' knowledge)."""
    inside = os.path.join(PROJECT, folder)
    return inside if os.path.isdir(inside) else os.path.join(ROOT, folder)


def find(agent_id):
    """(path, source) of a skeleton id, or (None, None)."""
    if not ID.match(str(agent_id or "")):
        return None, None
    for source, folder in folders():
        path = os.path.join(folder, agent_id + ".json")
        if os.path.isfile(path):
            return path, source
    return None, None


def load(agent_id):
    """(skeleton, errors). The skeleton carries its id and source."""
    path, source = find(agent_id)
    if path is None:
        return None, ["no agent %r in %s" % (agent_id, " or ".join(f for _, f in folders()))]
    try:
        with open(path, encoding="utf-8") as fh:
            agent = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, ["%s: %s" % (path, exc)]
    errors = validate(agent)
    if isinstance(agent, dict):
        agent = {**agent, "id": agent_id, "source": source}
    return agent, errors


def listing():
    seen, rows = set(), []
    for source, folder in folders():
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            stem, ext = os.path.splitext(name)
            if ext != ".json" or stem in seen or not ID.match(stem):
                continue
            agent, errors = load(stem)
            if agent is None:
                continue
            seen.add(stem)
            rows.append({"id": stem, "source": source, "name": agent.get("name", stem),
                         "description": agent.get("description", ""), "tools": agent.get("tools", {}),
                         "rag": bool(agent.get("rag")), "errors": errors})
    return rows


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "list"
    if command == "list":
        out = {"ok": True, "agents": listing(), "folder": folders()[0][1]}
    elif command == "validate":
        request = json.loads(sys.stdin.read() or "{}")
        errors = validate(request.get("agent"))
        out = {"ok": not errors, "errors": errors}
    elif command == "knowledge":
        folder = str(json.loads(sys.stdin.read() or "{}").get("folder") or "")
        bad = validate({"name": "x", "rag": {"folder": folder}}) if folder.strip() else ["no folder"]
        if bad:
            out = {"ok": False, "error": "; ".join(bad)}
        else:
            kb = rag.Knowledge(knowledge_folder(folder))
            out = {"ok": True, "path": kb.folder, "exists": os.path.isdir(kb.folder), "files": kb.files(), "chunks": len(kb.docs)}
    else:
        out = {"ok": False, "error": "unknown command %s" % command}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
