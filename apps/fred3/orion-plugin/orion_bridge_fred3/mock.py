"""mock.py — A stand-in FrED 3.0 for ``host = "mock"`` (stdlib only).

It is a real TCP server on 127.0.0.1 that speaks the twin-link protocol, so the
plugin talks to it through exactly the same client code as to the Raspberry Pi.
The protocol side (replies, refusal texts, rounding to the GUI spin boxes,
one fault at a time, heartbeat and max-duration clearing) follows
``fred3-device-mod``. The *plant* is a toy: it only has to move in the right
direction, like ``fake_hw.py`` on the machine side. Do not read physics into it.

Differences from the real machine, on purpose:
  * the operator toggles ("allow teleop", "allow fault injection") are
    constructor arguments, because there is no operator;
  * every loop starts already running (on the real machine nothing runs until
    the operator presses play);
  * after a ``stop`` the loops stay stopped — as on the real machine, the remote
    cannot start them again.
"""

from __future__ import annotations

import json
import math
import random
import socket
import threading
import time
from typing import Any, Dict, List, Optional

from . import protocol

AMBIENT_C = 22.0
VIDEO_EVERY_ROWS = 2        # one camera frame every 2 rows (5 fps) to the clients that asked for video
# a 48x24 gray frame with a dark band: the toy camera (a real FrED sends its camera, frame_stream.py)
MOCK_JPEG_B64 = ("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAYADADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDrKK81/wCKm/6i/wD5Eo/4qb/qL/8AkSgD0qivNf8Aipv+ov8A+RKP+Km/6i//AJEoA9KorzX/AIqb/qL/APkSj/ipv+ov/wCRKAPSqKKKACiiigAooooA/9k=")
COLUMNS = (
    ["t_s", "t_epoch", "event", "label", "phase", "fault"]
    + list(protocol.LOOP_FLAGS.values())
    + ["target_temperature_C", "extrusion_motor_rpm", "fan_duty_pct", "target_diameter_mm",
       "motor_setpoint_rpm", "temperature_raw_C", "temperature_filtered_C",
       "temperature_setpoint_logged_C", "heater_duty_pct", "diameter_mm", "spooler_rpm",
       "spooler_setpoint_rpm", "spooler_duty_pct", "ig_mm_latest", "ig_mm_mean_window",
       "ig_age_s", "ig_connected", "esp32_connected", "esp32_status_age_s", "esp32_comm_fault",
       "temperature_true_C", "spooler_rpm_true", "extruder_rpm_applied", "fan_duty_applied_pct",
       "extruder_spin_rpm", "fans_spin_pct"]
)


class MockFred3Server:
    def __init__(self, *, control_enabled: bool = True, faults_enabled: bool = True,
                 legacy: bool = False, time_scale: float = 1.0, row_period_s: float = 0.1,
                 heartbeat_s: float = protocol.FAULT_HEARTBEAT_S,
                 fault_max_s: float = protocol.FAULT_MAX_S, seed: int = 0,
                 remote_permit: bool = True, remote_loops: bool = True):
        self.control_enabled = bool(control_enabled)
        self.faults_enabled = bool(faults_enabled)
        self.remote_permit = bool(remote_permit)    # False: TWIN_REMOTE_PERMIT=0 on the machine
        self.operator_locked: set = set()           # buttons the operator switched OFF by hand
        self.remote_loops = bool(remote_loops)      # False: TWIN_REMOTE_LOOPS=0 on the machine
        self.remote_started: set = set()            # loops a PC started and still answers for
        self.remote_until = 0.0
        self.machine_ready = True                   # False: ESP32 or camera not connected
        self.camera = True                          # False: no camera feed, a video request gets camera false
        self.webcam = True                          # the overview webcam (cam "webcam") next to the microscope
        self.video_clients: set = set()
        self.frame_n = 0
        self.legacy = bool(legacy)              # True: ignore "stop" / "status" like the older GUI
        self.time_scale = float(time_scale)     # >1 speeds the toy plant up (tests)
        self.row_period_s = float(row_period_s)
        self.heartbeat_s = float(heartbeat_s)
        self.fault_max_s = float(fault_max_s)
        self.rng = random.Random(seed)

        self.lock = threading.Lock()
        self.setpoints: Dict[str, float] = {k: float(v["gui_default"])
                                            for k, v in protocol.SETPOINTS.items()}
        self.loops = {"temperature_closed_loop": True, "heater_open_loop": False,
                      "spooler_closed_loop": True, "spooler_open_loop": False,
                      "diameter_loop": False, "extruder": True, "fans": True}
        self.fault = ""
        self.fault_until = 0.0
        self.last_ping = 0.0
        self.phase = ""
        self.events: List[str] = []
        self.pings = 0
        self.stops = 0

        self.T = AMBIENT_C
        self.T_filtered = AMBIENT_C
        self.rpm = 0.0
        self.d = 0.0

        self.port = 0
        self.stamp = time.strftime("mock_%Y%m%d_%H%M%S")
        self.t0 = time.time()
        self.running = False
        self.server: Optional[socket.socket] = None
        self.clients: List[socket.socket] = []
        self.client_locks: Dict[socket.socket, threading.Lock] = {}

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> "MockFred3Server":
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.port = self.server.getsockname()[1]
        self.running = True
        threading.Thread(target=self._accept, name="fred3-mock-accept", daemon=True).start()
        threading.Thread(target=self._simulate, name="fred3-mock-plant", daemon=True).start()
        return self

    def stop(self) -> None:
        self.running = False
        try:
            if self.server is not None:
                self.server.close()
        except OSError:
            pass
        with self.lock:
            clients, self.clients = self.clients, []
        for conn in clients:
            self._close(conn)

    @staticmethod
    def _close(conn: socket.socket) -> None:
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    # ── operator actions (what a person would do at the machine) ──────────────

    def operator_set_control(self, enabled: bool) -> None:
        self.control_enabled = bool(enabled)
        (self.operator_locked.discard if enabled else self.operator_locked.add)("control")

    def operator_set_faults(self, enabled: bool) -> None:
        self.faults_enabled = bool(enabled)
        (self.operator_locked.discard if enabled else self.operator_locked.add)("faults")
        if not enabled:
            self._set_fault("", "injection turned off")

    def _request_loops(self, what: Any, max_s: Any, reply) -> None:
        """Same checks, in the same order, as the GUI's control.TwinControl.loops / _on_loops."""
        if not self.remote_loops:
            reply({"refused": "remote play is disabled on this FrED (TWIN_REMOTE_LOOPS=0): press play at the machine"})
            return
        if not isinstance(what, dict) or not what:
            reply({"refused": "nothing to start or stop"})
            return
        for key, value in what.items():
            if key not in protocol.REMOTE_LOOPS:
                reply({"refused": "%s cannot be started or stopped remotely (only: %s)"
                                  % (key, ", ".join(protocol.REMOTE_LOOPS))})
                return
            if not isinstance(value, bool):
                reply({"refused": "%s must be true or false" % key})
                return
        try:
            max_s = protocol.REMOTE_LOOPS_DEFAULT_S if max_s is None else float(max_s)
        except (TypeError, ValueError):
            reply({"refused": "max_s is not a number"})
            return
        max_s = min(max(max_s, protocol.REMOTE_LOOPS_MIN_S), protocol.REMOTE_LOOPS_MAX_S)
        starts = [k for k in ("fans", "temperature", "spooler", "extruder") if what.get(k) is True]
        stops = [k for k in ("extruder", "spooler", "temperature", "fans") if what.get(k) is False]
        with self.lock:
            loops, setpoint, temperature = dict(self.loops), self.setpoints["target_temperature_C"], self.T
        if starts:
            if not self.control_enabled:
                reply({"refused": "control is off: press 'Allow teleop / twin control' in the FrED window"})
                return
            if not self.machine_ready:
                reply({"refused": "the machine is not ready (ESP32 or camera not connected): nothing was started"})
                return
            if "temperature" in starts and loops["heater_open_loop"]:
                reply({"refused": "temperature: the heater is running in open loop (PWM) at the machine; "
                                  "stop it there first"})
                return
            if "spooler" in starts and loops["spooler_open_loop"]:
                reply({"refused": "spooler: the spooler is running in open loop (PWM) at the machine; "
                                  "stop it there first"})
                return
            if "spooler" in starts and loops["diameter_loop"]:
                reply({"refused": "spooler: the diameter section is in closed loop at the machine and owns the spooler"})
                return
            if "extruder" in starts and not loops["extruder"]:
                if not loops["temperature_closed_loop"]:
                    reply({"refused": "extruder: the closed-loop temperature is not running. Start temperature "
                                      "first and wait for it to reach the setpoint; extruding through a cold "
                                      "nozzle jams the machine"})
                    return
                if temperature < setpoint - protocol.EXTRUDE_MARGIN_C:
                    reply({"refused": "extruder: the nozzle is at %.0f C and the setpoint is %.0f C. It starts "
                                      "within %.0f C of the setpoint; extruding through a cold nozzle jams the "
                                      "machine" % (temperature, setpoint, protocol.EXTRUDE_MARGIN_C)})
                    return
        done: Dict[str, List[str]] = {"started": [], "stopped": [], "already": []}
        with self.lock:
            for name in stops:
                key = protocol.REMOTE_LOOPS[name]
                done["stopped" if self.loops[key] else "already"].append(name)
                self.loops[key] = False
                self.remote_started.discard(name)
            for name in starts:
                key = protocol.REMOTE_LOOPS[name]
                done["already" if self.loops[key] else "started"].append(name)
                self.loops[key] = True
                self.remote_started.add(name)
            if starts:
                self.remote_until = time.time() + max_s
            self.events.append("remote_loops " + " ".join(
                "%s=%s" % (k, "on" if v else "off") for k, v in what.items()))
            body = dict(done, loops=dict(self.loops), remote_started=sorted(self.remote_started),
                        remote_stop_in_s=(max(0, int(round(self.remote_until - time.time())))
                                          if self.remote_started else None))
        reply({"loops_ack": body})

    def _expire_remote_loops(self) -> None:
        """The plant thread calls this every step: the dead man of remotely started loops."""
        with self.lock:
            if not self.remote_started or time.time() <= self.remote_until:
                return
            stopped = [n for n in ("extruder", "spooler", "temperature") if n in self.remote_started]
            for name in stopped:
                self.loops[protocol.REMOTE_LOOPS[name]] = False
            self.remote_started.clear()
            if stopped:
                self.events.append("remote_loops_expired " + " ".join(stopped))

    def _request_permit(self, what: Any, reply) -> None:
        """Same checks, in the same order, as the GUI's control.TwinControl.permit."""
        if not self.remote_permit:
            reply({"refused": "remote permission changes are disabled on this FrED (TWIN_REMOTE_PERMIT=0): "
                              "press the button at the machine"})
            return
        if not isinstance(what, dict) or not what:
            reply({"refused": "nothing to permit"})
            return
        for key, value in what.items():
            if key not in ("control", "faults"):
                reply({"refused": "unknown permission %s" % key})
                return
            if not isinstance(value, bool):
                reply({"refused": "%s must be true or false" % key})
                return
        for key, on in what.items():
            if on and key in self.operator_locked:
                reply({"refused": "the operator turned %s off at the machine; it stays off until the "
                                  "operator turns it on there"
                                  % ("teleop" if key == "control" else "fault injection")})
                return
        if "control" in what:
            self.control_enabled = what["control"]
        if "faults" in what:
            self.faults_enabled = what["faults"]
            if not what["faults"]:
                self._set_fault("", "injection turned off")
        with self.lock:
            self.events.append("remote_permit " + " ".join(
                "%s=%s" % (k, "on" if v else "off") for k, v in what.items()))
        reply({"permit_ack": {"control_enabled": self.control_enabled,
                              "faults_enabled": self.faults_enabled}})

    # ── network ───────────────────────────────────────────────────────────────

    def _accept(self) -> None:
        while self.running:
            try:
                conn, _addr = self.server.accept()
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                self.clients.append(conn)
                self.client_locks[conn] = threading.Lock()
            meta = {"machine": "edu_fred_3.0", "twin_machine": "fred3", "mock": True,
                    "sample_period_s": self.row_period_s, "columns": list(COLUMNS),
                    "gui": "orion_bridge_fred3 built-in mock (toy plant, not the real machine)"}
            self._send(conn, {"meta": meta, "stamp": self.stamp})
            threading.Thread(target=self._serve, args=(conn,), name="fred3-mock-client",
                             daemon=True).start()

    def _send(self, conn: socket.socket, msg: Dict[str, Any]) -> None:
        lock = self.client_locks.get(conn)
        if lock is None:
            return
        try:
            with lock:
                conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _serve(self, conn: socket.socket) -> None:
        buf = b""
        try:
            while self.running:
                try:
                    chunk = conn.recv(4096)
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(msg, dict):
                        self._handle(conn, msg)
        finally:
            with self.lock:
                if conn in self.clients:
                    self.clients.remove(conn)
                self.video_clients.discard(conn)
                self.client_locks.pop(conn, None)
            self._close(conn)
            # An injected fault never outlives the client that asked for it.
            self._set_fault("", "twin disconnected")

    # ── requests (same order of checks as twin_link._read_client) ─────────────

    def _handle(self, conn: socket.socket, msg: Dict[str, Any]) -> None:
        req_id = msg.get("id")

        def reply(body: Dict[str, Any]) -> None:
            self._send(conn, dict(body, id=req_id))

        if "video" in msg:
            with self.lock:
                (self.video_clients.add if msg["video"] else self.video_clients.discard)(conn)
            cams = (["microscope"] if self.camera else []) + (["webcam"] if self.webcam else [])
            reply({"video_ack": bool(msg["video"]), "camera": bool(cams), "cameras": cams})
        elif "ping" in msg:
            self.last_ping = time.time()
            self.pings += 1
        elif "fault" in msg:
            self._request_fault(msg["fault"], msg.get("max_s"), reply)
        elif "stop" in msg:
            if not self.legacy:
                self._stop_everything()
                reply({"stop_ack": True})
        elif "status" in msg:
            if not self.legacy:
                with self.lock:
                    body = {"control_enabled": self.control_enabled,
                            "faults_enabled": self.faults_enabled,
                            "fault": self.fault or None, "phase": self.phase or None,
                            "esp32_connected": True, "loops": dict(self.loops),
                            "remote_permit": self.remote_permit,
                            "operator_locked": sorted(self.operator_locked),
                            "remote_loops": self.remote_loops,
                            "remote_started": sorted(self.remote_started),
                            "remote_stop_in_s": (max(0, int(round(self.remote_until - time.time())))
                                                 if self.remote_started else None)}
                reply({"status_ack": body})
        elif "permit" in msg:
            if not self.legacy:                     # the older GUI drops messages it does not know
                self._request_permit(msg["permit"], reply)
        elif "loops" in msg:
            if not self.legacy:
                self._request_loops(msg["loops"], msg.get("max_s"), reply)
        elif "phase" in msg:
            self._request_phase(msg["phase"], msg.get("note"), reply)
        elif "set" in msg:
            self._request_set(msg["set"], reply)

    def _request_set(self, values: Any, reply) -> None:
        if not self.control_enabled:
            reply({"refused": "control is off: tick 'Allow digital twin control' in the FrED window"})
            return
        clean: Dict[str, float] = {}
        for key, value in (values or {}).items():
            if key not in protocol.SETPOINTS:
                reply({"refused": "%s cannot be set remotely" % key})
                return
            try:
                clean[key] = float(value)
            except (TypeError, ValueError):
                reply({"refused": "%s is not a number" % key})
                return
        if not clean:
            reply({"refused": "nothing to set"})
            return
        with self.lock:
            if "motor_setpoint_rpm" in clean and self.loops["diameter_loop"]:
                reply({"refused": "motor_setpoint_rpm: the diameter loop is running "
                                  "(the ESP32 sets the spooler rpm)"})
                return
            applied: Dict[str, Any] = {}
            for key, value in clean.items():
                spec = protocol.SETPOINTS[key]
                value = min(max(value, spec["min"]), spec["max"])     # a Qt spin box clamps
                value = protocol.round_like_machine(key, value)
                self.setpoints[key] = value
                applied[key] = int(value) if spec["decimals"] == 0 else value
            self.events.append("twin_set " + " ".join("%s=%s" % kv for kv in applied.items()))
        reply({"ack": applied})

    def _request_phase(self, phase: Any, note: Any, reply) -> None:
        if phase not in protocol.PHASES:
            reply({"refused": "unknown phase %s" % phase})
            return
        note = str(note or "").replace(",", ";").replace("\n", " ")[:protocol.PHASE_NOTE_MAX_CHARS]
        with self.lock:
            self.phase = phase
            self.events.append("phase %s%s" % (phase, (" " + note) if note else ""))
        reply({"phase_ack": phase, "note": note})

    def _request_fault(self, kind: Any, max_s: Any, reply) -> None:
        if not kind:
            self._set_fault("", "ended by the twin")
            reply({"fault_ack": ""})
            return
        if not self.faults_enabled:
            reply({"refused": "fault injection is off: tick 'Allow fault injection' in the FrED window"})
            return
        if kind not in protocol.FAULTS:
            reply({"refused": "%s cannot be injected on the machine (twin only)" % kind})
            return
        try:
            max_s = min(float(max_s or self.fault_max_s), self.fault_max_s)
        except (TypeError, ValueError):
            max_s = self.fault_max_s
        self.last_ping = time.time()
        self.fault_until = time.time() + max_s
        self._set_fault(kind)
        reply({"fault_ack": kind})

    def _set_fault(self, kind: str, reason: str = "") -> None:
        with self.lock:
            old = self.fault
            if kind == old:
                return
            self.fault = kind
            if old:
                self.events.append(("fault_off %s %s" % (old, reason)).strip())
            if kind:
                self.events.append("fault_on %s" % kind)

    def _stop_everything(self) -> None:
        self._set_fault("", "stop")
        with self.lock:
            for key in self.loops:
                self.loops[key] = False
            self.remote_started.clear()
            self.stops += 1
            self.events.append("remote_stop")

    # ── toy plant + row stream ────────────────────────────────────────────────

    def _simulate(self) -> None:
        next_tick = time.time()
        while self.running:
            now = time.time()
            if self.fault:
                if now > self.fault_until:
                    self._set_fault("", "max duration")
                elif now - self.last_ping > self.heartbeat_s:
                    self._set_fault("", "no heartbeat from the twin")
                elif self.T > protocol.FAULT_T_MAX_C:
                    self._set_fault("", "over temperature %.0f C" % self.T)
            self._expire_remote_loops()
            rows = self._step(self.row_period_s * self.time_scale)
            with self.lock:
                clients = list(self.clients)
            for row in rows:
                for conn in clients:
                    self._send(conn, {"row": row})
                self._rows_sent = getattr(self, "_rows_sent", 0) + 1
                cams = (["microscope"] if self.camera else []) + (["webcam"] if self.webcam else [])
                if cams and self._rows_sent % VIDEO_EVERY_ROWS == 0:
                    with self.lock:
                        watchers = [c for c in self.video_clients if c in clients]
                    if watchers:
                        self.frame_n += 1
                        for cam in cams:
                            frame = {"cam": cam, "n": self.frame_n, "t_s": row.get("t_s"), "t_epoch": row.get("t_epoch"),
                                     "w": 48, "h": 24, "jpeg": MOCK_JPEG_B64}
                            for conn in watchers:
                                self._send(conn, {"frame": frame})
            next_tick += self.row_period_s
            delay = next_tick - time.time()
            if delay < -1.0:
                next_tick = time.time()
            elif delay > 0:
                time.sleep(delay)

    def _step(self, dt: float) -> List[Dict[str, Any]]:
        with self.lock:
            sp, loops, fault = dict(self.setpoints), dict(self.loops), self.fault
            events, self.events = self.events, []
            phase = self.phase

        heater_scale = {"heater_degraded": 0.6, "heater_power_loss": 0.3, "supply_sag": 0.42}.get(fault, 1.0)
        offset = 8.0 if fault == "thermistor_drift" else 0.0
        feed_scale = {"feed_slip": 0.7, "feeder_slip": 0.5}.get(fault, 1.0)
        if fault == "feed_surging":
            feed_scale = 0.2 if time.time() % 60.0 < 20.0 else 1.4
        spool_scale = 0.65 if fault in ("bearing_wear", "supply_sag", "spool_friction") else 1.0
        enc = 0.8 if fault in ("encoder_missed", "encoder_fault") else 1.0
        fan_scale = {"fan_degraded": 0.3, "fan_failure": 0.0, "supply_sag": 0.65}.get(fault, 1.0)

        # Heater: feed-forward + proportional on the reading, first-order plant.
        t_sp = sp["target_temperature_C"]
        u = 0.0
        steps = max(1, int(math.ceil(dt / 0.1)))
        for _ in range(steps):
            h = dt / steps
            if loops["temperature_closed_loop"]:
                u = min(1.0, max(0.0, (t_sp - AMBIENT_C) / 180.0 + 0.3 * (t_sp - (self.T + offset))))
            self.T += h * (3.0 * heater_scale * u - (self.T - AMBIENT_C) / 60.0)
        reading = self.T + offset
        self.T_filtered += min(1.0, dt / 0.56) * (reading - self.T_filtered)

        # Spooler: the closed loop holds the *reported* rpm on the setpoint.
        rpm_target = sp["motor_setpoint_rpm"] / enc if loops["spooler_closed_loop"] else 0.0
        self.rpm += min(1.0, dt / (0.4 / spool_scale)) * (rpm_target - self.rpm)
        spool_duty = 0.0 if self.rpm < 0.5 else min(100.0, max(0.0, (self.rpm - 13.2) / 0.47) / spool_scale)

        feed_cmd = sp["extrusion_motor_rpm"] if loops["extruder"] else 0.0
        feed = feed_cmd * feed_scale
        fan_cmd = sp["fan_duty_pct"] if loops["fans"] else 0.0
        fan = fan_cmd * fan_scale

        if feed > 0.01 and self.rpm > 3.0 and self.T > 80.0:
            d_target = 3.0 * math.sqrt(feed / self.rpm) * (1.0 - 0.12 * fan / 100.0)
        else:
            d_target = 0.0
        self.d += min(1.0, dt / 5.0) * (d_target - self.d)

        camera: Any = round(self.d + self.rng.gauss(0.0, 0.003), 4) if self.d > 0.01 else ""
        if camera != "" and fault == "camera_bias":
            camera = round(camera + 0.05, 4)
        if camera != "" and fault == "camera_wobble":
            camera = round(max(0.0, camera + (0.15 if time.time() % 20.0 < 10.0 else -0.15)), 4)
        if fault == "camera_degraded" or fault == "camera_dropout" and self.rng.random() < 0.6:
            camera = ""
        ig = round(self.d + self.rng.gauss(0.0, 0.002), 4) if self.d > 0.01 else ""

        now = time.time()
        base = {c: "" for c in COLUMNS}
        base.update({
            "t_s": round(now - self.t0, 3), "t_epoch": round(now, 3), "event": "", "label": "",
            "phase": phase, "fault": fault,
            "target_temperature_C": int(t_sp),
            "extrusion_motor_rpm": feed_cmd, "extruder_spin_rpm": sp["extrusion_motor_rpm"],
            "fan_duty_pct": fan_cmd, "fans_spin_pct": int(sp["fan_duty_pct"]),
            "target_diameter_mm": sp["target_diameter_mm"],
            "motor_setpoint_rpm": sp["motor_setpoint_rpm"],
            "temperature_raw_C": round(reading + self.rng.gauss(0.0, 0.15), 2),
            "temperature_filtered_C": round(self.T_filtered, 3),
            "temperature_setpoint_logged_C": round(t_sp, 2),
            "heater_duty_pct": round(u * 100.0 * 15.0 / 255.0, 2),
            "diameter_mm": camera,
            "spooler_rpm": round(self.rpm * enc, 3),
            "spooler_setpoint_rpm": round(sp["motor_setpoint_rpm"], 3),
            "spooler_duty_pct": round(spool_duty, 2),
            "ig_mm_latest": ig, "ig_mm_mean_window": ig, "ig_age_s": 0.02, "ig_connected": 1,
            "esp32_connected": 1, "esp32_status_age_s": 0.05, "esp32_comm_fault": 0,
            "temperature_true_C": round(self.T, 2), "spooler_rpm_true": round(self.rpm, 3),
            "extruder_rpm_applied": round(feed, 4), "fan_duty_applied_pct": round(fan, 2),
        })
        for name, column in protocol.LOOP_FLAGS.items():
            base[column] = int(loops[name])
        rows = [dict(base, event=text) for text in events]
        rows.append(base)
        return rows
