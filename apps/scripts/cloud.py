"""The app's Supabase project from Python, with the same URL and publishable key the app uses (apps/gui/.env.local).

    from apps.scripts import cloud
    cloud.configured()                 -> bool
    cloud.select("faults", "enabled=eq.true&order=sort")   -> list of rows
    cloud.insert("workflow_runs", row) -> the inserted row

Reads SUPABASE_URL / SUPABASE_KEY from the environment first, then VITE_SUPABASE_URL / VITE_SUPABASE_PUBLISHABLE_KEY
from apps/gui/.env.local and .env. No dependency beyond the standard library.
"""
import json
import os
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_FILES = (os.path.join(ROOT, "apps", "gui", ".env.local"), os.path.join(ROOT, "apps", "gui", ".env"))
TIMEOUT_S = 8.0


class CloudError(RuntimeError):
    pass


def _env_files():
    found = {}
    for path in ENV_FILES:
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    found.setdefault(key.strip(), value.strip().strip('"').strip("'"))
        except OSError:
            continue
    return found


def settings() -> tuple:
    """(url, key) or ("", "") when the app has no Supabase configured."""
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_KEY", "")
    if not url or not key:
        env = _env_files()
        url = url or env.get("VITE_SUPABASE_URL", "")
        key = key or env.get("VITE_SUPABASE_PUBLISHABLE_KEY", "") or env.get("VITE_SUPABASE_ANON_KEY", "")
    return url.rstrip("/"), key


def configured() -> bool:
    url, key = settings()
    return bool(url and key)


def _request(method, table, query="", body=None, prefer=None):
    url, key = settings()
    if not url or not key:
        raise CloudError("Supabase is not configured (VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in apps/gui/.env.local)")
    target = f"{url}/rest/v1/{table}" + (f"?{query}" if query else "")
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if prefer:
        headers["Prefer"] = prefer
    req = urllib.request.Request(target, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            text = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise CloudError(f"{method} {table}: HTTP {exc.code} {detail}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise CloudError(f"{method} {table}: {exc}") from exc
    return json.loads(text) if text.strip() else None


def select(table, query="select=*") -> list:
    rows = _request("GET", table, query)
    return rows if isinstance(rows, list) else []


def insert(table, row: dict) -> dict:
    rows = _request("POST", table, body=row, prefer="return=representation")
    return rows[0] if isinstance(rows, list) and rows else (rows or {})
