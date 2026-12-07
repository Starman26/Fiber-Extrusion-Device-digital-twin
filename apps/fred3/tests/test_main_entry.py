"""Starts the GUI through its real entry point (python main.py) as a separate process, offscreen, and checks:

  1. `python main.py --fake`              the twin link answers on the port (hello, rows, status), buttons start OFF
  2. `FRED3_FAKE=1 python main.py`        same through the environment variable
  3. `FRED3_TWIN=0 python main.py --fake` the GUI runs and nothing listens on the port, no session file is written

    python tests/test_main_entry.py

Each process is terminated at the end of its check (the GUI asks for confirmation on a normal close); results go to a
temporary folder that is deleted. Exit code 0 only when every check passed.
Options (environment): TWIN_TEST_PORT (default 5555).
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("TWIN_TEST_PORT", "5555"))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("   [%s]" % (detail,)) if detail and not ok else ""), flush=True)


def launch(out, args=(), **env_extra):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", FRED3_RESULTS=out, TWIN_LINK_PORT=str(PORT),
               FRED3_CALIBRATION=os.path.join(out, "calibration.yaml"), FRAMES_DISABLE="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    for name in ("FRED3_FAKE", "FRED3_TWIN", "TWIN_LINK"):
        env.pop(name, None)
    env.update(env_extra)
    log = open(os.path.join(out, "gui.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "main.py")] + list(args), cwd=ROOT, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    return proc, log


def kill(proc, log):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
    log.close()


def connect(timeout=40.0):
    t_end = time.time() + timeout
    while time.time() < t_end:
        try:
            return socket.create_connection(("127.0.0.1", PORT), timeout=2)
        except OSError:
            time.sleep(0.5)
    return None


def read_messages(sock, seconds, send=None):
    sock.settimeout(0.5)
    if send is not None:
        sock.sendall((json.dumps(send) + "\n").encode("utf-8"))
    buf, out, t_end = b"", [], time.time() + seconds
    while time.time() < t_end:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            continue
        if not chunk:
            break
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            out.append(json.loads(line))
    return out


def run_with_link(label, args, **env_extra):
    out = tempfile.mkdtemp(prefix="fred3_entry_test_")
    proc, log = launch(out, args, **env_extra)
    try:
        sock = connect()
        check("%s: twin link reachable on port %d" % (label, PORT), sock is not None and proc.poll() is None,
              "exit code %s" % proc.poll())
        if sock is None:
            return
        msgs = read_messages(sock, 4.0, send={"status": True, "id": 1})
        hello = next((m for m in msgs if "meta" in m), {})
        rows = [m["row"] for m in msgs if "row" in m]
        status = next((m.get("status_ack") for m in msgs if m.get("id") == 1), None) or {}
        check("%s: hello meta (edu_fred_3.0 / fred3)" % label, hello.get("meta", {}).get("machine") == "edu_fred_3.0"
              and hello.get("meta", {}).get("twin_machine") == "fred3", list(hello))
        check("%s: rows streamed, fake ESP32 connected" % label, len(rows) > 10 and rows[-1].get("esp32_connected") == 1, len(rows))
        check("%s: status - both buttons OFF at start, ESP32 connected" % label, status.get("control_enabled") is False
              and status.get("faults_enabled") is False and status.get("esp32_connected") is True, status)
        msgs = read_messages(sock, 1.5, send={"set": {"fan_duty_pct": 10}, "id": 2})
        reply = next((m for m in msgs if m.get("id") == 2), {})
        check("%s: setpoint refused (button off)" % label, "refused" in reply, reply)
        sock.close()
        check("%s: session CSV and meta written" % label,
              any(f.startswith("session_") and f.endswith(".csv") for f in os.listdir(out))
              and any(f.endswith(".meta.json") for f in os.listdir(out)), os.listdir(out))
        check("%s: GUI still running" % label, proc.poll() is None, "exit code %s" % proc.poll())
    finally:
        kill(proc, log)
        with open(os.path.join(out, "gui.log"), encoding="utf-8") as fh:
            text = fh.read()
        check("%s: no Python error in the GUI output" % label, "Traceback" not in text, text[-400:])
        shutil.rmtree(out, ignore_errors=True)


def run_twin_off():
    out = tempfile.mkdtemp(prefix="fred3_entry_test_")
    proc, log = launch(out, ["--fake"], FRED3_TWIN="0")
    try:
        time.sleep(12.0)
        check("FRED3_TWIN=0: GUI running", proc.poll() is None, "exit code %s" % proc.poll())
        sock = connect(timeout=2.0)
        check("FRED3_TWIN=0: nothing listens on port %d" % PORT, sock is None)
        if sock is not None:
            sock.close()
        check("FRED3_TWIN=0: no session file written", not any(f.startswith("session_") for f in os.listdir(out)), os.listdir(out))
    finally:
        kill(proc, log)
        with open(os.path.join(out, "gui.log"), encoding="utf-8") as fh:
            text = fh.read()
        check("FRED3_TWIN=0: no Python error in the GUI output", "Traceback" not in text, text[-400:])
        shutil.rmtree(out, ignore_errors=True)


def main():
    run_with_link("main.py --fake", ["--fake"])
    time.sleep(1.0)
    run_with_link("FRED3_FAKE=1 main.py", [], FRED3_FAKE="1")
    time.sleep(1.0)
    run_twin_off()
    n_pass = sum(1 for _, ok, _ in RESULTS if ok)
    print("\n%d passed, %d failed" % (n_pass, len(RESULTS) - n_pass))
    sys.exit(0 if n_pass == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
