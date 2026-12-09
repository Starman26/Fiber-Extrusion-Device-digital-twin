"""A scriptable FrED 3.0 twin-link server for the tests (real TCP, loopback).

Written independently of ``orion_bridge_fred3.mock`` and straight from the
machine-side sources (twin_link.py / twin_control.py / twin_faults.py), so a
misreading of the protocol in the plugin's own mock does not hide here. It has
no plant: rows just mirror the setpoints, the fault, the phase and whatever the
test pokes into ``values``.
"""

from __future__ import annotations

import json
import socket
import threading
import time

SETPOINTS = ("target_temperature_C", "extrusion_motor_rpm", "motor_setpoint_rpm",
             "fan_duty_pct", "target_diameter_mm")
INTEGER = ("target_temperature_C", "fan_duty_pct")
PHASES = ("waiting", "extrusion_ok", "fiber_broke", "insufficient_material", "other")
FAULTS = ("heater_degraded", "thermistor_drift", "feed_slip", "bearing_wear", "encoder_missed",
          "fan_degraded", "camera_bias", "camera_dropout")
FLAGS = ("device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled",
         "dc_motor_close_loop_enabled", "camera_feedback_enabled", "extruder_active", "fans_active")


class FakeTwinServer:
    def __init__(self, port=0, *, control_enabled=True, faults_enabled=True, host_allowed=True,
                 supports_stop=True, supports_status=True, heartbeat_s=6.0, max_s=300.0,
                 supports_permit=True, remote_permit=True, supports_loops=True, remote_loops=True,
                 row_period_s=0.05):
        self.port = port
        self.control_enabled = control_enabled
        self.faults_enabled = faults_enabled
        self.host_allowed = host_allowed
        self.supports_stop = supports_stop
        self.supports_status = supports_status
        self.supports_permit = supports_permit   # False: a GUI from before remote permissions
        self.remote_permit = remote_permit       # False: TWIN_REMOTE_PERMIT=0
        self.operator_locked = set()             # {'control', 'faults'}: switched off by hand
        self.supports_loops = supports_loops     # False: a GUI from before remote play
        self.remote_loops = remote_loops         # False: TWIN_REMOTE_LOOPS=0
        self.system_ready = True
        self.remote_started = set()
        self.remote_until = 0.0
        self.heartbeat_s = heartbeat_s
        self.max_s = max_s
        self.row_period_s = row_period_s
        self.mute = set()               # request kinds to swallow without a reply
        self.streaming = True
        self.setpoints = {"target_temperature_C": 100, "extrusion_motor_rpm": 0.2,
                          "motor_setpoint_rpm": 30.0, "fan_duty_pct": 65, "target_diameter_mm": 0.4}
        self.flags = {f: 1 for f in FLAGS}
        self.flags.update(heater_open_loop_enabled=0, dc_motor_open_loop_enabled=0,
                          camera_feedback_enabled=0)
        self.values = {"temperature_filtered_C": 25.0, "temperature_raw_C": 25.1,
                       "spooler_rpm": 30.0, "diameter_mm": "", "ig_mm_mean_window": 0.41,
                       "ig_connected": 1, "esp32_connected": 1, "esp32_comm_fault": 0}
        self.fault = ""
        self.fault_until = 0.0
        self.last_ping = 0.0
        self.fault_log = []             # ("on"|"off", kind, reason)
        self.phase = ""
        self.events = []
        self.received = []              # every request dict, in order
        self.lock = threading.Lock()
        self.clients = []
        self.running = False
        self.sock = None
        self.t0 = time.time()

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", self.port))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.running = True
        threading.Thread(target=self._accept, args=(self.sock,), daemon=True).start()
        threading.Thread(target=self._stream, daemon=True).start()
        return self

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass
        self.drop_clients()

    def drop_clients(self):
        with self.lock:
            clients, self.clients = self.clients, []
        for conn in clients:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()

    def count(self, key):
        with self.lock:
            return sum(1 for m in self.received if key in m)

    # ── network ───────────────────────────────────────────────────────────────

    def _accept(self, sock):
        while self.running:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            with self.lock:
                self.clients.append(conn)
            self._send(conn, {"meta": {"machine": "edu_fred_3.0", "twin_machine": "fred3",
                                       "sample_period_s": 0.1, "columns": ["t_s", "fault"],
                                       "gui": "fake twin server (tests)"},
                              "stamp": "20261123_101500"})
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _send(self, conn, msg):
        try:
            conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _broadcast(self, msg):
        with self.lock:
            clients = list(self.clients)
        for conn in clients:
            self._send(conn, msg)

    def _read(self, conn):
        buf = b""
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
                with self.lock:
                    self.received.append(msg)
                self._handle(conn, msg)
        with self.lock:
            if conn in self.clients:
                self.clients.remove(conn)
        self._set_fault("", "twin disconnected")        # twin_link._serve_client: faults.client_gone()

    # ── requests ──────────────────────────────────────────────────────────────

    def _handle(self, conn, msg):
        rid = msg.get("id")

        def reply(body):
            body["id"] = rid
            self._send(conn, body)

        if "ping" in msg:
            self.last_ping = time.time()
            return
        if "fault" in msg:
            if "fault" in self.mute:
                return
            kind = msg["fault"]
            if not self.host_allowed:
                return reply({"refused": "127.0.0.1 is not allowed to inject faults (TWIN_CONTROL_FROM)"})
            if not kind:
                self._set_fault("", "ended by the twin")
                return reply({"fault_ack": ""})
            if not self.faults_enabled:
                return reply({"refused": "fault injection is off: tick 'Allow fault injection' in the FrED window"})
            if kind not in FAULTS:
                return reply({"refused": "%s cannot be injected on the machine (twin only)" % kind})
            self.last_ping = time.time()
            self.fault_until = time.time() + min(float(msg.get("max_s") or self.max_s), self.max_s)
            self._set_fault(kind)
            return reply({"fault_ack": kind})
        if "stop" in msg:
            if self.supports_stop:      # the older GUI drops unknown messages silently
                self._set_fault("", "stop")
                for f in self.flags:
                    self.flags[f] = 0
                reply({"stop_ack": True})
            return
        if "status" in msg:
            if self.supports_status:
                reply({"status_ack": {"control_enabled": self.control_enabled,
                                      "faults_enabled": self.faults_enabled,
                                      "fault": self.fault or None, "phase": self.phase or None,
                                      "esp32_connected": True,
                                      "loops": {"temperature": bool(self.flags["device_started"])},
                                      **({"remote_permit": self.remote_permit,
                                          "operator_locked": sorted(self.operator_locked)}
                                         if self.supports_permit else {}),
                                      **({"remote_loops": self.remote_loops,
                                          "remote_started": sorted(self.remote_started),
                                          "remote_stop_in_s": (max(0, int(round(self.remote_until - time.time())))
                                                               if self.remote_started else None)}
                                         if self.supports_loops else {})}})
            return
        if "loops" in msg:
            # twin/control.py TwinControl.loops + _start_problem + _on_loops, in that order.
            if not self.supports_loops:
                return
            flag = {"temperature": "device_started", "spooler": "dc_motor_close_loop_enabled",
                    "extruder": "extruder_active", "fans": "fans_active"}
            if not self.host_allowed:
                return reply({"refused": "127.0.0.1 is not allowed to start or stop loops on this FrED "
                                         "(TWIN_CONTROL_FROM)"})
            if not self.remote_loops:
                return reply({"refused": "remote play is disabled on this FrED (TWIN_REMOTE_LOOPS=0): "
                                         "press play at the machine"})
            what = msg["loops"]
            if not isinstance(what, dict) or not what:
                return reply({"refused": "nothing to start or stop"})
            for key, value in what.items():
                if key not in flag:
                    return reply({"refused": "%s cannot be started or stopped remotely (only: %s)"
                                             % (key, ", ".join(flag))})
                if not isinstance(value, bool):
                    return reply({"refused": "%s must be true or false" % key})
            try:
                max_s = 1800.0 if msg.get("max_s") is None else float(msg["max_s"])
            except (TypeError, ValueError):
                return reply({"refused": "max_s is not a number"})
            max_s = min(max(max_s, 30.0), 7200.0)
            starts = [k for k in ("fans", "temperature", "spooler", "extruder") if what.get(k) is True]
            stops = [k for k in ("extruder", "spooler", "temperature", "fans") if what.get(k) is False]
            if starts:
                if not self.control_enabled:
                    return reply({"refused": "control is off: press 'Allow teleop / twin control' in the FrED window"})
                if not self.system_ready:
                    return reply({"refused": "the machine is not ready (ESP32 or camera not connected): "
                                             "nothing was started"})
                if "temperature" in starts and self.flags["heater_open_loop_enabled"]:
                    return reply({"refused": "temperature: the heater is running in open loop (PWM) at the "
                                             "machine; stop it there first"})
                if "spooler" in starts and self.flags["dc_motor_open_loop_enabled"]:
                    return reply({"refused": "spooler: the spooler is running in open loop (PWM) at the "
                                             "machine; stop it there first"})
                if "spooler" in starts and self.flags["camera_feedback_enabled"]:
                    return reply({"refused": "spooler: the diameter section is in closed loop at the machine "
                                             "and owns the spooler"})
                if "extruder" in starts and not self.flags["extruder_active"]:
                    if not self.flags["device_started"]:
                        return reply({"refused": "extruder: the closed-loop temperature is not running. Start "
                                                 "temperature first and wait for it to reach the setpoint; "
                                                 "extruding through a cold nozzle jams the machine"})
                    reading = float(self.values["temperature_filtered_C"])
                    setpoint = float(self.setpoints["target_temperature_C"])
                    if reading < setpoint - 10.0:
                        return reply({"refused": "extruder: the nozzle is at %.0f C and the setpoint is %.0f C. "
                                                 "It starts within 10 C of the setpoint; extruding through a "
                                                 "cold nozzle jams the machine" % (reading, setpoint)})
            done = {"started": [], "stopped": [], "already": []}
            for name in stops:
                done["stopped" if self.flags[flag[name]] else "already"].append(name)
                self.flags[flag[name]] = 0
                self.remote_started.discard(name)
            for name in starts:
                done["already" if self.flags[flag[name]] else "started"].append(name)
                self.flags[flag[name]] = 1
                self.remote_started.add(name)
            if starts:
                self.remote_until = time.time() + max_s
            return reply({"loops_ack": dict(
                done, loops={"temperature": bool(self.flags["device_started"])},
                remote_started=sorted(self.remote_started),
                remote_stop_in_s=(max(0, int(round(self.remote_until - time.time())))
                                  if self.remote_started else None))})
        if "permit" in msg:
            # twin/control.py TwinControl.permit + _on_permit, in that order.
            if not self.supports_permit:
                return
            if not self.host_allowed:
                return reply({"refused": "127.0.0.1 is not allowed to change permissions on this FrED "
                                         "(TWIN_CONTROL_FROM)"})
            if not self.remote_permit:
                return reply({"refused": "remote permission changes are disabled on this FrED "
                                         "(TWIN_REMOTE_PERMIT=0): press the button at the machine"})
            what = msg["permit"]
            if not isinstance(what, dict) or not what:
                return reply({"refused": "nothing to permit"})
            for key, value in what.items():
                if key not in ("control", "faults"):
                    return reply({"refused": "unknown permission %s" % key})
                if not isinstance(value, bool):
                    return reply({"refused": "%s must be true or false" % key})
            for key, on in what.items():
                if on and key in self.operator_locked:
                    return reply({"refused": "the operator turned %s off at the machine; it stays off until "
                                             "the operator turns it on there"
                                             % ("teleop" if key == "control" else "fault injection")})
            if "control" in what:
                self.control_enabled = what["control"]
            if "faults" in what:
                self.faults_enabled = what["faults"]
                if not what["faults"]:
                    self._set_fault("", "injection turned off")
            return reply({"permit_ack": {"control_enabled": self.control_enabled,
                                         "faults_enabled": self.faults_enabled}})
        if "phase" in msg:
            if not self.host_allowed:
                return reply({"refused": "127.0.0.1 is not allowed to label this FrED (TWIN_CONTROL_FROM)"})
            if msg["phase"] not in PHASES:
                return reply({"refused": "unknown phase %s" % msg["phase"]})
            note = str(msg.get("note") or "").replace(",", ";").replace("\n", " ")[:120]
            self.phase = msg["phase"]
            return reply({"phase_ack": self.phase, "note": note})
        if "set" in msg:
            if "set" in self.mute:
                return
            if not self.host_allowed:
                return reply({"refused": "127.0.0.1 is not allowed to control this FrED (TWIN_CONTROL_FROM)"})
            if not self.control_enabled:
                return reply({"refused": "control is off: tick 'Allow digital twin control' in the FrED window"})
            values = msg["set"] or {}
            for key in values:
                if key not in SETPOINTS:
                    return reply({"refused": "%s cannot be set remotely" % key})
            if not values:
                return reply({"refused": "nothing to set"})
            if "motor_setpoint_rpm" in values and self.flags["camera_feedback_enabled"]:
                return reply({"refused": "motor_setpoint_rpm: the diameter loop is running "
                                         "(the ESP32 sets the spooler rpm)"})
            applied = {}
            for key, value in values.items():
                applied[key] = int(round(float(value))) if key in INTEGER else round(float(value), 2)
                self.setpoints[key] = applied[key]
            self.events.append("twin_set " + " ".join("%s=%s" % kv for kv in applied.items()))
            return reply({"ack": applied})

    def _set_fault(self, kind, reason=""):
        with self.lock:
            old = self.fault
            if kind == old:
                return
            self.fault = kind
            if old:
                self.fault_log.append(("off", old, reason))
                self.events.append("fault_off %s %s" % (old, reason))
            if kind:
                self.fault_log.append(("on", kind, ""))
                self.events.append("fault_on %s" % kind)

    # ── rows ──────────────────────────────────────────────────────────────────

    def _stream(self):
        while self.running:
            time.sleep(self.row_period_s)
            now = time.time()
            if self.fault:
                if now > self.fault_until:
                    self._set_fault("", "max duration")
                elif now - self.last_ping > self.heartbeat_s:
                    self._set_fault("", "no heartbeat from the twin")
            if not self.streaming:
                continue
            with self.lock:
                events, self.events = self.events, []
            row = {"t_s": round(now - self.t0, 3), "t_epoch": round(now, 3), "event": "",
                   "label": "", "phase": self.phase, "fault": self.fault}
            row.update(self.flags)
            row.update(self.setpoints)
            row["extruder_spin_rpm"] = self.setpoints["extrusion_motor_rpm"]
            row["fans_spin_pct"] = self.setpoints["fan_duty_pct"]
            row.update(self.values)
            for text in events:
                self._broadcast({"row": dict(row, event=text)})
            self._broadcast({"row": row})
