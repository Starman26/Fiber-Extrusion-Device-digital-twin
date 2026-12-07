"""Automatic versions of the twin model, kept in twin/versions.json.

The version is a fingerprint of the model code: every .py file under twin/ except the dashboards (twin/charts), the
project template (twin/template), caches and this registry. When the fingerprint differs from the newest entry,
current() adds an entry with the next minor version (v0.2 -> v0.3), the date, the files that changed and the git
commit, so the history builds itself as the model changes. Line endings are normalized, so a checkout on another
system does not count as a change.

    from twin.versioning import current
    current()["version"]   # "0.3"

Every run CSV carries it in a twin_version column (apps/scripts/shadow_twin.py, the Digital Twin tab).
"""
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = os.path.join(HERE, "versions.json")
SKIP_DIRS = {"__pycache__", "charts", "template"}
SKIP_FILES = {"versions.json"}
FIRST = "0.2"  # today's model when versioning started (twin.__version__ was 0.2.0)


def file_hashes():
    """{relative path: sha256} of the model files, with line endings normalized."""
    out = {}
    for root, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            if name in SKIP_FILES or not name.endswith(".py"):  # .py only: the packaged app ships only those
                continue
            path = os.path.join(root, name)
            with open(path, "rb") as fh:
                data = fh.read().replace(b"\r\n", b"\n")
            out[os.path.relpath(path, HERE).replace(os.sep, "/")] = hashlib.sha256(data).hexdigest()
    return out


def fingerprint(files):
    joined = "\n".join(f"{path} {digest}" for path, digest in sorted(files.items()))
    return hashlib.sha256(joined.encode()).hexdigest()[:12]


def _commit():
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _next(version):
    major, minor = (int(x) for x in version.split("."))
    return f"{major}.{minor + 1}"


def load():
    try:
        with open(REGISTRY, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"versions": []}


def _save(registry):
    fd, tmp = tempfile.mkstemp(dir=HERE, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(registry, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, REGISTRY)


def current(register=True):
    """Newest version entry for the code as it is now; adds one first if the code changed (register=True)."""
    files = file_hashes()
    digest = fingerprint(files)
    registry = load()
    versions = registry.setdefault("versions", [])
    if versions and versions[-1]["hash"] == digest:
        return versions[-1]
    before = versions[-1]["files"] if versions else {}
    changed = sorted(p for p in set(files) | set(before) if files.get(p) != before.get(p)) if versions else []
    entry = {
        "version": _next(versions[-1]["version"]) if versions else FIRST,
        "date": datetime.now().isoformat(timespec="seconds"),
        "hash": digest,
        "commit": _commit(),
        "changed": changed,
        "notes": "" if versions else "First versioned model",
        "files": files,
    }
    if register:
        versions.append(entry)
        try:
            _save(registry)
        except OSError:
            entry["notes"] = "not saved: twin/versions.json is read-only here"
    return entry


def history():
    """Versions newest first, without the per-file hashes."""
    return [{k: v for k, v in entry.items() if k != "files"} for entry in reversed(load().get("versions", []))]
