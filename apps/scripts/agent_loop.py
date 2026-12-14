"""An agent with tools: one LangChain chat client per provider and the tool-call loop, with the keys of ai_keys.py.

    from agent_loop import Tool, run_agent
    out = run_agent("anthropic", "claude-sonnet-5-5", system, user, [Tool("twin_residuals", "...", schema, fn)])
    out -> {"text", "usage": {"input_tokens", "output_tokens"}, "calls": [{"step", "name", "args", "result"}], "steps"}

The pattern of ORION's llm_factory (src/agent/utils/llm_factory.py) and its automation loop (bind_tools, then
tool_calls answered with ToolMessage until the model answers in text), without ORION's settings or approvals: the
tools here only read a frozen snapshot. No retries inside: the runner retries llm.RETRYABLE errors itself.
"fake" calls every tool once with no arguments and answers llm's fixed JSON, to rehearse a workflow without a model.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import llm  # noqa: E402

MAX_STEPS = 8            # model turns with tool calls before it must answer
RESULT_CHARS = 6000      # longest tool result handed back to the model
FINAL = "Answer now with the JSON object only; no more tools."


class Tool:
    """A function the agent may call: name, description, JSON schema of its arguments, fn(args) -> str | dict."""

    def __init__(self, name, description, parameters, fn):
        self.name, self.description, self.parameters, self.fn = name, description, parameters, fn

    def spec(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}

    def call(self, args):
        try:
            out = self.fn(args or {})
        except Exception as exc:  # noqa: BLE001
            out = {"error": "%s: %s" % (type(exc).__name__, exc)}
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        return text[:RESULT_CHARS] + (" …(cut)" if len(text) > RESULT_CHARS else "")


def chat_model(provider, model, max_tokens):
    """The LangChain chat client of a provider, with its saved key (and base URL)."""
    key, base = llm.credentials(provider)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model, api_key=key, max_tokens=int(max_tokens),
                             default_request_timeout=llm.TIMEOUT_S, max_retries=0)
    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model, google_api_key=key, max_output_tokens=int(max_tokens),
                                      timeout=llm.TIMEOUT_S, max_retries=0)
    if not base:
        raise llm.LLMError("no base URL for %s" % provider)
    from langchain_openai import ChatOpenAI
    if provider == "openai":
        return ChatOpenAI(model=model, api_key=key, base_url=base, max_tokens=int(max_tokens),
                          timeout=llm.TIMEOUT_S, max_retries=0)
    # the other OpenAI-compatible servers take max_tokens, not OpenAI's max_completion_tokens
    return ChatOpenAI(model=model, api_key=key or "none", base_url=base, extra_body={"max_tokens": int(max_tokens)},
                      timeout=llm.TIMEOUT_S, max_retries=0)


def _status(exc):
    """HTTP status of a provider SDK error, when it has one."""
    for name in ("status_code", "status", "code"):
        value = getattr(exc, name, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) else None


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content
                       if not isinstance(p, dict) or p.get("type") in (None, "text"))
    return str(content or "")


def _invoke(client, messages):
    try:
        return client.invoke(messages)
    except llm.LLMError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise llm.LLMError("%s: %s" % (type(exc).__name__, exc), status=_status(exc)) from exc


def _add_usage(total, response):
    meta = getattr(response, "usage_metadata", None) or {}
    total["input_tokens"] += int(meta.get("input_tokens") or 0)
    total["output_tokens"] += int(meta.get("output_tokens") or 0)


def run_agent(provider, model, system, user, tools=(), max_tokens=800, max_steps=MAX_STEPS):
    """The final answer text after at most max_steps turns of tool calls; raises llm.LLMError when a call fails."""
    tools = list(tools)
    calls = []
    if provider == "fake":
        for tool in tools:
            calls.append({"step": 1, "name": tool.name, "args": {}, "result": tool.call({})})
        text, _ = llm.complete("fake", model, system, user, max_tokens)
        return {"text": text, "usage": {"input_tokens": 0, "output_tokens": 0}, "calls": calls, "steps": 1 if tools else 0}

    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    client = chat_model(provider, model, max_tokens)
    bound = client.bind_tools([t.spec() for t in tools]) if tools else client
    by_name = {t.name: t for t in tools}
    usage = {"input_tokens": 0, "output_tokens": 0}
    messages = [SystemMessage(content=system), HumanMessage(content=user)]
    for step in range(1, max_steps + 1):
        response = _invoke(bound, messages)
        _add_usage(usage, response)
        messages.append(response)
        if not getattr(response, "tool_calls", None):
            return {"text": _text(response.content), "usage": usage, "calls": calls, "steps": step - 1}
        for call in response.tool_calls:
            tool = by_name.get(call.get("name"))
            result = tool.call(call.get("args")) if tool else json.dumps({"error": "no tool %s" % call.get("name")})
            calls.append({"step": step, "name": call.get("name"), "args": call.get("args") or {}, "result": result})
            messages.append(ToolMessage(content=result, tool_call_id=call.get("id") or call.get("name")))
    messages.append(HumanMessage(content=FINAL))
    response = _invoke(bound, messages)          # still bound: providers reject tool history without the tools
    _add_usage(usage, response)
    return {"text": _text(response.content), "usage": usage, "calls": calls, "steps": max_steps}
