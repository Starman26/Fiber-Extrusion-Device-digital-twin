"""dtm studio: local page to look at a twin project: its graph, a run and the charts of its dashboards.

    dtm studio                     serves the project here on http://127.0.0.1:8123 and opens the browser
    dtm studio --port 9000 --no-browser

The project is loaded in a new Python process on every request, so edits to its files show on Reload.
Only this computer can reach the server (127.0.0.1).
"""
import csv
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

__all__ = ["make_server", "serve"]

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studio_app")
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/chartSpec.js": ("chartSpec.js", "text/javascript; charset=utf-8")}
MARK = "@@dtm@@"
MAX_POINTS = 3000
MAX_BODY = 1 << 20
TIME_COLUMNS = ("t_s", "t")


def dtm(folder: str, *arguments, timeout=None) -> subprocess.CompletedProcess:
    """Runs a dtm command on the project in its own process."""
    library = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = [library] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    return subprocess.run([sys.executable, "-m", "digital_twin_modeler", *arguments, "--project", folder],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=folder,
                          env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)})


def describe(folder: str) -> dict:
    done = dtm(folder, "describe", timeout=120)
    for line in reversed(done.stdout.splitlines()):
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    return {"ok": False, "error": (done.stderr or done.stdout).strip()[-2000:] or "dtm describe printed nothing"}


def number(text: str):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def read_columns(path: str) -> dict:
    """{"t": [...], "series": {column: [...]}} of a run CSV, thinned to MAX_POINTS rows; non-numeric columns left out."""
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    if len(rows) < 2:
        return {"t": [], "series": {}, "rows": 0}
    names, body = rows[0], rows[1:]
    stride = max(1, math.ceil(len(body) / MAX_POINTS))
    body = body[::stride]
    series = {}
    for i, name in enumerate(names):
        values = [number(row[i]) if i < len(row) else None for row in body]
        if any(value is not None for value in values):
            series[name] = values
    time_name = next((name for name in TIME_COLUMNS if name in series), None)
    t = series.pop(time_name) if time_name else [float(k) for k in range(len(body))]
    return {"t": t, "series": series, "rows": len(rows) - 1}


def run(folder: str, request: dict) -> dict:
    arguments = []
    for name, value in (request.get("set") or {}).items():
        arguments += ["--set", f"{name}={json.dumps(value)}"]
    for name, flag in (("t_end", "--t-end"), ("dt", "--dt")):
        if request.get(name) not in (None, ""):
            arguments += [flag, str(float(request[name]))]
    handle, path = tempfile.mkstemp(prefix="dtm_studio_", suffix=".csv")
    os.close(handle)
    started = time.time()
    try:
        done = dtm(folder, "run", "--out", path, *arguments)
        if done.returncode != 0:
            return {"ok": False, "error": (done.stderr or done.stdout).strip()[-2000:]}
        return {"ok": True, "seconds": round(time.time() - started, 2), **read_columns(path)}
    finally:
        os.remove(path)


def handler(folder: str, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, status, body: bytes, kind: str):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, payload, status=200):
            self.send(status, json.dumps(payload).encode("utf-8"), "application/json")

        def allowed(self) -> bool:
            if self.headers.get("Host") in hosts:
                return True
            self.send_json({"ok": False, "error": "dtm studio only answers on 127.0.0.1"}, 403)
            return False

        def do_GET(self):
            if not self.allowed():
                return
            route = self.path.split("?")[0]
            if route in FILES:
                name, kind = FILES[route]
                with open(os.path.join(APP, name), "rb") as fh:
                    self.send(200, fh.read(), kind)
            elif route == "/api/project":
                self.send_json(describe(folder))
            else:
                self.send_json({"ok": False, "error": "not found"}, 404)

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != "/api/run" or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self.send_json({"ok": False, "error": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.send_json({"ok": False, "error": "request too large"}, 413)
                return
            try:
                request = json.loads(self.rfile.read(length) or b"{}")
                self.send_json(run(folder, request))
            except Exception as e:
                self.send_json({"ok": False, "error": f"{type(e).__name__}: {e}"})

    return Handler


def make_server(folder: str, port: int = 8123, tries: int = 20) -> ThreadingHTTPServer:
    """Server on the first free port from `port`."""
    for candidate in range(port, port + tries):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), handler(folder, candidate))
        except OSError:
            continue
        return server
    raise OSError(f"no free port between {port} and {port + tries - 1}")


def serve(folder: str, port: int = 8123, browser: bool = True, strict: bool = False) -> int:
    server = make_server(folder, port, tries=1 if strict else 20)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"dtm studio: {folder}\n  {url}   (Ctrl+C to stop)", flush=True)
    if browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
