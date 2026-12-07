"""End-to-end test of the twin features built into the FrED 3.0 GUI, on any PC (no hardware, no display).

    python tests/test_twin_gui.py            (from the GUI folder, with the GUI's Python packages installed)

The real GUI (FrEDWindow) runs in this process with the offscreen Qt platform and the fake hardware
(python/twin/fake_hw.py: simulated ESP32 speaking the real serial protocol, camera and IG). A TCP client connects to the
twin link like the digital twin does and the two buttons are pressed through Qt, exactly as an operator would.
Results go to a temporary folder that is deleted at the end; nothing is left running.

Options (environment): TWIN_TEST_PORT (default 5555), TWIN_TEST_KEEP=1 (keep the results folder),
FRED3_MOD_DIR (fred3-device-mod folder, to compare the CSV columns with its data_retrieval.py; skipped if missing).
Exit code 0 only when every check passed.
"""
import ast
import csv
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("TWIN_TEST_PORT", "5555"))
OUT = tempfile.mkdtemp(prefix="fred3_twin_test_")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FRED3_FAKE"] = "1"
os.environ["FRED3_RESULTS"] = OUT
os.environ["FRED3_CALIBRATION"] = os.path.join(OUT, "calibration.yaml")
os.environ["TWIN_LINK_PORT"] = str(PORT)
os.environ["TWIN_CONTROL_FROM"] = "127.0.0.1"
os.environ["FRAMES_PERIOD_S"] = "2.0"
for name in ("FRED3_TWIN", "TWIN_LINK", "CAMERA_TWIN", "CAMERA_METHOD", "IG_DISABLE", "FAKE_IG", "FRAMES_DISABLE"):
    os.environ.pop(name, None)
sys.dont_write_bytecode = True
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

# The column list of fred3-device-mod/data_retrieval.py (2026-11-12), frozen here so the test does not need the mod.
MOD_COLUMNS = [
    "t_s", "t_epoch", "event", "label", "phase", "fault",
    "device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled", "dc_motor_close_loop_enabled",
    "camera_feedback_enabled",
    "target_temperature_C", "temperature_kp", "temperature_ki", "temperature_kd", "heater_open_loop_pwm_pct",
    "extrusion_motor_rpm", "fan_duty_pct", "target_diameter_mm", "motor_setpoint_rpm", "motor_kp", "motor_ki",
    "motor_kd", "dc_motor_open_loop_pwm_pct",
    "cam_erode", "cam_dilate", "cam_gaussian", "cam_binary",
    "cam_canny_lower", "cam_canny_upper", "cam_hough_threshold",
    "diameter_coefficient_mm_per_px", "diameter_px",
    "hw_time_s", "temperature_raw_C", "temperature_filtered_C", "temperature_setpoint_logged_C",
    "heater_duty_pct", "temperature_loop_dt_s", "temperature_loop_time_s", "extruder_rpm_logged",
    "fan_duty_logged_pct", "diameter_mm", "diameter_setpoint_logged_mm", "diameter_time_s", "spooler_rpm",
    "spooler_rpm_open_loop", "spooler_setpoint_rpm", "spooler_duty_pct", "spooler_loop_dt_s",
    "spooler_loop_time_s",
    "n_temperature", "n_diameter", "n_spooler", "n_spooler_open_loop", "n_fan",
    "ig_mm_latest", "ig_mm_mean_window", "ig_n_window", "ig_age_s", "ig_connected",
    "frame_id",
    "cam_method", "diameter_raw_mm", "filter_tau_s", "diameter_legacy_mm", "legacy_px", "width_px",
    "width_valid", "width_reject_reason", "fiber_angle_deg", "fiber_center_x_px", "width_spread",
    "edge_sharpness",
    "esp32_connected", "esp32_status_age_s", "esp32_comm_fault", "esp32_extruder_active",
    "esp32_temperature_control_active", "esp32_motor_control_active", "esp32_diameter_control_active",
    "esp32_diameter_mm", "temperature_true_C", "spooler_rpm_true", "heater_duty_applied_pct",
    "spooler_duty_applied_pct", "fan_duty_applied_pct", "extruder_rpm_applied", "extruder_active",
    "fans_active", "extruder_spin_rpm", "fans_spin_pct", "temperature_mode", "spooler_mode",
    "diameter_mode", "diameter_kp", "diameter_ki", "diameter_kd", "gui_experiment_id",
]

RESULTS = []          # (name, ok, detail)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("   [%s]" % detail) if detail and not ok else ""), flush=True)
    return bool(ok)


def mod_columns_from_source():
    """COLUMNS evaluated from the mod's own source files (no import: the mod patches bytecode at import time)."""
    mod = os.environ.get("FRED3_MOD_DIR") or os.path.join(os.path.dirname(os.path.dirname(ROOT)),
                                                          "Fred_Device_Setup_Oct26", "fred3-device-mod")
    dr, cm = os.path.join(mod, "data_retrieval.py"), os.path.join(mod, "camera_measure.py")
    if not (os.path.exists(dr) and os.path.exists(cm)):
        return None, mod
    names = {}
    for path, wanted in ((cm, {"MEASURE_COLUMNS"}),
                         (dr, {"MODE_FLAGS", "GUI_VALUES", "GUI_CHECKS", "GUI_SLIDERS", "DB_LATEST", "DB_COUNTS",
                               "IG_COLUMNS", "EXTRA_COLUMNS", "COLUMNS"})):
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in wanted:
                names[node.targets[0].id] = eval(compile(ast.Expression(node.value), path, "eval"), {}, names)
    return names.get("COLUMNS"), mod


class GuiCall(QObject):
    """Runs a function in the GUI thread and waits for it (the scenario runs in a worker thread)."""
    _call = Signal(object)

    def __init__(self):
        super().__init__()
        self._call.connect(self._run)

    def _run(self, job):
        fn, box, done = job
        try:
            box["value"] = fn()
        except Exception as exc:      # reported by the caller
            box["error"] = exc
        done.set()

    def __call__(self, fn, timeout=10.0):
        box, done = {}, threading.Event()
        self._call.emit((fn, box, done))
        if not done.wait(timeout):
            raise TimeoutError("GUI thread did not answer")
        if "error" in box:
            raise box["error"]
        return box.get("value")


class Client:
    """A twin: connects to the link, keeps every message, sends requests and waits for the reply with the same id."""

    def __init__(self, host="127.0.0.1", port=PORT):
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.settimeout(0.5)
        self.lock = threading.Lock()
        self.hello = None
        self.rows = []
        self.replies = {}
        self.other = []
        self.running = True
        self.next_id = 100
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        buf = b""
        while self.running:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                with self.lock:
                    if "meta" in msg:
                        self.hello = msg
                    elif "row" in msg:
                        self.rows.append(msg["row"])
                    elif "id" in msg:
                        self.replies[msg["id"]] = msg
                    else:
                        self.other.append(msg)

    def send(self, msg):
        self.sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))

    def request(self, msg, timeout=5.0):
        self.next_id += 1
        req_id = self.next_id
        self.send(dict(msg, id=req_id))
        t_end = time.time() + timeout
        while time.time() < t_end:
            with self.lock:
                if req_id in self.replies:
                    return self.replies[req_id]
            time.sleep(0.02)
        return None

    def mark(self):
        with self.lock:
            return len(self.rows)

    def rows_since(self, mark):
        with self.lock:
            return list(self.rows[mark:])

    def wait_row(self, predicate, since=0, timeout=5.0):
        """First row after index `since` for which predicate(row) is true, or None."""
        t_end = time.time() + timeout
        while time.time() < t_end:
            for row in self.rows_since(since):
                try:
                    if predicate(row):
                        return row
                except (TypeError, ValueError, KeyError):
                    pass
            time.sleep(0.05)
        return None

    def wait_event(self, prefix, since=0, timeout=5.0):
        return self.wait_row(lambda r: str(r.get("event") or "").startswith(prefix), since, timeout)

    def close(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


def scenario(window, twin, gui):
    ui = window.ui
    buttons = window.main_page.twin_buttons
    state = window.main_page.state

    # ---- the two buttons -----------------------------------------------------------------------------------------
    info = gui(lambda: {
        "control": (buttons.control_button.isCheckable(), buttons.control_button.isChecked(),
                    buttons.control_button.isEnabled(), buttons.control_button.parent() is ui.A_MainPage,
                    buttons.control_button.text()),
        "fault": (buttons.fault_button.isCheckable(), buttons.fault_button.isChecked(),
                  buttons.fault_button.isEnabled(), buttons.fault_button.parent() is ui.A_MainPage,
                  buttons.fault_button.text()),
        "n_twin_buttons": len([b for b in ui.A_MainPage.findChildren(type(buttons.control_button))
                               if b.objectName().startswith("Twin")]),
        "overlap": [w.objectName() for w in ui.A_MainPage.children()
                    if hasattr(w, "geometry") and w.objectName() and not w.objectName().startswith("Twin")
                    and w.objectName() != "MainPageBG_Label"
                    and any(w.geometry().intersects(r) for r in (buttons.control_button.geometry(),
                                                                 buttons.fault_button.geometry(),
                                                                 buttons.status_label.geometry()))],
    })
    check("buttons: teleop button on the main page, checkable, OFF, enabled",
          info["control"][:4] == (True, False, True, True) and "teleop" in info["control"][4].lower(), info["control"])
    check("buttons: fault button on the main page, checkable, OFF, enabled",
          info["fault"][:4] == (True, False, True, True) and "fault" in info["fault"][4].lower(), info["fault"])
    check("buttons: exactly two twin buttons", info["n_twin_buttons"] == 2, info["n_twin_buttons"])
    check("buttons: do not overlap any existing widget of the main page", not info["overlap"], info["overlap"])

    # ---- hello / meta / rows -------------------------------------------------------------------------------------
    c = Client()
    t_end = time.time() + 5
    while c.hello is None and time.time() < t_end:
        time.sleep(0.05)
    hello = c.hello or {}
    meta = hello.get("meta") or {}
    check("link: hello with meta and stamp on connect", bool(meta) and hello.get("stamp") == twin.recorder.stamp, hello.keys())
    check("meta: machine edu_fred_3.0 / twin_machine fred3",
          meta.get("machine") == "edu_fred_3.0" and meta.get("twin_machine") == "fred3",
          (meta.get("machine"), meta.get("twin_machine")))
    check("meta: columns equal the mod's column list", meta.get("columns") == MOD_COLUMNS)
    time.sleep(2.5)
    rows = c.rows_since(0)
    plain = [r for r in rows if not r.get("event")]
    check("rows: stream at about 10 Hz", 18 <= len(plain) <= 30, "%d rows in 2.5 s" % len(plain))
    check("rows: same keys and order as the mod's columns", bool(rows) and list(rows[-1].keys()) == MOD_COLUMNS)
    last = rows[-1] if rows else {}
    check("rows: fake ESP32 connected and STATUS decoded",
          last.get("esp32_connected") == 1 and isinstance(last.get("temperature_raw_C"), float)
          and 10 < last["temperature_raw_C"] < 40, (last.get("esp32_connected"), last.get("temperature_raw_C")))
    check("rows: IG columns filled (fake IG)", last.get("ig_connected") == 1 and last.get("ig_n_window", 0) > 0,
          (last.get("ig_connected"), last.get("ig_n_window")))
    check("rows: camera width columns filled (our model)", last.get("cam_method") == "width"
          and last.get("n_diameter", 0) > 0, (last.get("cam_method"), last.get("n_diameter")))

    # ---- status, everything off ----------------------------------------------------------------------------------
    r = c.request({"status": True}) or {}
    st = r.get("status_ack") or {}
    check("status: reply shape", set(st) == {"control_enabled", "faults_enabled", "fault", "phase", "esp32_connected",
                                             "loops", "remote_permit", "operator_locked", "remote_loops",
                                             "remote_started", "remote_stop_in_s"}, r)
    check("status: both buttons off, no fault, no phase, ESP32 connected, no loop playing",
          st.get("control_enabled") is False and st.get("faults_enabled") is False and st.get("fault") is None
          and st.get("phase") is None and st.get("esp32_connected") is True
          and st.get("loops") and not any(st["loops"].values()), st)
    check("status: loops keys", set(st.get("loops") or {}) == {"extruder", "fans", "temperature_closed",
                                                                "temperature_pwm", "spooler_closed", "spooler_pwm",
                                                                "diameter"}, st.get("loops"))

    # ---- teleop: refused while the button is off -----------------------------------------------------------------
    t0 = gui(lambda: ui.Temp_SpinBox.value())
    r = c.request({"set": {"target_temperature_C": t0 + 7}}) or {}
    check("teleop off: setpoint refused", "refused" in r and "ack" not in r, r)
    check("teleop off: spin box unchanged", gui(lambda: ui.Temp_SpinBox.value()) == t0)

    # ---- teleop: applied while the button is on ------------------------------------------------------------------
    m = c.mark()
    gui(lambda: buttons.control_button.click())
    check("teleop on: event twin_control_on", c.wait_event("twin_control_on", m) is not None)
    r = c.request({"status": True}) or {}
    check("teleop on: status control_enabled", (r.get("status_ack") or {}).get("control_enabled") is True, r)
    m = c.mark()
    r = c.request({"set": {"target_temperature_C": t0 + 7, "extrusion_motor_rpm": 0.5, "fan_duty_pct": 40}}) or {}
    ack = r.get("ack") or {}
    check("teleop on: setpoints acknowledged", ack.get("target_temperature_C") == t0 + 7
          and abs(ack.get("extrusion_motor_rpm", 0) - 0.5) < 1e-6 and ack.get("fan_duty_pct") == 40, r)
    vals = gui(lambda: (ui.Temp_SpinBox.value(), ui.Extruder_DoubleSpinBox.value(), ui.Fans_SpinBox.value()))
    check("teleop on: values are in the GUI spin boxes", vals[0] == t0 + 7 and abs(vals[1] - 0.5) < 1e-6 and vals[2] == 40, vals)
    check("teleop on: event twin_set in the rows", c.wait_event("twin_set", m) is not None)
    check("teleop on: rows show the new target", c.wait_row(lambda x: x["target_temperature_C"] == t0 + 7, m) is not None)
    t_max = gui(lambda: ui.Temp_SpinBox.maximum())
    r = c.request({"set": {"target_temperature_C": 99999}}) or {}
    check("teleop on: value clamped to the spin box limit", (r.get("ack") or {}).get("target_temperature_C") == t_max, r)
    c.request({"set": {"target_temperature_C": t0}})
    r = c.request({"set": {"temperature_kp": 3}}) or {}
    check("teleop on: PID gains cannot be set", "refused" in r, r)
    r = c.request({"set": {"target_temperature_C": "hot"}}) or {}
    check("teleop on: not-a-number refused", "refused" in r, r)

    # ---- phase label ---------------------------------------------------------------------------------------------
    m = c.mark()
    r = c.request({"phase": "extrusion_ok", "note": "test, note"}) or {}
    check("phase: acknowledged", r.get("phase_ack") == "extrusion_ok" and r.get("note") == "test; note", r)
    check("phase: event row and phase column", c.wait_event("phase extrusion_ok", m) is not None
          and c.wait_row(lambda x: not x.get("event") and x.get("phase") == "extrusion_ok", m) is not None)
    r = c.request({"phase": "melting"}) or {}
    check("phase: unknown phase refused", "refused" in r, r)
    r = c.request({"status": True}) or {}
    check("phase: status reports it", (r.get("status_ack") or {}).get("phase") == "extrusion_ok", r)

    # ---- faults: refused while the button is off -----------------------------------------------------------------
    gui(lambda: ui.ExtruderPlay_PushButton.click())
    check("gui: extruder playing after its play button", c.wait_row(lambda x: x["extruder_active"] == 1
                                                                    and x["esp32_extruder_active"] == 1, c.mark() - 1, 4) is not None,
          state.extruder_motor_active)
    r = c.request({"fault": "feed_slip", "max_s": 60}) or {}
    check("faults off: fault refused", "refused" in r and "fault_ack" not in r, r)
    time.sleep(0.5)
    check("faults off: no fault in the rows", all(not x.get("fault") for x in c.rows_since(0)))

    # ---- faults: accepted while the button is on, effect at the command layer ------------------------------------
    m = c.mark()
    gui(lambda: buttons.fault_button.click())
    check("faults on: event fault_injection_on", c.wait_event("fault_injection_on", m) is not None)
    r = c.request({"fault": "nozzle_clog", "max_s": 60}) or {}
    check("faults on: twin-only fault refused", "refused" in r, r)
    m = c.mark()
    r = c.request({"fault": "feed_slip", "max_s": 60}) or {}
    check("faults on: feed_slip acknowledged", r.get("fault_ack") == "feed_slip", r)
    check("faults on: event fault_on feed_slip", c.wait_event("fault_on feed_slip", m) is not None)
    row = c.wait_row(lambda x: x.get("fault") == "feed_slip" and not x.get("event")
                     and abs(x["extruder_rpm_applied"] - 0.7 * x["extruder_rpm_logged"]) < 1e-3
                     and x["extruder_rpm_logged"] > 0, m, 4)
    check("faults on: extruder command x0.7 (asked 0.5 rpm, applied 0.35 rpm)", row is not None,
          [(x.get("fault"), x.get("extruder_rpm_logged"), x.get("extruder_rpm_applied")) for x in c.rows_since(m)[-3:]])
    sent = twin.fake_hw.FakeSerial.device.extruder_rpm
    check("faults on: the (fake) ESP32 really received 0.35 rpm", abs(sent - 0.35) < 1e-3, sent)
    r = c.request({"status": True}) or {}
    st = r.get("status_ack") or {}
    check("faults on: status reports fault, faults_enabled and the extruder loop",
          st.get("fault") == "feed_slip" and st.get("faults_enabled") is True and st.get("loops", {}).get("extruder") is True, st)

    # ---- cleared when the button is turned off -------------------------------------------------------------------
    m = c.mark()
    gui(lambda: buttons.fault_button.click())
    ev = c.wait_event("fault_off feed_slip", m)
    check("untick: event fault_off (injection turned off)", ev is not None and "injection turned off" in ev["event"], ev and ev["event"])
    check("untick: event fault_injection_off", c.wait_event("fault_injection_off", m) is not None)
    row = c.wait_row(lambda x: not x.get("fault") and not x.get("event")
                     and abs(x["extruder_rpm_applied"] - x["extruder_rpm_logged"]) < 1e-6
                     and x["extruder_rpm_logged"] > 0, m, 4)
    check("untick: fault column empty and the full command is sent again", row is not None)
    check("untick: the (fake) ESP32 is back at 0.5 rpm", abs(twin.fake_hw.FakeSerial.device.extruder_rpm - 0.5) < 1e-3,
          twin.fake_hw.FakeSerial.device.extruder_rpm)
    r = c.request({"fault": "feed_slip", "max_s": 60}) or {}
    check("untick: a new fault is refused again", "refused" in r, r)

    # ---- effect at the STATUS layer + cleared after max_s --------------------------------------------------------
    gui(lambda: buttons.fault_button.click())
    m = c.mark()
    t_fault = time.time()
    r = c.request({"fault": "thermistor_drift", "max_s": 2}) or {}
    check("status layer: thermistor_drift acknowledged", r.get("fault_ack") == "thermistor_drift", r)
    row = c.wait_row(lambda x: x.get("fault") == "thermistor_drift" and not x.get("event")
                     and abs(x["temperature_raw_C"] - x["temperature_true_C"] - 8.0) < 0.02, m, 3)
    check("status layer: reading +8 C over the true temperature", row is not None,
          [(x.get("fault"), x.get("temperature_raw_C"), x.get("temperature_true_C")) for x in c.rows_since(m)[-2:]])
    shown = gui(lambda: window.main_page.actual_temperature)
    check("status layer: the GUI sees the shifted temperature", row is not None and abs(shown - row["temperature_raw_C"]) < 3.0, shown)
    ev = c.wait_event("fault_off thermistor_drift", m, 6)
    dt = time.time() - t_fault
    check("timeout: cleared after max_s (2 s)", ev is not None and "max duration" in ev["event"] and 1.5 < dt < 4.0,
          (ev and ev["event"], round(dt, 2)))
    row = c.wait_row(lambda x: not x.get("fault") and not x.get("event")
                     and abs(x["temperature_raw_C"] - x["temperature_true_C"]) < 0.02, c.mark() - 1, 3)
    check("timeout: reading back to the true temperature", row is not None)

    # ---- heartbeat ----------------------------------------------------------------------------------------------
    m = c.mark()
    r = c.request({"fault": "fan_degraded", "max_s": 120}) or {}
    t_fault = time.time()
    while time.time() - t_fault < 8.0:
        c.send({"ping": True})
        time.sleep(1.0)
    r2 = c.request({"status": True}) or {}
    check("heartbeat: fault stays 8 s while pings arrive", r.get("fault_ack") == "fan_degraded"
          and (r2.get("status_ack") or {}).get("fault") == "fan_degraded", (r, r2))
    t_last = time.time()
    ev = c.wait_event("fault_off fan_degraded", m, 9)
    dt = time.time() - t_last
    check("heartbeat: cleared about 6 s after the last ping", ev is not None and "no heartbeat" in ev["event"] and 4.5 < dt < 8.0,
          (ev and ev["event"], round(dt, 2)))

    # ---- cleared when the twin that is connected goes away -------------------------------------------------------
    c2 = Client()
    m = c.mark()
    r = c2.request({"fault": "bearing_wear", "max_s": 120}) or {}
    check("disconnect: fault from a second client acknowledged", r.get("fault_ack") == "bearing_wear", r)
    check("disconnect: fault active", c.wait_row(lambda x: x.get("fault") == "bearing_wear", m, 3) is not None)
    c2.close()
    ev = c.wait_event("fault_off bearing_wear", m, 5)
    check("disconnect: cleared when that client disconnects", ev is not None and "twin disconnected" in ev["event"], ev and ev["event"])

    # ---- explicit clear by the twin ------------------------------------------------------------------------------
    m = c.mark()
    c.request({"fault": "feed_slip", "max_s": 60})
    r = c.request({"fault": ""}) or {}
    ev = c.wait_event("fault_off feed_slip", m, 3)
    check("clear: {\"fault\": \"\"} acknowledged and logged", r.get("fault_ack") == "" and ev is not None and "ended by the twin" in ev["event"], r)

    # ---- remote stop: works with the teleop button OFF, clears the fault -----------------------------------------
    m = c.mark()
    gui(lambda: buttons.control_button.click())
    check("stop: teleop button off again (event twin_control_off)", c.wait_event("twin_control_off", m) is not None)
    gui(lambda: ui.FansPlay_PushButton.click())
    gui(lambda: ui.TempPWMPlay_PushButton.click())
    c.request({"fault": "feed_slip", "max_s": 60})
    time.sleep(0.6)
    r = c.request({"status": True}) or {}
    st = r.get("status_ack") or {}
    loops = st.get("loops") or {}
    check("stop: before - teleop off, fault active, extruder + fans + heater PWM playing",
          st.get("control_enabled") is False and st.get("fault") == "feed_slip" and loops.get("extruder")
          and loops.get("fans") and loops.get("temperature_pwm"), st)
    dev = twin.fake_hw.FakeSerial.device
    check("stop: before - the (fake) ESP32 has actuators on", dev.extruder_active and dev.fan_active, (dev.extruder_active, dev.fan_active))
    r = c.request({"set": {"fan_duty_pct": 10}}) or {}
    check("stop: before - setpoints are refused (teleop off)", "refused" in r, r)
    m = c.mark()
    r = c.request({"stop": True}) or {}
    check("stop: stop_ack true with the teleop button off", r.get("stop_ack") is True and set(r) == {"stop_ack", "id"}, r)
    check("stop: event remote_stop", c.wait_event("remote_stop", m) is not None)
    ev = c.wait_event("fault_off feed_slip", m, 3)
    check("stop: fault cleared (remote stop)", ev is not None and "remote stop" in ev["event"], ev and ev["event"])
    r = c.request({"status": True}) or {}
    st = r.get("status_ack") or {}
    check("stop: status - no loop playing, no fault", st.get("fault") is None and st.get("loops") is not None
          and not any(st["loops"].values()), st)
    time.sleep(0.4)
    check("stop: the (fake) ESP32 is in its safe state (STOP_ALL received)",
          not dev.extruder_active and dev.heat_duty == 0 and dev.fan_duty == 0 and not dev.temp_on and not dev.motor_on,
          (dev.extruder_active, dev.heat_duty, dev.fan_duty))
    row = c.wait_row(lambda x: not x.get("event") and x["extruder_active"] == 0 and x["fans_active"] == 0
                     and x["heater_open_loop_enabled"] == 0 and x["esp32_extruder_active"] == 0 and not x.get("fault"), m, 3)
    check("stop: rows show everything stopped", row is not None)
    visual = gui(lambda: (state.extruder_motor_active, state.fans_active, state.temperature_pwm_active,
                          window.data_manager.is_experiment_active()))
    check("stop: GUI state reset like its own stop (play buttons, experiment closed)", visual == (False, False, False, False), visual)

    # ---- hosts that are not allowed ------------------------------------------------------------------------------
    got = {}
    twin.control.stop(1, "10.9.9.9", lambda msg: got.setdefault("stop", msg))
    twin.control.status(2, "10.9.9.9", lambda msg: got.setdefault("status", msg))
    twin.control.submit({"fan_duty_pct": 5}, 3, "10.9.9.9", lambda msg: got.setdefault("set", msg))
    twin.faults.request("feed_slip", 10, 4, "10.9.9.9", lambda msg: got.setdefault("fault", msg))
    time.sleep(0.3)
    check("hosts: stop / status / set / fault refused for a host outside TWIN_CONTROL_FROM (direct call)",
          all("refused" in got.get(k, {}) and got[k].get("id") == i for k, i in (("stop", 1), ("status", 2), ("set", 3), ("fault", 4))), got)
    lan = _lan_ip()
    if lan and lan != "127.0.0.1":
        try:
            c3 = Client(host=lan)
            time.sleep(0.5)
            r1, r2 = c3.request({"stop": True}) or {}, c3.request({"status": True}) or {}
            check("hosts: over TCP from %s (not allowed) - rows streamed, stop and status refused" % lan,
                  c3.hello is not None and len(c3.rows) > 0 and "refused" in r1 and "refused" in r2, (r1, r2))
            c3.close()
            time.sleep(0.3)
        except OSError as exc:
            print("SKIP  hosts over TCP from %s: %s" % (lan, exc))
    else:
        print("SKIP  hosts over TCP: no LAN address on this PC")

    # ---- junk on the wire does not break the link ----------------------------------------------------------------
    c.sock.sendall(b"this is not json\n[1, 2]\n{\"unknown\": 1}\n")
    r = c.request({"status": True}) or {}
    check("link: junk lines are ignored, the link keeps answering", "status_ack" in r, r)
    c.close()
    time.sleep(0.5)


def _lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def check_files(twin):
    rec = twin.recorder
    with open(rec.path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = list(reader)
    check("csv: header equals the mod's column list (frozen copy)", header == MOD_COLUMNS,
          [x for x in header if x not in MOD_COLUMNS] + [x for x in MOD_COLUMNS if x not in header])
    from_source, mod = mod_columns_from_source()
    if from_source is None:
        print("SKIP  csv: header against %s (folder not found)" % mod)
    else:
        check("csv: header equals COLUMNS of %s" % os.path.join(mod, "data_retrieval.py"), header == from_source)
    events = [r[header.index("event")] for r in rows if r[header.index("event")]]
    check("csv: rows written and every row has %d fields" % len(header), len(rows) > 100 and all(len(r) == len(header) for r in rows), len(rows))
    wanted = ["twin_control_on", "twin_set", "phase extrusion_ok", "gui_experiment_start", "fault_injection_on",
              "fault_on feed_slip", "fault_off feed_slip", "fault_injection_off", "fault_on thermistor_drift",
              "twin_control_off", "remote_stop", "gui_experiment_stop", "gui_closed"]
    missing = [w for w in wanted if not any(e.startswith(w) for e in events)]
    check("csv: event rows (buttons, set, phase, faults, remote_stop, gui_closed)", not missing, missing)
    with open(rec.meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    check("meta.json: machine, twin_machine, columns", meta.get("machine") == "edu_fred_3.0"
          and meta.get("twin_machine") == "fred3" and meta.get("columns") == MOD_COLUMNS)
    check("files: IG stream written (fake IG)", os.path.exists(os.path.join(OUT, "ig_stream_%s.csv" % rec.stamp)))
    frames = os.path.join(OUT, "frames_%s" % rec.stamp)
    check("files: camera frames saved by the frame logger", os.path.isdir(frames) and len(os.listdir(frames)) > 0)


def main():
    app = QApplication([])
    import main as gui_main
    from python.twin.runtime import TwinRuntime

    twin = TwinRuntime(fake=True)
    window = gui_main.FrEDWindow()
    twin.attach(window)
    window.show()
    check("start: twin link listening on port %d" % PORT, twin.link is not None)
    gui = GuiCall()
    failure = {}

    def run():
        try:
            time.sleep(3.0)     # camera and ESP32 threads up
            if twin.link is not None:
                scenario(window, twin, gui)
        except Exception as exc:
            import traceback
            failure["exc"] = traceback.format_exc()
            check("scenario finished without an exception", False, exc)
        finally:
            def finish():
                window.main_page.stop_all_controls()
                window.camera_controller.stop()
                window.serial_manager.stop()
                app.exit(0)
            try:
                gui(finish, timeout=20)
            except Exception:
                app.exit(1)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    app.exec()
    worker.join(timeout=10)
    twin.shutdown()
    if "exc" in failure:
        print(failure["exc"])
    try:
        check_files(twin)
    except Exception as exc:
        check("result files readable", False, exc)

    n_pass = sum(1 for _, ok, _ in RESULTS if ok)
    n_fail = len(RESULTS) - n_pass
    print("\n%d passed, %d failed" % (n_pass, n_fail))
    for name, ok, detail in RESULTS:
        if not ok:
            print("  FAILED: %s   [%s]" % (name, detail))
    if os.environ.get("TWIN_TEST_KEEP") == "1":
        print("results kept in %s" % OUT)
    else:
        shutil.rmtree(OUT, ignore_errors=True)
    sys.stdout.flush()
    os._exit(0 if n_fail == 0 else 1)      # daemon threads of the fake hardware do not hold the exit


if __name__ == "__main__":
    main()
