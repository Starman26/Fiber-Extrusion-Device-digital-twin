"""Dashboards of the app as JSON, built from twin/charts (one file per panel).

    python apps/scripts/twin_charts.py                    prints {"ok": true, "dashboards": {"twin": ..., "playback": ..., "reaction": ...}}
                                                          (machine on stdin: {"machine": "fred3"})
    python apps/scripts/twin_charts.py --write-default    rewrites apps/gui/src/defaultCharts.json (the panel's fallback)
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401
DEFAULT_FILE = os.path.join(ROOT, "apps", "gui", "src", "defaultCharts.json")
MACHINES = ("mit", "v3", "fred3")


def dashboards(machine="mit") -> dict:
    from twin.charts import build_dashboards
    return {name: board.compile() for name, board in build_dashboards(machine if machine in MACHINES else "mit").items()}


def default_text() -> str:
    return json.dumps(dashboards("mit"), indent=2, ensure_ascii=False) + "\n"


def main():
    if "--write-default" in sys.argv:
        with open(DEFAULT_FILE, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(default_text())
        print(json.dumps({"ok": True, "path": DEFAULT_FILE}))
        return
    try:
        request = json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
        result = {"ok": True, "dashboards": dashboards(request.get("machine", "mit"))}
    except Exception as e:
        result = {"ok": False, "error": f"twin/charts: {type(e).__name__}: {e}"}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
