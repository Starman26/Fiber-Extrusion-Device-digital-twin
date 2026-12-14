"""The fault list the app, the shadow twin and the workflows use: the Supabase table "faults" when the app has
Supabase configured and the table answers, else twin/faults/catalog.py.

    python apps/scripts/faults_table.py json      -> {"ok", "source": "supabase"|"catalog", "faults": [...], "skipped": [...]}
    python apps/scripts/faults_table.py sql       -> rewrites supabase/faults_library.sql and the fallback list in
                                                     apps/gui/src/faults.js from twin/faults/catalog.py

Each row: {id, code, group, label, twin: [[block, param, value]...], injection, physical, signature, operator, mode,
enabled, sort, notes, effect} (fields in twin/faults/catalog.py). Rows whose twin entries name a block or health
parameter the project's graph lacks are skipped (listed in "skipped"); "physical" is kept only for ids the FrED 3.0 GUI
can play (EFFECTS in apps/fred3/python/twin/faults.py). Only enabled faults are listed. The list is written to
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


def _row(fid, spec, sort) -> dict:
    from twin.faults.catalog import FIELDS   # imported late: the twin package imports numpy (see workflow_run.py)
    row = {"id": fid}
    for key in FIELDS:
        row[key] = [list(entry) for entry in spec["twin"]] if key == "twin" else spec.get(key)
    row["sort"] = sort
    return row


def catalog_rows() -> list:
    from twin.faults.catalog import DEFAULT
    return [_row(fid, spec, (i + 1) * 10) for i, (fid, spec) in enumerate(DEFAULT.items())]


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
                old = "" if "injection" in rows[0] else "the faults table has no fault library columns: run supabase/faults_library.sql"
                return rows, "supabase", old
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
        spec = catalog.FAULTS.get(fid)
        if spec is None or not spec.get("enabled", True):
            continue
        spec["physical"] = bool(spec["physical"]) and (fid in phys if phys else True)
        item = _row(fid, spec, row.get("sort", 100))
        item["effect"] = _effect(row)
        faults.append(item)
    result = {"ok": True, "source": source, "faults": faults, "skipped": skipped,
              "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "file": OUT_FILE}
    if error:
        result["note"] = error
    if write:
        os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
        with open(OUT_FILE, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)
    return result


SQL_FILE = os.path.join(ROOT, "supabase", "faults_library.sql")
JS_FILE = os.path.join(ROOT, "apps", "gui", "src", "faults.js")
SQL_HEAD = """-- Fault library of the study (Table 7, F1-F11). Run once in the SQL editor of the app's project, after faults.sql.
-- Safe to run again: it adds the columns when missing and overwrites the rows below with the code catalog
-- (twin/faults/catalog.py); rows you added yourself are left alone. Retired faults (no code) stay with enabled false so
-- saved runs that name them still replay. Generated by `python apps/scripts/faults_table.py sql`: edit the catalog.
--   code       F1..F11            injection  P physical (a person does it), S software (the FrED plays it), T twin only
--   signature  observable signature, never shown to the agents      operator  what the person does, for P faults
--   mode       step | ramp | saxena (how the twin moves the health value)
alter table public.faults add column if not exists code      text not null default '';
alter table public.faults add column if not exists injection text not null default 'T';
alter table public.faults add column if not exists signature text not null default '';
alter table public.faults add column if not exists operator  text not null default '';
alter table public.faults add column if not exists mode      text not null default 'step';
alter table public.faults drop constraint if exists faults_injection_check;
alter table public.faults add constraint faults_injection_check check (injection in ('P', 'S', 'T'));
alter table public.faults drop constraint if exists faults_mode_check;
alter table public.faults add constraint faults_mode_check check (mode in ('step', 'ramp', 'saxena'));

insert into public.faults (id, code, "group", label, twin, injection, physical, signature, operator, notes, mode, enabled, sort) values
"""
SQL_TAIL = """
on conflict (id) do update set
  code = excluded.code, "group" = excluded."group", label = excluded.label, twin = excluded.twin,
  injection = excluded.injection, physical = excluded.physical, signature = excluded.signature,
  operator = excluded.operator, notes = excluded.notes, mode = excluded.mode, enabled = excluded.enabled,
  sort = excluded.sort;
"""
JS_START = "export const FAULT_FALLBACK = ["
JS_END = "let current = FAULT_FALLBACK"


def library_sql() -> str:
    from twin.faults.catalog import DEFAULT

    def q(value):
        return "'" + str(value).replace("'", "''") + "'"

    def b(value):
        return "true" if value else "false"

    rows = []
    for i, (fid, f) in enumerate(DEFAULT.items()):
        twin = json.dumps([list(t) for t in f["twin"]])
        rows.append("  (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %d)" % (
            q(fid), q(f["code"]), q(f["group"]), q(f["label"]), q(twin), q(f["injection"]), b(f["physical"]),
            q(f["signature"]), q(f["operator"]), q(f["notes"]), q(f["mode"]), b(f["enabled"]), (i + 1) * 10))
    return SQL_HEAD + ",\n".join(rows) + SQL_TAIL


def fallback_js(text: str) -> str:
    """faults.js with its FAULT_FALLBACK list and HIDDEN_LABELS rewritten from the code catalog."""
    from twin.faults.catalog import DEFAULT

    def js(value):
        return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"

    live = ["  [%s, %s, %s, %s, %s, %s]," % (js(fid), js(f["code"]), js(f["group"]), js(f["label"]), js(f["injection"]),
                                          "true" if f["physical"] else "false")
            for fid, f in DEFAULT.items() if f["enabled"]]
    hidden = ["  %s: %s," % (fid, js(f["label"])) for fid, f in DEFAULT.items() if not f["enabled"]]
    block = (JS_START + "\n" + "\n".join(live) + "\n].map(([id, code, group, label, injection, physical]) => "
             "({ id, code, group, label, injection, physical, effect: label, twin: [] }))\n\n"
             "// Faults hidden from the lists (not in the fault library, or not yet playable) that saved runs may still name\n"
             "const HIDDEN_LABELS = {\n" + "\n".join(hidden) + "\n}\n\n")
    a, z = text.index(JS_START), text.index(JS_END)
    return text[:a] + block + text[z:]


def write_generated() -> dict:
    with open(SQL_FILE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(library_sql())
    with open(JS_FILE, encoding="utf-8") as fh:
        text = fh.read()
    with open(JS_FILE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(fallback_js(text))
    return {"ok": True, "files": [SQL_FILE, JS_FILE]}


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "json"
    if command == "sql":
        print(json.dumps(write_generated()))
        return
    if command not in ("json", "refresh"):
        print(json.dumps({"ok": False, "error": f"unknown command {command}"}))
        return
    print(json.dumps(load(), ensure_ascii=False))


if __name__ == "__main__":
    main()
