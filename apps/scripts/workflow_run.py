"""Plays an agent workflow (apps/scripts/workflow.py) on a FrED connected to the digital twin.

    python apps/scripts/workflow_run.py examples/workflows/feed_slip_fake.json [--out outputs/workflows] [--dry]

The runner starts the shadow twin (python -m twin.shadow --host ...) and keeps its rows; set, phase and fault go
through the shadow's stdin so the twin sees them too; permit, loops and stop go to the FrED over a second link
socket. With connect {"via": "mcp", "device": "fred3-lab-1"} all of it goes through your ORION account instead
(twin/saiph.py: shadow --saiph, and set_permissions / start_loops / stop_loops actions; `orion login` first). The agent only gets what the workflow's agent step lists (telemetry window, twin residuals, the fault list,
machine info, the inputs sent); the injected fault, the IG columns and the fault columns are never in its context.
Progress is printed as JSON lines ({"cmd": "stop"} on stdin aborts and still stops the machine); the run ends in
<out>/<stamp>_<name>/run.json next to the shadow CSV, and in the
Supabase table workflow_runs when the app has Supabase configured.
"""
import argparse
import collections
import concurrent.futures
import datetime
import json
import os
import random
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import agent_loop  # noqa: E402
import agent_skeleton  # noqa: E402
import llm  # noqa: E402
import rag  # noqa: E402
import workflow  # noqa: E402
from apps.scripts import cloud  # noqa: E402

HIDDEN_PREFIXES = ("ig_",)
HIDDEN_COLUMNS = {"fault", "fault_twin", "fault_id", "label", "event"}
TELEMETRY = ("t_s", "temperature_filtered_C", "heater_duty_pct", "extruder_rpm_logged", "diameter_mm", "spooler_rpm",
             "spooler_duty_pct", "fan_duty_logged_pct", "temperature_filtered_C_twin", "fiber_diameter_mm_twin",
             "spooler_rpm_twin", "innovation_temperature_C", "innovation_mm", "innovation_rpm", "residual_mm")
RESIDUALS = ("innovation_temperature_C", "innovation_mm", "innovation_rpm", "residual_mm")
MAX_POINTS = 40
RETRY_WAITS_S = (5.0, 15.0, 30.0, 60.0)   # waits before trying a busy or rate-limited call again (llm.RETRYABLE)

SYSTEM = """You are the process engineer of a desktop fiber extrusion device (FrED): a heated nozzle extrudes a
polymer filament that a motorized spool pulls while a camera measures the fiber diameter; fans cool the fiber. A
digital twin runs next to the machine; its columns end in _twin and the innovation_* / residual_* columns are
measurement minus twin. Answer with one JSON object and nothing else:
{"fault": "<id from the fault list or none>", "confidence": 0.0-1.0, "evidence": "<what in the data says so>",
 "action": {"text": "<one corrective action>", "set": {"<setpoint>": <number>}}}
"set" is optional and may only use the setpoints the message allows."""
WITH_TOOLS = """You may call the tools before answering. They read the machine, the twin and your knowledge as they
were when the trigger fired; nothing you call changes the machine. Then answer with the JSON object."""
TWIN_PREFIXES = ("innovation_", "residual_")
TWIN_SUFFIXES = ("_twin", "_sync")


def visible(column):
    """False for what an agent is never shown: the injected fault, labels, the IG (hidden truth of the diameter)."""
    low = column.lower()
    return not (low.startswith(HIDDEN_PREFIXES) or column in HIDDEN_COLUMNS or "fault" in low or "_ig" in low
                or column in ("phase", "residual_extra_mm") or low.endswith("_healthy"))


def kind(column):
    """'twin' for the twin's columns, 'machine' for the measured ones."""
    return "twin" if column.endswith(TWIN_SUFFIXES) or column.startswith(TWIN_PREFIXES) or column in ("k_sync", "fiber_ok") else "machine"


def stamp():
    return time.strftime("%Y%m%d_%H%M%S")


class Stopped(RuntimeError):
    """The user stopped the run."""


class Shadow:
    """The shadow twin as a child process: rows in, commands out."""

    def __init__(self, source, machine, save, env, emit):
        script = os.path.join(ROOT, "apps", "scripts", "shadow_twin.py")   # not -m: the app's bundled Python has no cwd on sys.path
        args = [sys.executable, "-u", script, *source, "--save", save]
        if machine:
            args += ["--machine", machine]
        self.emit = emit
        self.proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", bufsize=1, env=env)
        self.rows = collections.deque(maxlen=12000)     # (t, row) ~ 20 min at 10 Hz
        self.events = collections.deque(maxlen=500)
        self.faults = []
        self.frame = {}            # cam -> newest frame of that camera (base64 JPEG), never queued
        self.camera = {}           # cam -> the camera streams (True) or stopped (False)
        self.clips = []            # fault clips the shadow wrote (twin/video.py)
        self.ready = threading.Event()
        self.ended = threading.Event()
        self.meta = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "row" in msg:
                with self.lock:
                    self.rows.append((msg.get("t"), msg["row"]))
                continue
            if "frame" in msg:
                self.frame[msg["frame"].get("cam") or "microscope"] = msg["frame"]
                continue
            if "camera" in msg:
                self.camera[msg.get("cam") or "microscope"] = bool(msg["camera"])
                self.emit({"shadow": msg})
                continue
            if "clip" in msg:
                with self.lock:
                    self.clips.append(msg["clip"])
                self.emit({"shadow": msg})
            if msg.get("ok") is True:
                self.meta = msg
                self.ready.set()
            elif msg.get("ok") is False:
                self.meta = msg
                self.ready.set()
            if "faults" in msg:
                with self.lock:
                    self.faults = msg["faults"]
            with self.lock:
                self.events.append(msg)
            if any(k in msg for k in ("refused", "warning", "actuated", "phase_ack", "fault_ack", "applied")):
                self.emit({"shadow": msg})
        self.ended.set()

    def _drain(self):
        for _ in self.proc.stderr:
            pass

    def send(self, cmd):
        try:
            self.proc.stdin.write(json.dumps(cmd) + "\n")
            self.proc.stdin.flush()
        except OSError:
            pass

    def last_t(self):
        with self.lock:
            return self.rows[-1][0] if self.rows else None

    def window(self, seconds, before=None):
        """Rows of the last `seconds` s (ending at `before` when given)."""
        with self.lock:
            rows = list(self.rows)
        if not rows:
            return []
        end = before if before is not None else rows[-1][0]
        return [(t, r) for t, r in rows if t is not None and end - seconds <= t <= end]

    def active_fault(self):
        with self.lock:
            return next((f for f in self.faults if f["status"] == "active"), None)

    def stop(self):
        self.send({"cmd": "stop"})
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=90)          # the clips of open faults are written on the way out
        except subprocess.TimeoutExpired:
            self.proc.kill()


class Link:
    """Second client of the FrED's twin link: permit, loops and stop, with a 2 s ping."""

    def __init__(self, host, port, emit):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.file = self.sock.makefile("rwb", buffering=0)
        self.replies = {}
        self.seq = 0
        self.emit = emit
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._ping, daemon=True).start()

    def _read(self):
        for line in self.file:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict) or "row" in msg:
                continue
            if msg.get("id") is not None:
                with self.lock:
                    self.replies[msg["id"]] = msg
            if "meta" in msg:
                self.emit({"fred": {"stamp": msg.get("stamp"), "meta": msg.get("meta", {})}})

    def _ping(self):
        while not self.stop_flag.wait(2.0):
            try:
                self.file.write(b'{"ping": true}\n')
            except OSError:
                return

    def ask(self, msg, timeout=15.0):
        with self.lock:
            self.seq += 1
            req = dict(msg, id=self.seq)
        self.file.write((json.dumps(req) + "\n").encode("utf-8"))
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                reply = self.replies.pop(req["id"], None)
            if reply is not None:
                return reply
            time.sleep(0.05)
        return {"refused": "no answer from the FrED in %.0f s" % timeout, "id": req["id"]}

    def close(self):
        self.stop_flag.set()
        try:
            self.sock.close()
        except OSError:
            pass


class OrionLink:
    """Link's permit, loops and stop as ORION actions of the fred3 plugin (connect via mcp)."""

    def __init__(self, device, emit):
        self.device = device
        self.emit = emit

    def _action(self, action, params, ok_key):
        from twin.saiph import device_action
        try:
            return {ok_key: device_action(self.device, action, params)}
        except Exception as exc:  # noqa: BLE001
            return {"refused": str(exc)}

    def ask(self, msg, timeout=15.0):
        if "permit" in msg:
            permit = msg["permit"]
            params = {name: bool(permit[key]) for name, key in (("teleop", "control"), ("fault_injection", "faults")) if key in permit}
            return self._action("set_permissions", params, "permit_ack")
        if "loops" in msg:
            on = [name for name, run in msg["loops"].items() if run]
            off = [name for name, run in msg["loops"].items() if not run]
            reply = {}
            if on:
                params = {"loops": on, **({"max_s": msg["max_s"]} if msg.get("max_s") is not None else {})}
                reply = self._action("start_loops", params, "loops_ack")
            if off and "refused" not in reply:
                reply = self._action("stop_loops", {"loops": off}, "loops_ack")
            return reply
        if msg.get("stop"):
            return self._action("stop_loops", {}, "stop_ack")     # extruder, spooler, temperature; the fans keep cooling
        return {"refused": "not available over MCP: %s" % ", ".join(msg)}

    def close(self):
        pass


class Run:
    def __init__(self, definition, out_dir, emit=None):
        self.d = definition
        self.emit = emit or (lambda obj: print(json.dumps(obj, ensure_ascii=False), flush=True))
        self.id = "%s_%s" % (stamp(), self.d["name"])
        self.dir = os.path.join(out_dir, self.id)
        os.makedirs(self.dir, exist_ok=True)
        self.shadow = None
        self.link = None
        self.log = []
        self.inputs = {}
        self.injected = []
        self.trigger = None
        self.agent = None
        self.agents = []
        self.skeletons = {}
        self.kbs = {}
        self.lock_kb = threading.Lock()
        self.action = None
        self.faults_list = []
        self.started = time.time()
        self.abort = threading.Event()

    # ---- helpers
    def note(self, step, status, **extra):
        item = {"step": step, "status": status, "t_wall": round(time.time() - self.started, 1), **extra}
        self.log.append(item)
        self.emit(item)

    def sleep(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.check_abort()
            time.sleep(min(0.5, end - time.time()))

    def check_abort(self):
        if self.abort.is_set():
            raise Stopped("stopped by the user")

    def watch_stdin(self):
        """{"cmd": "stop"} on stdin (or stdin closing) aborts the run; the machine and the shadow are still stopped."""
        def loop():
            try:
                for line in sys.stdin:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and msg.get("cmd") == "stop":
                        break
            except (OSError, ValueError):
                pass
            self.abort.set()
        threading.Thread(target=loop, daemon=True).start()

    def fault_list(self):
        from faults_table import load
        try:
            data = load(write=False)
            self.faults_list = data["faults"]
        except Exception as exc:  # noqa: BLE001
            self.note(-1, "warning", text="fault list unavailable: %s" % exc)
            self.faults_list = []
        return self.faults_list

    # ---- steps
    def run(self, watch_stdin=False):
        errors = workflow.validate(self.d) or self.load_skeletons()
        if errors:
            self.note(-1, "invalid", errors=errors)
            return self.finish(ok=False, error="; ".join(errors))
        self.fault_list()      # also imports numpy and the twin: on Windows that import deadlocks while a thread reads stdin
        if watch_stdin:
            self.watch_stdin()
        ok, error = True, ""
        try:
            for i, step in enumerate(self.d["steps"]):
                self.note(i, "start", type=step["type"])
                getattr(self, "do_" + step["type"])(i, step)
                self.note(i, "done", type=step["type"])
        except Stopped as exc:
            self.note(-1, "stopped", text=str(exc))
            ok, error = False, str(exc)
        except Exception as exc:  # noqa: BLE001
            self.note(-1, "error", text="%s: %s" % (type(exc).__name__, exc))
            ok, error = False, str(exc)
        self.close()            # before finish(), so the machine's stop is in run.json
        return self.finish(ok=ok, error=error)

    def do_connect(self, i, step):
        over_mcp = step.get("via") == "mcp"
        if over_mcp:
            source = ["--saiph", str(step["device"]).strip()]
        else:
            host, port = step["host"], int(step.get("port", 5555))
            source = ["--host", host, "--port", str(port)]
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        inject = next((s for s in self.d["steps"] if s.get("type") == "inject"), None)
        if inject is not None:
            after = float(inject.get("after_s", 20)) + random.uniform(-1, 1) * float(inject.get("jitter_s", 0))
            after = max(1.0, after)
            duration = float(inject.get("duration_s", 120))
            env["TWIN_FAULT_START_S"] = "%.1f,%.1f" % (after, after)
            env["TWIN_FAULT_LAST_S"] = "%.1f,%.1f" % (duration, duration)
        self.shadow = Shadow(source, self.d.get("machine"), os.path.join(self.dir, "shadow.csv"), env, self.emit)
        if not self.shadow.ready.wait(60):
            raise RuntimeError("the shadow twin did not start in 60 s")
        if self.shadow.meta.get("ok") is False:
            raise RuntimeError("shadow twin: %s" % self.shadow.meta.get("error"))
        self.link = OrionLink(source[1], self.emit) if over_mcp else Link(host, port, self.emit)
        permit = step.get("permit")
        if permit:
            reply = self.link.ask({"permit": permit})
            self.note(i, "permit", reply=reply)
            if "refused" in reply:
                raise RuntimeError("permit refused: %s" % reply["refused"])
        end = time.time() + (60 if over_mcp else 30)   # ORION first asks the bridge to start publishing rows
        while self.shadow.last_t() is None and time.time() < end:
            self.check_abort()
            time.sleep(0.5)
        if self.shadow.last_t() is None:
            raise RuntimeError("no rows from the FrED in %d s" % (60 if over_mcp else 30))

    def do_set(self, i, step):
        values = step["values"]
        before = len(self.shadow.events)
        self.shadow.send({"cmd": "actuate", "set": values})
        reply = self._wait_event(("actuated", "refused"), before, 15)
        self.note(i, "set", values=values, reply=reply)
        if reply is None or "refused" in reply:
            raise RuntimeError("set refused: %s" % (reply or {}).get("refused", "no answer"))
        self.inputs.update(values)

    def _wait_event(self, keys, since, timeout):
        end = time.time() + timeout
        while time.time() < end:
            with self.shadow.lock:
                events = list(self.shadow.events)[since:]
            for msg in events:
                if any(k in msg for k in keys):
                    return msg
            time.sleep(0.1)
        return None

    def do_loops(self, i, step):
        loops = {name: True for name in step["on"]}
        reply = self.link.ask({"loops": loops, "max_s": step.get("max_s", 1800)})
        self.note(i, "loops", loops=loops, reply=reply)
        if "refused" in reply:
            raise RuntimeError("loops refused: %s" % reply["refused"])

    def do_wait(self, i, step):
        if "seconds" in step:
            self.sleep(float(step["seconds"]))
        until = step.get("until")
        if until:
            column = until["column"]
            end = time.time() + float(step.get("max_s", 600))
            while time.time() < end:
                self.check_abort()
                values = [r.get(column) for _, r in self.shadow.window(1.0) if isinstance(r.get(column), (int, float))]
                if values and ("min" not in until or values[-1] >= float(until["min"])) and ("max" not in until or values[-1] <= float(until["max"])):
                    self.note(i, "reached", column=column, value=round(values[-1], 4))
                    break
                time.sleep(1.0)
            else:
                self.note(i, "not_reached", column=column)
        steady = step.get("steady")
        if steady:
            column, band, for_s = steady["column"], float(steady["band"]), float(steady.get("for_s", 10))
            end = time.time() + float(step.get("max_s", 600))
            while time.time() < end:
                self.check_abort()
                values = [r.get(column) for _, r in self.shadow.window(for_s) if isinstance(r.get(column), (int, float))]
                if len(values) >= max(3, for_s * 2) and max(values) - min(values) <= band:
                    self.note(i, "steady", column=column, spread=round(max(values) - min(values), 4))
                    return
                time.sleep(1.0)
            self.note(i, "not_steady", column=column)

    def do_phase(self, i, step):
        before = len(self.shadow.events)
        self.shadow.send({"cmd": "phase", "phase": step["phase"], "note": step.get("note", "workflow")})
        reply = self._wait_event(("phase_ack", "refused"), before, 15)
        self.note(i, "phase", phase=step["phase"], reply=reply)

    def do_inject(self, i, step):
        kind = step["fault"]
        if self.faults_list and kind not in {f["id"] for f in self.faults_list}:
            raise RuntimeError("fault %s is not in the fault list" % kind)
        before = len(self.shadow.events)
        self.shadow.send({"cmd": "fault", "kind": kind, "twin": step.get("twin", True), "physical": step.get("physical", True)})
        reply = self._wait_event(("faults", "refused"), before, 15)
        if reply is None or "refused" in reply:
            raise RuntimeError("fault refused: %s" % (reply or {}).get("refused", "no answer"))
        queued = next((f for f in reply["faults"] if f["kind"] == kind and f["status"] == "queued"), None)
        self.injected.append({"kind": kind, "id": queued["id"] if queued else None, "queued_t": self.shadow.last_t(),
                              "twin": queued["twin"] if queued else None, "physical": queued["physical"] if queued else None,
                              "note": queued.get("note", "") if queued else "", "start_t": None, "end_t": None})
        self.note(i, "queued", fault=kind, note=self.injected[-1]["note"])

    def _fault_started(self):
        for item in self.injected:
            if item["start_t"] is None:
                with self.shadow.lock:
                    match = next((f for f in self.shadow.faults if f["id"] == item["id"] and f["status"] in ("active", "done")), None)
                if match:
                    item["start_t"], item["end_t"] = match.get("start_t"), match.get("end_t")
        return any(item["start_t"] is not None for item in self.injected)

    def do_trigger(self, i, step):
        anomaly = step.get("anomaly")
        after_fault = step.get("after_fault_s")
        timeout = float(step.get("timeout_s", 7200))
        end = time.time() + timeout
        above_since = None
        while time.time() < end:
            self.check_abort()
            t = self.shadow.last_t()
            if after_fault is not None and self._fault_started():
                start = min(x["start_t"] for x in self.injected if x["start_t"] is not None)
                if t is not None and t >= start + float(after_fault):
                    self.trigger = {"reason": "after_fault", "t": t, "latency_s": round(t - start, 1)}
                    break
            if anomaly and t is not None:
                column, threshold, hold = anomaly["column"], float(anomaly["threshold"]), float(anomaly.get("hold_s", 5))
                recent = [r.get(column) for _, r in self.shadow.window(1.0)]
                recent = [abs(v) for v in recent if isinstance(v, (int, float))]
                if recent and min(recent) > threshold:
                    above_since = t if above_since is None else above_since
                    if t - above_since >= hold:
                        self._fault_started()
                        start = next((x["start_t"] for x in self.injected if x["start_t"] is not None), None)
                        self.trigger = {"reason": "anomaly", "column": column, "t": t,
                                        "latency_s": round(t - start, 1) if start is not None else None}
                        break
                else:
                    above_since = None
            time.sleep(0.5)
        if self.trigger is None:
            self._fault_started()
            self.trigger = {"reason": "timeout", "t": self.shadow.last_t(), "latency_s": None}
        self.note(i, "fired", **self.trigger)

    def _visible(self, row):
        return {k: v for k, v in row.items()
                if k not in HIDDEN_COLUMNS and not k.startswith(HIDDEN_PREFIXES)}

    def _telemetry(self, window_s):
        rows = self.shadow.window(window_s, before=self.trigger["t"] if self.trigger else None)
        if not rows:
            return "no rows"
        step = max(1, len(rows) // MAX_POINTS)
        picked = rows[::step]
        cols = [c for c in TELEMETRY if any(c in r for _, r in picked)]
        lines = [",".join(cols)]
        for _, r in picked:
            lines.append(",".join(_fmt(r.get(c)) for c in cols))
        return "\n".join(lines)

    def _residuals(self, window_s):
        now = self.shadow.window(window_s, before=self.trigger["t"] if self.trigger else None)
        start = now[0][0] if now else None
        base = [(t, r) for t, r in self.shadow.window(2 * window_s, before=start) if t < start] if start is not None else []
        out = {}
        for col in RESIDUALS:
            a = [r[col] for _, r in now if isinstance(r.get(col), (int, float))]
            b = [r[col] for _, r in base if isinstance(r.get(col), (int, float))]
            if a:
                out[col] = {"last_window_mean": round(sum(a) / len(a), 4), "last_window_abs_max": round(max(abs(x) for x in a), 4),
                            "earlier_window_mean": round(sum(b) / len(b), 4) if b else None}
        return out

    def load_skeletons(self):
        """Reads every agent skeleton the workflow names (agent_skeleton.py), before anything touches the machine."""
        self.skeletons, errors = {}, []
        for step in self.d.get("steps", []):
            for row in (step.get("agents") or []) if step.get("type") == "agent" else []:
                sid = row.get("agent") if isinstance(row, dict) else None
                if sid and sid not in self.skeletons:
                    skeleton, problems = agent_skeleton.load(sid)
                    errors += ["agent %s: %s" % (sid, p) for p in problems]
                    self.skeletons[sid] = skeleton
        return errors

    def agent_configs(self, step):
        """The agents of an agent step: its "agents" list (up to workflow.MAX_AGENTS), or one with the workflow's agent.
        An entry may name a skeleton ("agent": id): its architecture, run with the entry's provider and model. What
        is left out comes from the skeleton, then the step, then the workflow's agent."""
        base = self.d.get("agent") or {}
        rows = step.get("agents") or [{}]
        if any(r.get("agent") and r["agent"] not in self.skeletons for r in rows):
            errors = self.load_skeletons()
            if errors:
                raise RuntimeError("; ".join(errors))
        out = []
        for n, row in enumerate(rows):
            skeleton = self.skeletons.get(row.get("agent")) or {} if row.get("agent") else {}
            pick = lambda key, default: row.get(key, skeleton.get(key, step.get(key, default)))  # noqa: E731
            provider = row.get("provider") or base.get("provider", "fake")
            model = row.get("model", "") if row.get("provider") else base.get("model", "")
            name = "%s%s%s" % (skeleton["id"] + " · " if skeleton else "", provider, " " + model if model else "")
            out.append({"n": n + 1, "label": row.get("label") or ("%d · %s" % (n + 1, name) if len(rows) > 1 else name),
                        "provider": provider, "model": model,
                        "max_tokens": int(row.get("max_tokens") or base.get("max_tokens", 800)),
                        "info": pick("info", list(workflow.INFO_BLOCKS)),
                        "window_s": float(pick("window_s", 60)),
                        "message": row.get("message") or skeleton.get("message") or step.get("message") or workflow.DEFAULT_MESSAGE,
                        "skeleton": skeleton or None})
        return out

    # ---- what an agent may call: the machine and the twin up to the trigger, and its knowledge
    def frozen(self, seconds):
        """Rows of the last `seconds` before the trigger, with the columns an agent never sees taken out."""
        return [(t, {k: v for k, v in r.items() if visible(k)})
                for t, r in self.shadow.window(min(float(seconds), 1200.0), before=self.trigger["t"] if self.trigger else None)]

    def knowledge(self, cfg):
        spec = (cfg["skeleton"] or {}).get("rag")
        if not spec:
            return None
        folder = agent_skeleton.knowledge_folder(spec["folder"])
        with self.lock_kb:
            if folder not in self.kbs:
                self.kbs[folder] = rag.Knowledge(folder)
            return self.kbs[folder]

    def tools(self, cfg):
        skeleton = cfg["skeleton"] or {}
        allowed = skeleton.get("tools") or {}
        out = []
        seconds = {"type": "number", "description": "seconds before the trigger, up to 1200"}
        if allowed.get("physical"):
            out.append(agent_loop.Tool(
                "machine_columns", "The machine's measured columns with their last value before the trigger.",
                {"type": "object", "properties": {}},
                lambda a: {k: v for k, v in (self.frozen(5)[-1][1] if self.frozen(5) else {}).items() if kind(k) == "machine"}))
            out.append(agent_loop.Tool(
                "machine_rows", "Rows of machine columns (CSV, downsampled), ending at the trigger.",
                {"type": "object", "properties": {"columns": {"type": "array", "items": {"type": "string"}}, "seconds": seconds,
                                                   "points": {"type": "integer", "description": "rows returned, up to 120"}}},
                lambda a: self.rows_csv(a, "machine")))
        if allowed.get("dt"):
            out.append(agent_loop.Tool(
                "twin_residuals", "Measurement minus twin for each signal: mean and largest value in the last seconds, and the mean of the seconds before.",
                {"type": "object", "properties": {"seconds": seconds}},
                lambda a: self._residuals(min(float(a.get("seconds") or 60), 600.0))))
            out.append(agent_loop.Tool(
                "twin_rows", "Rows of twin columns (*_twin, *_sync, innovation_*, residual_mm) next to t_s (CSV, downsampled), ending at the trigger.",
                {"type": "object", "properties": {"columns": {"type": "array", "items": {"type": "string"}}, "seconds": seconds,
                                                   "points": {"type": "integer", "description": "rows returned, up to 120"}}},
                lambda a: self.rows_csv(a, "twin")))
        spec = skeleton.get("rag") or {}
        if spec.get("mode") == "tool":
            out.append(agent_loop.Tool(
                "search_knowledge", "Search this agent's knowledge files; returns the best chunks with their file.",
                {"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer"}}, "required": ["query"]},
                lambda a: self.knowledge(cfg).search(str(a.get("query") or ""), int(a.get("k") or spec.get("k", 4)))))
        return out

    def rows_csv(self, args, group):
        rows = self.frozen(float(args.get("seconds") or 60))
        if not rows:
            return "no rows"
        have = [c for c in rows[-1][1] if kind(c) == group]
        wanted = [c for c in (args.get("columns") or have) if c in have][:12]
        if not wanted:
            return {"error": "none of those columns; there are: %s" % ", ".join(have)}
        points = max(2, min(int(args.get("points") or MAX_POINTS), 120))
        picked = rows[::max(1, len(rows) // points)]
        cols = ["t_s"] + [c for c in wanted if c != "t_s"]
        return "\n".join([",".join(cols)] + [",".join(_fmt(r.get(c)) for c in cols) for _, r in picked])

    def prompt(self, cfg):
        """What one agent is told. Every window ends at the trigger, so all the agents of a step see the same rows."""
        info, window_s = cfg["info"], cfg["window_s"]
        act = next((s for s in self.d["steps"] if s.get("type") == "act"), {})
        parts = [cfg["message"], ""]
        spec = (cfg["skeleton"] or {}).get("rag") or {}
        if spec and spec.get("mode", "context") == "context":
            found = self.knowledge(cfg).search(self.rag_query(cfg), int(spec.get("k", 4)))
            parts += ["From your knowledge files (best matches):"]
            parts += ["[%s #%d]\n%s" % (f["source"], f["chunk"], f["text"]) for f in found] or ["(nothing matched)"]
            parts.append("")
        if "machine_info" in info:
            meta = self.shadow.meta.get("meta") or {}
            parts += ["Machine: %s (digital twin machine profile %s). Rows at about 10 Hz; t_s is device time in seconds."
                      % (meta.get("device", "FrED 3.0"), self.d.get("machine") or "default"), ""]
        if "inputs" in info:
            parts += ["Setpoints sent in this run: " + (json.dumps(self.inputs) if self.inputs else "none"), ""]
        if "fault_catalog" in info:
            parts.append("Known faults (id: description):")
            parts += ["- %s: %s" % (f["id"], f["label"]) for f in self.faults_list] or ["- (list unavailable)"]
            parts += ["- none: nothing wrong", ""]
        if "twin_residuals" in info:
            parts += ["Measurement minus twin, last %.0f s versus the %.0f s before:" % (window_s, window_s),
                      json.dumps(self._residuals(window_s), indent=1), ""]
        if "telemetry_window" in info:
            parts += ["Telemetry of the last %.0f s (CSV, downsampled):" % window_s, self._telemetry(window_s), ""]
        allowed = act.get("allowed", [])
        if allowed:
            parts.append("Setpoints you may change in action.set: " + ", ".join(allowed))
        return "\n".join(parts)

    def rag_query(self, cfg):
        """What the context mode searches for: the message and the signals whose residual moved most."""
        moved = sorted(self._residuals(cfg["window_s"]).items(),
                       key=lambda kv: -abs((kv[1]["last_window_mean"] or 0) - (kv[1]["earlier_window_mean"] or 0)))
        return cfg["message"] + " " + " ".join(k.replace("_", " ") for k, _ in moved[:2])

    def system(self, cfg):
        skeleton = cfg["skeleton"] or {}
        head = skeleton.get("system", "").strip()
        return "\n\n".join(x for x in (head, SYSTEM, WITH_TOOLS if self.tools(cfg) else "") if x)

    def ask(self, cfg, user, slot):
        """One agent's answer, in a slot of its provider (a semaphore); a rate-limited or busy call is tried again
        after RETRY_WAITS_S, keeping the slot, and a call that still fails is kept as the agent's error.
        "seconds" is the last call alone; "waited_s" the queue for a slot and the waits between tries."""
        asked = time.time()
        system, tools, calls = self.system(cfg), self.tools(cfg), []
        with slot:
            waited, tries = time.time() - asked, 0
            while True:
                tries += 1
                started = time.time()
                try:
                    if tools:
                        out = agent_loop.run_agent(cfg["provider"], cfg["model"], system, user, tools, cfg["max_tokens"],
                                                   int((cfg["skeleton"] or {}).get("max_steps", agent_loop.MAX_STEPS)))
                        text, usage, calls = out["text"], out["usage"], out["calls"]
                    else:
                        text, usage = llm.complete(cfg["provider"], cfg["model"], system, user, cfg["max_tokens"])
                    error = None
                except Exception as exc:  # noqa: BLE001
                    text, usage, error = "", None, "%s: %s" % (type(exc).__name__, exc)
                    if getattr(exc, "status", None) in llm.RETRYABLE and tries <= len(RETRY_WAITS_S) and not self.abort.is_set():
                        pause = RETRY_WAITS_S[tries - 1] * random.uniform(0.8, 1.2)   # spread, so the agents do not retry together
                        self.emit({"step": -1, "status": "agent_retry", "t_wall": round(time.time() - self.started, 1),
                                   "agent": cfg["label"], "text": error, "wait_s": round(pause, 1)})
                        self.abort.wait(pause)
                        waited += pause
                        continue
                break
        answer = (llm.parse_json(text) or {}) if text else {}
        return {**cfg, "system": system, "user": user, "answer_text": text, "answer": answer, "usage": usage,
                "tools": [t.name for t in tools], "calls": calls,
                "error": error, "seconds": round(time.time() - started, 1), "waited_s": round(waited, 1), "tries": tries}

    def do_agent(self, i, step):
        """Asks every agent of the step at once, on the same rows; self.agent is the first one (or the one act uses)."""
        configs = self.agent_configs(step)
        prompts = [self.prompt(cfg) for cfg in configs]
        results = [None] * len(configs)
        per_provider = int(step.get("per_provider") or workflow.PER_PROVIDER)
        slots = {cfg["provider"]: threading.Semaphore(per_provider) for cfg in configs}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(configs)) as pool:
            futures = {pool.submit(self.ask, cfg, user, slots[cfg["provider"]]): n for n, (cfg, user) in enumerate(zip(configs, prompts))}
            for done in concurrent.futures.as_completed(futures):
                got = results[futures[done]] = done.result()
                if got["error"]:
                    self.note(i, "agent_error", agent=got["label"], text=got["error"], seconds=got["seconds"])
                else:
                    self.note(i, "answered", agent=got["label"], fault=got["answer"].get("fault"),
                              confidence=got["answer"].get("confidence"), seconds=got["seconds"], waited_s=got["waited_s"], tries=got["tries"],
                              calls=[c.get("name") for c in got["calls"]])
        self.agents = results
        act = next((s for s in self.d["steps"] if s.get("type") == "act"), {})
        self.agent = results[min(int(act.get("agent", 1)), len(results)) - 1]
        if all(r["error"] for r in results):
            raise RuntimeError("no agent answered: %s" % results[0]["error"])

    def do_act(self, i, step):
        """Only one agent may change the machine (act.agent, 1 = the first); every proposal is kept in run.json."""
        mode = step.get("mode", "propose")
        for got in self.agents:
            said = got["answer"].get("action")
            got["proposed"] = said.get("set") if isinstance(said, dict) and isinstance(said.get("set"), dict) else {}
        answer = (self.agent or {}).get("answer") or {}
        action = answer.get("action") if isinstance(answer.get("action"), dict) else {"text": str(answer.get("action", ""))}
        wanted = action.get("set") if isinstance(action.get("set"), dict) else {}
        allowed = step.get("allowed", [])
        values = {k: v for k, v in wanted.items() if k in allowed and isinstance(v, (int, float)) and not isinstance(v, bool)}
        self.action = {"mode": mode, "text": action.get("text", ""), "proposed": wanted, "applied": {}, "reply": None}
        if mode == "apply" and values:
            before = len(self.shadow.events)
            self.shadow.send({"cmd": "actuate", "set": values})
            reply = self._wait_event(("actuated", "refused"), before, 15)
            self.action["reply"] = reply
            if reply and "actuated" in reply:
                self.action["applied"] = values
                self.inputs.update(values)
        self.action["agent"] = (self.agent or {}).get("label")
        self.note(i, mode, agent=self.action["agent"], proposed=wanted, applied=self.action["applied"])

    def do_evaluate(self, i, step):
        self._fault_started()
        truth = self.injected[0]["kind"] if self.injected else "none"
        said = str(((self.agent or {}).get("answer") or {}).get("fault", "")).strip()
        each = []
        for got in self.agents:
            name = str(got["answer"].get("fault", "")).strip()
            got["correct"] = None if got["error"] else name == truth
            each.append({"agent": got["label"], "provider": got["provider"], "model": got["model"], "said": name,
                         "correct": got["correct"], "error": got["error"], "seconds": got["seconds"],
                         "waited_s": got.get("waited_s"), "tries": got.get("tries"),
                         "architecture": (got.get("skeleton") or {}).get("id"), "calls": len(got.get("calls") or [])})
        self.verdict = {"truth": truth, "said": said, "correct": said == truth, "agent": (self.agent or {}).get("label"),
                        "agents": each, "correct_agents": sum(1 for x in each if x["correct"]),
                        "trigger": self.trigger, "detection_latency_s": (self.trigger or {}).get("latency_s")}
        self.note(i, "verdict", **self.verdict)

    def do_disconnect(self, i, step):
        if step.get("stop_machine", True):
            self.stop_machine(i)

    def stop_machine(self, i):
        if self.link and not getattr(self, "_stopped", False):
            self._stopped = True
            reply = self.link.ask({"stop": True})
            self.note(i, "stop_machine", reply=reply)

    # ---- end
    def close(self):
        """Also after an error: what the workflow started on the machine stops when it says stop_machine."""
        if any(s.get("type") == "disconnect" and s.get("stop_machine", True) for s in self.d.get("steps", [])):
            try:
                self.stop_machine(-1)
            except Exception:  # noqa: BLE001
                pass
        if self.shadow:
            self._fault_started()
            self.shadow.stop()
        if self.link:
            self.link.close()

    def failure_reports(self):
        """In each fault clip of the shadow (failures/fault_<id>_<kind>/): failure.json and report.md with the run's
        trigger, what every agent said and did, and the verdict, next to the video, rows and fault.json."""
        out = []
        for clip in list(getattr(self.shadow, "clips", None) or []):
            folder = clip.get("folder")
            if not folder or not os.path.isdir(folder):
                continue
            injected = next((f for f in self.injected if f.get("id") == clip.get("fault_id")), None)
            agents = [{"label": a.get("label"), "architecture": (a.get("skeleton") or {}).get("id"),
                       "provider": a.get("provider"), "model": a.get("model"), "error": a.get("error"),
                       "said": (a.get("answer") or {}).get("fault"), "confidence": (a.get("answer") or {}).get("confidence"),
                       "evidence": (a.get("answer") or {}).get("evidence"), "action": (a.get("answer") or {}).get("action"),
                       "correct": a.get("correct"), "tool_calls": [c.get("name") for c in a.get("calls") or []],
                       "seconds": a.get("seconds")} for a in self.agents]
            report = {"run": self.id, "workflow": self.d.get("name"), "fault": injected or clip, "trigger": self.trigger,
                      "verdict": getattr(self, "verdict", None), "agents": agents if injected else [],
                      "action": self.action if injected else None, "clip": clip}
            with open(os.path.join(folder, "failure.json"), "w", encoding="utf-8") as fh:
                json.dump(report, fh, indent=2, ensure_ascii=False, default=str)
            with open(os.path.join(folder, "report.md"), "w", encoding="utf-8") as fh:
                fh.write(_report_md(report))
            out.append(folder)
        return out

    def finish(self, ok, error=""):
        failures = self.failure_reports() if self.shadow else []
        run = {"failures": failures, "id": self.id, "ok": ok, "error": error, "workflow": self.d, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.started)),
               "seconds": round(time.time() - self.started, 1), "inputs": self.inputs, "injected": self.injected,
               "trigger": self.trigger, "agent": self.agent, "agents": self.agents, "action": self.action,
               "verdict": getattr(self, "verdict", None), "fault_list_source": None, "log": self.log,
               "shadow_csv": os.path.join(self.dir, "shadow.csv")}
        with open(os.path.join(self.dir, "run.json"), "w", encoding="utf-8") as fh:
            json.dump(run, fh, indent=2, ensure_ascii=False)
        saved = {"file": os.path.join(self.dir, "run.json"), "cloud": None}
        if cloud.configured() and self.d.get("save_cloud", True):
            verdict = run["verdict"] or {}
            started = datetime.datetime.fromtimestamp(self.started).astimezone().isoformat(timespec="seconds")   # with offset
            row = {"id": self.id, "workflow": self.d["name"], "started_at": started,
                   "fault": verdict.get("truth"), "diagnosis": verdict.get("said"), "correct": verdict.get("correct"),
                   "provider": (self.agent or {}).get("provider"), "model": (self.agent or {}).get("model"),
                   "trigger_s": (self.trigger or {}).get("latency_s"), "run": run}
            try:
                cloud.insert("workflow_runs", row)
                saved["cloud"] = "workflow_runs"
            except cloud.CloudError as exc:
                saved["cloud"] = "failed: %s" % exc
        self.emit({"end": True, "ok": ok, "error": error, "verdict": run["verdict"], "saved": saved})
        return run


def _report_md(report):
    """The failure folder in words, for the person who receives it."""
    fault, clip, trigger, verdict = report["fault"] or {}, report["clip"], report["trigger"] or {}, report["verdict"] or {}
    lines = ["# Failure: %s" % fault.get("kind", clip.get("kind")), "",
             "Run `%s` of the workflow *%s*." % (report["run"], report["workflow"]), "",
             "- Injected at t = %s s, ended at t = %s s (device time)." % (fault.get("start_t"), fault.get("end_t")),
             "- Trigger: %s, %s s after the fault started." % (trigger.get("reason", "none"), trigger.get("latency_s")),
             "- Microscope camera: %s frames%s; webcam: %s frames%s; rows: %s." % (
                 clip.get("frames"), ", video.mp4" if clip.get("video") else "", clip.get("webcam_frames") or 0,
                 ", webcam/video.mp4" if clip.get("webcam_video") else "", clip.get("rows")),
             ""]
    if report["agents"]:
        lines += ["| Agent | Architecture | Said | Correct | Tools |", "| --- | --- | --- | --- | --- |"]
        lines += ["| %s | %s | %s | %s | %s |" % (a["label"], a["architecture"] or "", a["error"] or a["said"] or "",
                                                  "" if a["correct"] is None else ("yes" if a["correct"] else "no"),
                                                  ", ".join(a["tool_calls"])) for a in report["agents"]]
        lines += ["", "Verdict: injected `%s`, the acting agent said `%s`." % (verdict.get("truth"), verdict.get("said")), ""]
    lines += ["Files: `video.mp4` and `frames/` (microscope camera), `webcam/` (the same for the overview webcam, when",
              "there is one), `frames.csv` (frame times), `rows.csv` (machine, twin and IG",
              "columns, from 30 s before to 30 s after the fault), `fault.json`, `failure.json` (all of this as data).", ""]
    return "\n".join(lines)


def _fmt(v):
    if isinstance(v, float):
        return "%.4g" % v
    return "" if v is None else str(v)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("workflow", help="JSON file of the workflow")
    ap.add_argument("--out", default=os.path.join(ROOT, "outputs", "workflows", "runs"), help="folder of the runs")
    ap.add_argument("--dry", action="store_true", help="validate only")
    ap.add_argument("--no-stdin", action="store_true", help="do not watch stdin for {\"cmd\": \"stop\"}")
    args = ap.parse_args(argv)
    definition, errors = workflow.load(args.workflow)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}))
        return 1
    if args.dry:
        print(json.dumps({"ok": True, "name": definition["name"], "steps": [s["type"] for s in definition["steps"]]}))
        return 0
    result = Run(definition, args.out).run(watch_stdin=not args.no_stdin)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
