"""The fault list the app, the shadow twin and the workflows use: the Supabase table "faults" when the app has
Supabase configured and the table answers, else twin/faults/catalog.py.

    python apps/scripts/faults_table.py json      -> {"ok", "source": "supabase"|"catalog", "faults": [...], "skipped": [...]}

Each row: {id, group, label, twin: [[block, param, value]...], physical, enabled, sort, notes, effect}. Rows whose twin
entries name a block or health parameter the project's graph lacks are skipped (listed in "skipped"); "physical" is
kept only for ids the FrED 3.0 GUI can play (EFFECTS in apps/fred3/python/twin/faults.py). The merged list is written to
outputs/faults.json, which the app hands to every twin process through TWIN_FAULTS_FILE.
"""
import ast
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from apps.scripts import cloud  # noqa: E402

OUT_FILE = os.path.join(ROOT, "outputs", "faults.json")
FRED3_FAULTS = os.path.join(ROOT, "apps", "fred3", "python", "twin", "faults.py")


def physical_ids() -> set:
    """Fault ids the FrED 3.0 GUI reproduces, read from its EFFECTS dict without importing PySide6."""
    try:
        tree = ast.parse(open(FRED3_FAULTS, encoding="utf-8").read())
    except (OSError, SyntaxError):
        return set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "EFFECTS" for t in node.targets):
            try:
                return set(ast.literal_eval(node.value).keys())
            except ValueError:
                return set()
    return set()


def project_graph():
    """The compiled graph of the open project (DTM_PROJECT), else the FrED graph of this repo; None when neither builds."""
    try:
        from digital_twin_modeler import cli as dtm
        folder, config = dtm.load_project(os.environ.get("DTM_PROJECT") or ROOT, quiet=True)
        return dtm.build_graph(config)
    except Exception:  # noqa: BLE001 - a broken project must not hide the fault list
        pass
    try:
        from twin.graph import build_graph
        graph = build_graph()
        return graph.compile() if hasattr(graph, "compile") else graph
    except Exception:  # noqa: BLE001
        return None


def catalog_rows() -> list:
    from twin.faults.catalog import DEFAULT
    rows = []
    for i, (fid, spec) in enumerate(DEFAULT.items()):
        rows.append({"id": fid, "group": spec["group"], "label": spec["label"],
                     "twin": [list(entry) for entry in spec["twin"]], "physical": bool(spec["physical"]),
                     "enabled": True, "sort": (i + 1) * 10, "notes": ""})
    return rows


def _effect(row) -> str:
    if row.get("notes"):
        return str(row["notes"])
    return "; ".join(f"{b}.{p} = {v}" for b, p, v in row.get("twin") or []) or "no twin effect"


def fetch_rows() -> tuple:
    """(rows, source, error): the table when reachable, else the code catalog."""
    if cloud.configured():
        try:
            rows = cloud.select("faults", "select=*&order=sort.asc,id.asc")
            if rows:
                return rows, "supabase", ""
            return catalog_rows(), "catalog", "the faults table is empty: run supabase/faults.sql"
        except cloud.CloudError as exc:
            return catalog_rows(), "catalog", str(exc)
    return catalog_rows(), "catalog", "Supabase is not configured"


def load(write=True) -> dict:
    from twin.faults import catalog
    rows, source, error = fetch_rows()
    graph = project_graph()
    skipped = catalog.extend(rows, graph)
    phys = physical_ids()
    faults = []
    for row in rows:
        fid = str(row.get("id", "")).strip()
        if fid not in catalog.FAULTS:
            continue
        spec = catalog.FAULTS[fid]
        spec["physical"] = bool(spec["physical"]) and (fid in phys if phys else True)
        faults.append({"id": fid, "group": spec["group"], "label": spec["label"],
                       "twin": [list(entry) for entry in spec["twin"]], "physical": spec["physical"],
                       "enabled": True, "sort": row.get("sort", 100), "notes": row.get("notes") or "",
                       "effect": _effect(row)})
    result = {"ok": True, "source": source, "faults": faults, "skipped": skipped,
              "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "file": OUT_FILE}
    if error:
        result["note"] = error
    if write:
        os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
        with open(OUT_FILE, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)
    return result


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "json"
    if command not in ("json", "refresh"):
        print(json.dumps({"ok": False, "error": f"unknown command {command}"}))
        return
    print(json.dumps(load(), ensure_ascii=False))


if __name__ == "__main__":
    main()
