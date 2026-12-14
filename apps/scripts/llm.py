"""One completion from a chat model, with the keys saved by apps/scripts/ai_keys.py. Standard library only.

    from apps.scripts import llm
    text, usage = llm.complete("anthropic", "claude-sonnet-5-5", system, user, max_tokens=800)

Providers: anthropic (Messages API), google (generateContent), the OpenAI-compatible ones of ai_keys.PROVIDERS
(openai, xai, deepseek, qwen, mistral, moonshot, local) and "fake", which answers a fixed JSON for tests
(TWIN_FAKE_FAULT names the fault it claims).
"""
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ai_keys  # noqa: E402

TIMEOUT_S = 120.0


class LLMError(RuntimeError):
    """A failed call; status is the HTTP code when the provider answered one."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


# The provider is busy or limiting the rate: worth trying the same call again after a wait
RETRYABLE = (429, 503, 529)


def credentials(provider) -> tuple:
    """(key, base_url) saved for the provider; raises LLMError when nothing is saved."""
    if provider == "fake":
        return "", ""
    info = ai_keys.PROVIDERS.get(provider)
    if info is None:
        raise LLMError("unknown provider %s" % provider)
    entry = ai_keys._load().get(provider) or {}
    if not ai_keys._configured(provider, entry):
        raise LLMError("no API key saved for %s: add it in the app (AI view, keys)" % info["label"])
    return ai_keys._key(entry), entry.get("base_url") or info.get("base", "")


def _post(url, headers, body):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "digital-twin-modeler", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise LLMError("HTTP %s from %s: %s" % (exc.code, url.split("/")[2], detail), status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise LLMError("cannot reach %s: %s" % (url.split("/")[2], exc.reason)) from exc
    except ValueError as exc:
        raise LLMError("the answer was not JSON") from exc


def _fake(user):
    fault = os.environ.get("TWIN_FAKE_FAULT", "feed_slip")
    answer = {"fault": fault, "confidence": 0.5,
              "evidence": "fake provider: no model was called (%d characters of context)" % len(user),
              "action": {"text": "Check the filament feed and raise the extruder speed until the diameter recovers."}}
    return json.dumps(answer), {"input_tokens": 0, "output_tokens": 0}


def complete(provider, model, system, user, max_tokens=800) -> tuple:
    """(text, usage) of one answer."""
    if provider == "fake":
        return _fake(user)
    key, base = credentials(provider)
    if provider == "anthropic":
        body = {"model": model, "max_tokens": int(max_tokens), "system": system,
                "messages": [{"role": "user", "content": user}]}
        out = _post("https://api.anthropic.com/v1/messages",
                    {"x-api-key": key, "anthropic-version": "2023-06-01"}, body)
        text = "".join(part.get("text", "") for part in out.get("content", []) if part.get("type") == "text")
        return text, out.get("usage", {})
    if provider == "google":
        body = {"system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"maxOutputTokens": int(max_tokens)}}
        out = _post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                    {"x-goog-api-key": key}, body)
        parts = ((out.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts), out.get("usageMetadata", {})
    if not base:
        raise LLMError("no base URL for %s" % provider)
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    body["max_completion_tokens" if provider == "openai" else "max_tokens"] = int(max_tokens)
    headers = {"Authorization": "Bearer " + key} if key else {}
    out = _post(base.rstrip("/") + "/chat/completions", headers, body)
    choices = out.get("choices") or [{}]
    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content, out.get("usage", {})


def parse_json(text):
    """The first JSON object in a model answer, or None."""
    start = text.find("{")
    while start >= 0:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    return None
