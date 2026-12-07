"""Version of the twin model for the app (/api/twin/version): registers a new one if the code changed.

    python apps/scripts/twin_version.py status    -> {"ok": true, "version": "0.3", "history": [...]}
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401

from twin.versioning import current, history  # noqa: E402


def main():
    try:
        entry = current()
        print(json.dumps({"ok": True, "version": entry["version"], "hash": entry["hash"], "history": history()}))
    except Exception as error:  # the app shows the message
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}))


if __name__ == "__main__":
    main()
