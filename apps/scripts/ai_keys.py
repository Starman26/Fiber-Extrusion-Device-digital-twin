"""API keys of the AI providers, encrypted with Windows DPAPI for the current user.

Stored in %APPDATA%/Digital Twin Modeler/ai_keys.json; a key never leaves this
script except to its own provider during a test. A test also stores the model
ids the provider lists, for the experiment form.

    python apps/scripts/ai_keys.py status
    python apps/scripts/ai_keys.py set    < {"provider": "anthropic", "key": "...", "base_url": "..."}
    python apps/scripts/ai_keys.py clear  < {"provider": "anthropic"}
    python apps/scripts/ai_keys.py test   < {"provider": "anthropic"}

Prints one JSON object on stdout.
"""
import base64
import contextlib
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time
import urllib.error
import urllib.request

PROVIDERS = {
    "anthropic": {"label": "Anthropic", "models": "Claude", "group": "closed"},
    "openai": {"label": "OpenAI", "models": "GPT", "group": "closed",
               "base": "https://api.openai.com/v1"},
    "google": {"label": "Google", "models": "Gemini", "group": "closed"},
    "xai": {"label": "xAI", "models": "Grok", "group": "closed",
            "base": "https://api.x.ai/v1"},
    "deepseek": {"label": "DeepSeek", "models": "DeepSeek", "group": "open",
                 "base": "https://api.deepseek.com"},
    "qwen": {"label": "Alibaba Cloud", "models": "Qwen", "group": "open",
             "base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"},
    "mistral": {"label": "Mistral", "models": "Mistral", "group": "open",
                "base": "https://api.mistral.ai/v1"},
    "moonshot": {"label": "Moonshot", "models": "Kimi", "group": "open",
                 "base": "https://api.moonshot.ai/v1"},
    "local": {"label": "Local server", "models": "OpenAI-compatible (vLLM, Ollama)", "group": "local",
              "needs_url": True, "key_optional": True},
}

MAX_MODELS = 200


def _store_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Digital Twin Modeler", "ai_keys.json")


def _load():
    try:
        with open(_store_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(data):
    path = _store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    desc = ctypes.c_wchar_p("Digital Twin Modeler") if protect else None
    if not fn(ctypes.byref(blob_in), desc, None, None, None, 0x1, ctypes.byref(blob_out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def _key(entry):
    if not entry.get("blob"):
        return ""
    return _dpapi(base64.b64decode(entry["blob"]), protect=False).decode("utf-8")


def _configured(pid, entry):
    if PROVIDERS[pid].get("needs_url"):
        return bool(entry.get("base_url"))
    return bool(entry.get("blob"))


def status():
    data = _load()
    rows = []
    for pid, info in PROVIDERS.items():
        entry = data.get(pid) or {}
        rows.append({"id": pid, "label": info["label"], "models": info["models"], "group": info["group"],
                     "needs_url": bool(info.get("needs_url")), "key_optional": bool(info.get("key_optional")),
                     "loaded": _configured(pid, entry), "has_key": bool(entry.get("blob")),
                     "base_url": entry.get("base_url"), "hint": entry.get("hint"),
                     "saved_at": entry.get("saved_at"), "test": entry.get("test"),
                     "model_ids": entry.get("model_ids") or []})
    return {"ok": True, "providers": rows}


def set_key(request):
    pid = request.get("provider")
    if pid not in PROVIDERS:
        return {"ok": False, "error": "unknown provider"}
    info = PROVIDERS[pid]
    key = str(request.get("key") or "").strip()
    base_url = str(request.get("base_url") or "").strip().rstrip("/")
    if info.get("needs_url") and not base_url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Type the server URL, for example http://localhost:8000/v1"}
    if not info.get("key_optional") and len(key) < 12:
        return {"ok": False, "error": "That does not look like an API key."}
    data = _load()
    entry = {"saved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if key:
        entry["blob"] = base64.b64encode(_dpapi(key.encode("utf-8"), protect=True)).decode("ascii")
        entry["hint"] = "…" + key[-4:]
    if base_url:
        entry["base_url"] = base_url
    data[pid] = entry
    _save(data)
    return status()


def clear_key(request):
    data = _load()
    data.pop(request.get("provider"), None)
    _save(data)
    return status()


def _get_json(url, headers):
    req = urllib.request.Request(url, headers={"User-Agent": "digital-twin-modeler", **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}"), ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, exc.reason
    except urllib.error.URLError as exc:
        return None, None, str(exc.reason)
    except ValueError:
        return 200, None, "the answer was not JSON"


def _verdict(code, reason, ids):
    if code == 200:
        return True, "Key works · %d models listed." % len(ids) if ids else "Key works."
    if code in (400, 401, 403):
        return False, "Invalid key (%s)." % code
    if code is None:
        return None, "Could not reach the API: %s" % reason
    return None, "API answered %s %s." % (code, reason)


def _test_anthropic(key):
    try:
        import anthropic
    except ImportError:
        return None, "The anthropic package is not installed in this Python (pip install anthropic).", []
    client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=20.0)
    try:
        ids = [model.id for model in client.models.list(limit=100)]
    except anthropic.AuthenticationError:
        return False, "Invalid key (401).", []
    except anthropic.PermissionDeniedError:
        return False, "The key has no permission (403).", []
    except anthropic.APIConnectionError:
        return None, "Could not reach the Anthropic API.", []
    except anthropic.APIStatusError as exc:
        return None, "Anthropic API error %s." % exc.status_code, []
    return True, "Key works · %d models listed." % len(ids), ids


def _test_google(key):
    code, body, reason = _get_json("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
                                   {"x-goog-api-key": key})
    ids = [str(m.get("name", "")).replace("models/", "") for m in (body or {}).get("models", [])]
    ok, message = _verdict(code, reason, ids)
    return ok, message, ids


def _test_openai_like(base, key):
    headers = {"Authorization": "Bearer " + key} if key else {}
    code, body, reason = _get_json(base + "/models", headers)
    ids = [str(m.get("id")) for m in (body or {}).get("data", []) if m.get("id")]
    ok, message = _verdict(code, reason, ids)
    return ok, message, ids


def test_key(request):
    pid = request.get("provider")
    if pid not in PROVIDERS:
        return {"ok": False, "error": "unknown provider"}
    info = PROVIDERS[pid]
    data = _load()
    entry = data.get(pid) or {}
    if not _configured(pid, entry):
        return {"ok": False, "error": "Nothing saved for %s." % info["label"]}
    key = _key(entry)
    if pid == "anthropic":
        ok, message, ids = _test_anthropic(key)
    elif pid == "google":
        ok, message, ids = _test_google(key)
    else:
        ok, message, ids = _test_openai_like(entry.get("base_url") or info["base"], key)
    entry["test"] = {"ok": ok, "message": message, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if ok:
        entry["model_ids"] = sorted(set(ids))[:MAX_MODELS]
    data[pid] = entry
    _save(data)
    return status()


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    request = {}
    if command != "status":
        raw = sys.stdin.read().strip()
        request = json.loads(raw) if raw else {}
    commands = {"status": lambda: status(), "set": lambda: set_key(request),
                "clear": lambda: clear_key(request), "test": lambda: test_key(request)}
    run = commands.get(command)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            result = run() if run else {"ok": False, "error": "unknown command %r" % command}
        except Exception as exc:
            result = {"ok": False, "error": str(exc)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
