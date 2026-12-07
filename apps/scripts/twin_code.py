"""Read and save the editable twin files for the code editors of the app.

    python apps/scripts/twin_code.py read      request on stdin: {"file": "graph" | "charts" | "charts_app"}   (default "graph")
    python apps/scripts/twin_code.py save      request on stdin: {"file": ..., "text": ..., "hash": hash returned by read}

    graph    twin/graph.py     architecture of the twin (Modelation view)
    charts       twin/charts/twin_panel.py    dashboard of the Digital Twin panel
    charts_app   twin/charts/app_panel.py     dashboards of the App panel (playback, failure reaction)

save writes the local file only if it still is the version that was read and, with the new code, the twin of every
machine builds and steps and its dashboard compiles (tried on a temporary copy of the packages). The previous version
is kept in outputs/code_backups. Prints one JSON object.
"""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import digital_twin_modeler  # noqa: E402
from apps.scripts.twin_project import PROJECT  # noqa: E402
FILES = {"graph": "graph.py", "charts": "charts/twin_panel.py", "charts_app": "charts/app_panel.py"}
PACKAGES = {"twin": os.path.join(PROJECT, "twin"), "digital_twin_modeler": os.path.dirname(os.path.abspath(digital_twin_modeler.__file__))}

CHECK = """
import sys
sys.path.insert(0, sys.argv[1])
from twin import FrEDTwin
for machine in ("mit", "v3", "fred3"):
    twin = FrEDTwin(machine=machine, t_end=2.0)
    rows = list(twin.iter_rows())
    twin.graph.correct({}, dt=0.1, t=2.0)
    from twin.charts import build_dashboards
    for board in build_dashboards(machine).values():
        board.compile()
"""


def target(request):
    """(name shown, path, file name) of the file a request is about."""
    key = request.get("file") or "graph"
    if key not in FILES:
        raise ValueError(f"unknown file {key!r}: one of {', '.join(FILES)}")
    return f"twin/{FILES[key]}", os.path.join(PROJECT, "twin", *FILES[key].split("/")), FILES[key]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(request):
    name, path, _ = target(request)
    with open(path, "rb") as fh:
        data = fh.read()
    return {"ok": True, "name": name, "path": path, "hash": digest(data),
            "text": data.decode("utf-8-sig").replace("\r\n", "\n")}


def check(data, name, file_name):
    """Error text if the twin does not run with data as the file, else None."""
    try:
        compile(data, name, "exec")
    except (SyntaxError, ValueError) as e:
        line = getattr(e, "lineno", None)
        return f"Syntax error{f' on line {line}' if line else ''}: {getattr(e, 'msg', e)}"
    with tempfile.TemporaryDirectory(prefix="twin_code_") as tmp:
        for package, source in PACKAGES.items():
            shutil.copytree(source, os.path.join(tmp, package),
                            ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(tmp, "twin", *file_name.split("/")), "wb") as fh:
            fh.write(data)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.setdefault("FRED3_PLANT_FILE", os.path.join(ROOT, "validation", "data", "fred3_plant.json"))
        try:
            run = subprocess.run([sys.executable, "-c", CHECK, tmp], cwd=tmp, env=env, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", timeout=90)
        except subprocess.TimeoutExpired:
            return "The twin did not finish a 2 s test run within 90 s."
        if run.returncode != 0:
            tail = run.stderr.strip().replace(tmp + os.sep, "").replace("<string>", "the test run").split("\n")[-6:]
            return "The twin does not run with this code:\n" + "\n".join(tail)
    return None


def save(request):
    text = request.get("text")
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "error": "There is no code to save."}
    NAME, TARGET, file_name = target(request)
    with open(TARGET, "rb") as fh:
        old = fh.read()
    changed = {"ok": False, "conflict": True,
               "error": f"{NAME} changed on disk after you opened it. Copy your edits, then press Reload file."}
    if request.get("hash") != digest(old):
        return changed
    text = text.replace("\r\n", "\n")
    if b"\r\n" in old:
        text = text.replace("\n", "\r\n")
    data = text.encode("utf-8")
    error = check(data, NAME, file_name)
    if error:
        return {"ok": False, "error": error}
    with open(TARGET, "rb") as fh:
        if fh.read() != old:            # edited elsewhere while the check ran
            return changed
    backups = os.path.join(PROJECT, "outputs", "code_backups")
    os.makedirs(backups, exist_ok=True)
    backup = os.path.join(backups, f"{file_name[:-3].replace('/', '_')}_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}.py")
    with open(backup, "wb") as fh:
        fh.write(old)
    tmp = TARGET + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, TARGET)
    return {"ok": True, "hash": digest(data), "path": TARGET,
            "backup": os.path.relpath(backup, PROJECT).replace(os.sep, "/")}


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "read"
    try:
        request = json.loads(sys.stdin.read() or "{}")
        result = save(request) if command == "save" else read(request)
    except (OSError, ValueError) as e:
        result = {"ok": False, "error": str(e)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
