"""Session recorder of the FrED 3.0 GUI: one wide CSV row every SAMPLE_PERIOD seconds, in the SAME FORMAT as
fred3-device-mod's data_retrieval.py (and, for the first columns, fred-device-mod's), so the Digital Twin Modeler
(Replay, shadow twin, compare_json, make_ig_dataset) reads every machine the same way:

    <results>/session_<stamp>.csv (+ .meta.json)   every column of the old format, then the FrED 3.0 extras
    <results>/ig_stream_<stamp>.csv                Keyence IG-028 through the Teensy at 100 Hz (when connected)
    <results>/frames_<stamp>/ + frames_<stamp>.csv camera frames that were measured (FRAMES_PERIOD_S)
<results> is ~/fred3_results (FRED3_RESULTS overrides).

How the old columns are filled on this machine (the loops run on the ESP32; the GUI sends commands, the ESP32 answers
a STATUS packet every 100 ms):
    device_started               temperature closed loop playing      heater_open_loop_enabled  temperature PWM playing
    dc_motor_close_loop_enabled  spooler closed loop or diameter loop dc_motor_open_loop_enabled spooler PWM playing
    camera_feedback_enabled      diameter loop playing
    extrusion_motor_rpm, fan_duty_pct    the value in effect (0 while that actuator is stopped)
    motor_setpoint_rpm           spooler setpoint (with the diameter loop, the one the ESP32 computes)
    temperature_raw_C            STATUS temperature (one ADC read; what the PID sees, fault offset included)
    temperature_filtered_C       the same through the firmware's low-pass (alpha 0.3 per 0.2 s, tau 0.56 s)
    heater/spooler/fan duty %    STATUS duty 0-255 as %. In closed loop: the PID outputs reported by the twin firmware.
                                 With the stock firmware the heater duty is the Pi replay of the firmware PID (duty.py;
                                 event row "duty_source heater <estimate|status>") and the spooler duty is not valid
    diameter_mm                  OUR camera measurement (camera_measure.py), the value the GUI shows and sends
The GUI state comes from DataManager.gui_snapshot (written by the GUI thread), the ESP32 side from hooks.STATE.
"""
import csv
import json
import math
import os
import threading
import time
from datetime import datetime

from . import camera_measure, duty, hooks, paths
from .camera_measure import MEASURE_COLUMNS

SAMPLE_PERIOD = 0.1
IG_WINDOW_S = 0.6
HEARTBEAT_ROWS = 20
TEMP_FILTER_TAU_S = -0.2 / math.log(1.0 - 0.3)

MODE_FLAGS = ["device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled",
              "dc_motor_close_loop_enabled", "camera_feedback_enabled"]
GUI_VALUES = ["target_temperature_C", "temperature_kp", "temperature_ki", "temperature_kd", "heater_open_loop_pwm_pct",
              "extrusion_motor_rpm", "fan_duty_pct", "target_diameter_mm", "motor_setpoint_rpm", "motor_kp", "motor_ki",
              "motor_kd", "dc_motor_open_loop_pwm_pct"]
GUI_CHECKS = ["cam_erode", "cam_dilate", "cam_gaussian", "cam_binary"]
GUI_SLIDERS = ["cam_canny_lower", "cam_canny_upper", "cam_hough_threshold"]
DB_LATEST = ["hw_time_s", "temperature_raw_C", "temperature_filtered_C", "temperature_setpoint_logged_C",
             "heater_duty_pct", "temperature_loop_dt_s", "temperature_loop_time_s", "extruder_rpm_logged",
             "fan_duty_logged_pct", "diameter_mm", "diameter_setpoint_logged_mm", "diameter_time_s", "spooler_rpm",
             "spooler_rpm_open_loop", "spooler_setpoint_rpm", "spooler_duty_pct", "spooler_loop_dt_s",
             "spooler_loop_time_s"]
DB_COUNTS = ["n_temperature", "n_diameter", "n_spooler", "n_spooler_open_loop", "n_fan"]
IG_COLUMNS = ["ig_mm_latest", "ig_mm_mean_window", "ig_n_window", "ig_age_s", "ig_connected"]
EXTRA_COLUMNS = ["esp32_connected", "esp32_status_age_s", "esp32_comm_fault", "esp32_extruder_active",
                 "esp32_temperature_control_active", "esp32_motor_control_active", "esp32_diameter_control_active",
                 "esp32_diameter_mm", "temperature_true_C", "spooler_rpm_true", "heater_duty_applied_pct",
                 "spooler_duty_applied_pct", "fan_duty_applied_pct", "extruder_rpm_applied", "extruder_active",
                 "fans_active", "extruder_spin_rpm", "fans_spin_pct", "temperature_mode", "spooler_mode",
                 "diameter_mode", "diameter_kp", "diameter_ki", "diameter_kd", "gui_experiment_id"]

COLUMNS = (["t_s", "t_epoch", "event", "label", "phase", "fault"] + MODE_FLAGS + GUI_VALUES + GUI_CHECKS + GUI_SLIDERS
           + ["diameter_coefficient_mm_per_px", "diameter_px"] + DB_LATEST + DB_COUNTS + IG_COLUMNS + ["frame_id"]
           + MEASURE_COLUMNS + EXTRA_COLUMNS)


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _pct(duty):
    return "" if duty is None or duty == "" else round(_num(duty) * 100.0 / 255.0, 2)


def _r(v, n=4):
    try:
        f = float(v)
        return round(f, n) if math.isfinite(f) else ""
    except (TypeError, ValueError):
        return ""


class Recorder:
    """Samples the GUI snapshot, the ESP32 STATUS, the camera and the IG at a fixed period. Never raises into the GUI."""

    def __init__(self, out_dir=None, period=SAMPLE_PERIOD):
        self.period = period
        out_dir = out_dir or paths.results_dir()
        os.makedirs(out_dir, exist_ok=True)
        self.stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.out_dir = out_dir
        self.window = None
        self.ig = None
        self.frames = None
        self.link = None
        self.path = os.path.join(out_dir, "session_%s.csv" % self.stamp)
        self.meta_path = os.path.join(out_dir, "session_%s.meta.json" % self.stamp)
        self.t0 = time.time()
        self.events = []
        self.label = ""
        self.fault = ""
        self.phase = ""
        self.lock = threading.Lock()
        self.running = False
        self.rows = 0
        self.camera_method = "width"
        self._temp_f = None
        self._temp_n = -1
        self._temp_t = None
        self.last_row = {}
        self.thread = None

    def event(self, text):
        with self.lock:
            self.events.append(text)

    def _gui_snapshot(self):
        dm = getattr(self.window, "data_manager", None)
        if dm is None:
            return {}, ""
        with dm.lock:
            snap = dict(dm.gui_snapshot or {})
            exp = dm.active_session.experiment_id if dm.active_session is not None else ""
        return snap, exp

    def _filtered_temperature(self, st, n, t):
        if "temperature" not in st:
            return ""
        if n != self._temp_n:
            if self._temp_f is None or self._temp_t is None:
                self._temp_f = st["temperature"]
            else:
                a = 1.0 - math.exp(-max(t - self._temp_t, 0.0) / TEMP_FILTER_TAU_S)
                self._temp_f += a * (st["temperature"] - self._temp_f)
            self._temp_n, self._temp_t = n, t
        return round(self._temp_f, 3)

    def row(self, event=""):
        now = time.time()
        snap, exp_id = self._gui_snapshot()
        es = hooks.STATE.snapshot()
        st, raw, sent = es["status"], es["raw"], es["sent"]
        cam = camera_measure.last()
        r = {c: "" for c in COLUMNS}
        r.update({"t_s": round(now - self.t0, 3), "t_epoch": round(now, 3), "event": event, "label": self.label,
                  "phase": self.phase, "fault": self.fault})

        temp_closed = bool(snap.get("temperature_play_active"))
        diam_loop = bool(snap.get("diameter_control_active"))
        spool_pwm = bool(snap.get("spooler_pwm_active"))
        extruder_on, fans_on = bool(snap.get("extruder_active")), bool(snap.get("fans_active"))
        r["device_started"] = int(temp_closed)
        r["heater_open_loop_enabled"] = int(bool(snap.get("temperature_pwm_active")))
        r["dc_motor_open_loop_enabled"] = int(spool_pwm)
        r["dc_motor_close_loop_enabled"] = int(bool(snap.get("spooler_play_active")) or diam_loop)
        r["camera_feedback_enabled"] = int(diam_loop)

        r["target_temperature_C"] = snap.get("temperature_target", "")
        r["temperature_kp"], r["temperature_ki"], r["temperature_kd"] = (
            snap.get("temperature_kp", ""), snap.get("temperature_ki", ""), snap.get("temperature_kd", ""))
        r["heater_open_loop_pwm_pct"] = snap.get("temperature_pwm_percent", "")
        r["extrusion_motor_rpm"] = _num(snap.get("extruder_target_rpm")) if extruder_on else 0.0
        r["fan_duty_pct"] = _num(snap.get("fan_duty_percent")) if fans_on else 0.0
        r["target_diameter_mm"] = snap.get("diameter_target", "")
        r["motor_setpoint_rpm"] = (_r(st.get("target_rpm"), 3) if diam_loop and st
                                   else snap.get("spooler_target_rpm", ""))
        r["motor_kp"], r["motor_ki"], r["motor_kd"] = (snap.get("spooler_kp", ""), snap.get("spooler_ki", ""),
                                                       snap.get("spooler_kd", ""))
        r["dc_motor_open_loop_pwm_pct"] = snap.get("spooler_pwm_percent", "")
        for c in GUI_CHECKS:
            r[c] = 1

        r["diameter_coefficient_mm_per_px"] = cam.get("mm_per_px", "")
        r["diameter_px"] = cam.get("diameter_px", "")
        r["diameter_mm"] = cam.get("diameter_mm", "")
        if not camera_measure.ACTIVE:      # CAMERA_TWIN=0: the GUI's own measurement, width columns empty
            r["diameter_mm"] = _r(snap.get("camera_diameter_mm"), 4)
        r["diameter_time_s"] = _r(cam["t_epoch"] - self.t0, 3) if cam.get("t_epoch") else ""
        r["n_diameter"] = cam.get("n", 0)
        for col in MEASURE_COLUMNS:
            r[col] = cam["measure"].get(col, "")

        if st:
            hw = es["t_epoch"] - self.t0
            r["hw_time_s"] = r["temperature_loop_time_s"] = r["spooler_loop_time_s"] = round(hw, 3)
            r["temperature_loop_dt_s"] = r["spooler_loop_dt_s"] = _r(es["dt"], 3)
            r["temperature_raw_C"] = _r(st["temperature"], 2)
            r["temperature_filtered_C"] = self._filtered_temperature(st, es["n"], es["t_epoch"])
            r["temperature_setpoint_logged_C"] = _r(st["target_temperature"], 2)
            r["heater_duty_pct"] = _pct(st["heat_duty"])
            r["fan_duty_logged_pct"] = _pct(st["fan_duty"]) if fans_on else 0.0
            r["diameter_setpoint_logged_mm"] = _r(st["target_diameter"], 4)
            r["spooler_rpm"] = _r(st["rpm"], 3)
            r["spooler_rpm_open_loop"] = _r(st["rpm"], 3) if spool_pwm else ""
            r["spooler_setpoint_rpm"] = _r(st["target_rpm"], 3)
            r["spooler_duty_pct"] = _pct(st["motor_duty"])
            for c in ("n_temperature", "n_spooler", "n_spooler_open_loop", "n_fan"):
                r[c] = es["n"]
            r["esp32_status_age_s"] = round(now - es["t_epoch"], 3)
            r["esp32_comm_fault"] = int(raw.get("communication_fault", False))
            for k in ("extruder_active", "temperature_control_active", "motor_control_active", "diameter_control_active"):
                r["esp32_" + k] = int(raw.get(k, False))
            r["esp32_diameter_mm"] = _r(raw.get("diameter"), 4)
            r["temperature_true_C"] = _r(raw.get("temperature"), 2)
            r["spooler_rpm_true"] = _r(raw.get("rpm"), 3)
            r["heater_duty_applied_pct"] = _pct(raw.get("heat_duty"))
            r["spooler_duty_applied_pct"] = _pct(raw.get("motor_duty"))
            r["fan_duty_applied_pct"] = _pct(raw.get("fan_duty")) if fans_on else 0.0
        ext = sent.get("set_extruder", {})
        r["extruder_rpm_logged"] = _r(ext.get("rpm"), 4) if extruder_on and ext else 0.0
        ext_applied = es["applied"].get("set_extruder", {})
        r["extruder_rpm_applied"] = _r(ext_applied.get("rpm"), 4) if extruder_on and ext_applied else 0.0
        r["esp32_connected"] = int(es["connected"])
        r["extruder_active"], r["fans_active"] = int(extruder_on), int(fans_on)
        r["extruder_spin_rpm"], r["fans_spin_pct"] = snap.get("extruder_target_rpm", ""), snap.get("fan_duty_percent", "")
        for k in ("temperature_mode", "spooler_mode", "diameter_mode", "diameter_kp", "diameter_ki", "diameter_kd"):
            r[k] = snap.get(k, "")
        r["gui_experiment_id"] = exp_id

        if self.ig is not None:
            try:
                r["ig_connected"] = int(self.ig.connected)
                last = self.ig.latest()
                if last is not None:
                    r["ig_mm_latest"] = round(last[1], 4)
                    r["ig_age_s"] = round(now - last[0], 3)
                mean, n = self.ig.mean_between(now - IG_WINDOW_S, now)
                if n:
                    r["ig_mm_mean_window"] = round(mean, 4)
                r["ig_n_window"] = n
            except Exception:
                pass
        r["frame_id"] = self.frames.last_id if self.frames is not None else ""
        return r

    def status_line(self):
        r = self.last_row or {}

        def f(key, fmt):
            try:
                return fmt % float(r.get(key, ""))
            except (TypeError, ValueError):
                return "--"
        ig = "IG %s mm (n=%s, age %s s)" % (f("ig_mm_mean_window", "%.3f"), r.get("ig_n_window", "--") or "--",
                                            f("ig_age_s", "%.2f")) if self.ig is not None else "IG off"
        esp = "ESP32 ok" if r.get("esp32_connected") == 1 else "ESP32 NOT connected"
        return "[run %6.0fs] %s | %s | camera %s mm | T %s C | spool %s rpm" % (
            r.get("t_s", 0) or 0, esp, ig, f("diameter_mm", "%.3f"), f("temperature_filtered_C", "%.1f"),
            f("spooler_rpm", "%.1f"))

    def write_meta(self):
        meta = {"started": datetime.fromtimestamp(self.t0).isoformat(timespec="seconds"), "sample_period_s": self.period,
                "csv": os.path.basename(self.path), "columns": COLUMNS,
                "machine": "edu_fred_3.0", "twin_machine": "fred3",
                "gui": "FrED 3.0 GUI source with the digital twin built in (python/twin)",
                "controller": "ESP32 firmware EduFrED_V3.0_ESP32 (loops on the ESP32, STATUS every 100 ms)",
                "duty_scale": "heater/spooler/fan duty columns are % of the 0-255 PWM (heater PID max 15/255 = 5.9 %)",
                "duty_note": "closed loop: PID outputs reported by the twin firmware (apps/fred3/firmware). With the "
                             "stock firmware heater_duty_pct is the Pi replay of the firmware PID (python/twin/duty.py, "
                             "within about one PWM count; event rows 'duty_source heater <estimate|status>') and "
                             "spooler_duty_pct is only valid in open loop",
                "duty_mode": duty.MODE,
                "temperature_filter_tau_s": round(TEMP_FILTER_TAU_S, 3), "camera_method": self.camera_method}
        cal = camera_measure.calibration()
        meta["camera_width_calibration"] = None if cal is None else {
            "mm_per_px": cal.mm_per_px, "offset_mm": cal.offset_mm, "min_sharpness": cal.min_sharpness, "source": cal.source}
        if self.ig is not None:
            meta["ig_sensor"] = {"port": self.ig.port, "stream_csv": os.path.basename(self.ig.stream_path),
                                 "calibration_file": self.ig.calib_path, "calibration_mm_per_mv_offset_mm": self.ig.calib,
                                 "mean_window_s": IG_WINDOW_S}
        if self.frames is not None:
            meta["frames"] = self.frames.meta()
        with open(self.meta_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)

    def loop(self):
        with open(self.path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS)
            writer.writeheader()
            fh.flush()
            next_tick = time.time()
            while self.running:
                with self.lock:
                    pending, self.events = self.events, []
                try:
                    for text in pending:
                        er = self.row(event=text)
                        writer.writerow(er)
                        if self.link is not None:
                            self.link.publish(er)
                    r = self.row()
                    writer.writerow(r)
                    if self.link is not None:
                        self.link.publish(r)
                    self.last_row = r
                    fh.flush()
                    self.rows += 1
                    if self.rows % HEARTBEAT_ROWS == 0:
                        print(self.status_line())
                except Exception as exc:
                    print("[recorder] row skipped: %s" % exc)
                next_tick += self.period
                delay = next_tick - time.time()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_tick = time.time()

    def start(self):
        self.running = True
        self.write_meta()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        print("[recorder] recording to %s every %.2f s" % (self.path, self.period))
        return self.thread

    def stop(self):
        self.running = False
