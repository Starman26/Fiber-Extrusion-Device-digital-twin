"""Data logger for the MIT FrED. Place next to main.py and run instead of it:

    python3 data_retrieval.py

Runs the original GUI and logs one row every SAMPLE_PERIOD s (modes, label, setpoints, gains, camera settings,
latest measurements) to retrieval/session_<stamp>.csv + .meta.json.

In-memory patches:
  - Database.spooler_rpm (missing in database.py, open loop crashes without it)
  - Database.generate_csv logs a download_csv event
  - Spooler.dc_motor_open_loop_control logs |rpm| (original clamps to 0)
"""
import csv
import json
import os
import sys
import threading
import time
from datetime import datetime

try:
    import ig_sensor  # optional
except Exception as exc:
    ig_sensor = None
    print("[data_retrieval] IG sensor module unavailable: %s" % exc)

try:
    import frame_logger  # optional
except Exception as exc:
    frame_logger = None
    print("[data_retrieval] frame logger unavailable: %s" % exc)

SAMPLE_PERIOD = 0.1
IG_WINDOW_S = 0.6  # s, about one camera sample period
HEARTBEAT_ROWS = 20  # status line every 2 s
_HERE = os.path.dirname(os.path.abspath(__file__))
# next to main.py on the Pi, apps/scripts in the repo
COMPARE_SCRIPT = next((p for p in (os.path.join(_HERE, "compare_camera_ig.py"),
                                   os.path.join(os.path.dirname(_HERE), "scripts", "compare_camera_ig.py"))
                       if os.path.exists(p)), os.path.join(_HERE, "compare_camera_ig.py"))
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "retrieval")

MODE_FLAGS = ["device_started", "heater_open_loop_enabled", "dc_motor_open_loop_enabled",
              "dc_motor_close_loop_enabled", "camera_feedback_enabled"]

# (column, gui attribute holding a Qt widget with .value())
GUI_VALUES = [
    ("target_temperature_C", "target_temperature"), ("temperature_kp", "temperature_kp"),
    ("temperature_ki", "temperature_ki"), ("temperature_kd", "temperature_kd"),
    ("heater_open_loop_pwm_pct", "heater_open_loop_pwm"), ("extrusion_motor_rpm", "extrusion_motor_speed"),
    ("fan_duty_pct", "fan_duty_cycle"), ("target_diameter_mm", "target_diameter"),
    ("motor_setpoint_rpm", "motor_setpoint"), ("motor_kp", "motor_kp"), ("motor_ki", "motor_ki"), ("motor_kd", "motor_kd"),
    ("dc_motor_open_loop_pwm_pct", "dc_motor_pwm"),
]

# (column, gui attribute holding a Qt widget with .isChecked())
GUI_CHECKS = [("cam_erode", "erode_checkbox"), ("cam_dilate", "dilate_checkbox"),
              ("cam_gaussian", "gaussian_checkbox"), ("cam_binary", "binary_checkbox")]

GUI_SLIDERS = [("cam_canny_lower", "canny_lower_slider"), ("cam_canny_upper", "canny_upper_slider"),
               ("cam_hough_threshold", "hough_threshold_slider")]

# (column, Database list) -> last element
DB_LATEST = [
    ("hw_time_s", "time_readings"),
    ("temperature_raw_C", "temperature_readings"), ("temperature_filtered_C", "temperature_filtered"),
    ("temperature_setpoint_logged_C", "temperature_setpoint"), ("heater_duty_pct", "temperature_dutycycle"),
    ("temperature_loop_dt_s", "temperature_delta_time"), ("temperature_loop_time_s", "temperature_timestamps"),
    ("extruder_rpm_logged", "extruder_motor_rpm"),
    ("fan_duty_logged_pct", "fan_duty_cycle"),
    ("diameter_mm", "diameter_readings"), ("diameter_setpoint_logged_mm", "diameter_setpoint"),
    ("diameter_time_s", "camera_timestamps"),
    ("spooler_rpm", "spooler_readings"), ("spooler_rpm_open_loop", "spooler_rpm"),
    ("spooler_setpoint_rpm", "spooler_setpoint"), ("spooler_duty_pct", "spooler_dutycycle"),
    ("spooler_loop_dt_s", "spooler_delta_time"), ("spooler_loop_time_s", "spooler_timestamps"),
]

# (column, Database list) -> length
DB_COUNTS = [("n_temperature", "temperature_readings"), ("n_diameter", "diameter_readings"),
             ("n_spooler", "spooler_readings"), ("n_spooler_open_loop", "spooler_rpm"), ("n_fan", "fan_duty_cycle")]

IG_COLUMNS = ["ig_mm_latest", "ig_mm_mean_window", "ig_n_window", "ig_age_s", "ig_connected"]

COLUMNS = (["t_s", "t_epoch", "event", "label"] + MODE_FLAGS + [c for c, _ in GUI_VALUES] + [c for c, _ in GUI_CHECKS]
           + [c for c, _ in GUI_SLIDERS] + ["diameter_coefficient_mm_per_px", "diameter_px"]
           + [c for c, _ in DB_LATEST] + [c for c, _ in DB_COUNTS] + IG_COLUMNS + ["frame_id"])


def _last(seq):
    try:
        return seq[-1] if len(seq) else ""
    except Exception:
        return ""


def _call(obj, attr, method):
    try:
        widget = getattr(obj, attr)
        value = getattr(widget, method)()
        return int(value) if isinstance(value, bool) else value
    except Exception:
        return ""


class Recorder:
    """Samples gui + Database every period and appends rows to the session CSV."""

    def __init__(self, gui, database, out_dir=OUT_DIR, period=SAMPLE_PERIOD):
        self.gui, self.database, self.period = gui, database, period
        os.makedirs(out_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.stamp = stamp
        self.out_dir = out_dir
        self.ig = None
        self.frames = None
        self.path = os.path.join(out_dir, "session_%s.csv" % stamp)
        self.meta_path = os.path.join(out_dir, "session_%s.meta.json" % stamp)
        self.t0 = time.time()
        self.events = []
        self.label = ""
        self.lock = threading.Lock()
        self.running = False
        self.rows = 0

    def event(self, text):
        with self.lock:
            self.events.append(text)

    def row(self, event=""):
        gui, db = self.gui, self.database
        now = time.time()
        r = {"t_s": round(now - self.t0, 3), "t_epoch": round(now, 3), "event": event, "label": self.label}
        for flag in MODE_FLAGS:
            r[flag] = int(bool(getattr(gui, flag, False)))
        for col, attr in GUI_VALUES:
            r[col] = _call(gui, attr, "value")
        for col, attr in GUI_CHECKS:
            r[col] = _call(gui, attr, "isChecked")
        for col, attr in GUI_SLIDERS:
            r[col] = _call(gui, attr, "value")
        coefficient = getattr(getattr(gui, "fiber_camera", None), "diameter_coefficient", "")
        r["diameter_coefficient_mm_per_px"] = coefficient
        for col, attr in DB_LATEST:
            r[col] = _last(getattr(db, attr, []))
        diameter = r["diameter_mm"]
        try:
            r["diameter_px"] = round(float(diameter) / float(coefficient), 2) if diameter != "" and float(coefficient) > 0 else ""
        except (TypeError, ValueError, ZeroDivisionError):
            r["diameter_px"] = ""
        for col, attr in DB_COUNTS:
            try:
                r[col] = len(getattr(db, attr, []))
            except Exception:
                r[col] = ""
        for col in IG_COLUMNS:
            r[col] = ""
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
        """Console status: IG, camera, temperature, spooler."""
        r = getattr(self, "last_row", None) or {}

        def f(key, fmt):
            v = r.get(key, "")
            try:
                return fmt % float(v)
            except (TypeError, ValueError):
                return "--"
        ig = "IG %s mm (n=%s, age %s s)" % (f("ig_mm_mean_window", "%.3f"), r.get("ig_n_window", "--") or "--",
                                            f("ig_age_s", "%.2f")) if self.ig is not None else "IG off"
        return "[run %6.0fs] %s | camera %s mm | T %s C | spool %s rpm" % (
            r.get("t_s", 0) or 0, ig, f("diameter_mm", "%.3f"), f("temperature_filtered_C", "%.1f"), f("spooler_rpm", "%.1f"))

    def write_meta(self):
        meta = {"started": datetime.fromtimestamp(self.t0).isoformat(timespec="seconds"), "sample_period_s": self.period,
                "csv": os.path.basename(self.path), "columns": COLUMNS, "calibration": {}}
        if self.ig is not None:
            meta["ig_sensor"] = {"port": self.ig.port, "stream_csv": os.path.basename(self.ig.stream_path),
                                 "calibration_file": self.ig.calib_path, "calibration_mm_per_mv_offset_mm": self.ig.calib,
                                 "mean_window_s": IG_WINDOW_S}
        if self.frames is not None:
            meta["frames"] = self.frames.meta()
        try:
            meta["calibration"] = {k: self.database.get_calibration_data(k)
                                   for k in ("diameter_coefficient", "motor_slope", "motor_intercept")}
        except Exception as exc:
            meta["calibration_error"] = str(exc)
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
                        writer.writerow(self.row(event=text))
                    r = self.row()
                    writer.writerow(r)
                    self.last_row = r
                    fh.flush()
                    self.rows += 1
                    if self.rows % HEARTBEAT_ROWS == 0:
                        print(self.status_line())
                except Exception as exc:
                    print("[data_retrieval] row skipped: %s" % exc)
                next_tick += self.period
                delay = next_tick - time.time()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_tick = time.time()

    def start(self):
        self.running = True
        self.write_meta()
        thread = threading.Thread(target=self.loop, daemon=True)
        thread.start()
        print("[data_retrieval] recording to %s every %.2f s" % (self.path, self.period))
        return thread

    def stop(self):
        self.running = False


def patch_database(database, recorder):
    """Adds Database.spooler_rpm and logs an event on GUI CSV download."""
    if not hasattr(database, "spooler_rpm"):
        database.spooler_rpm = []
    original = database.generate_csv

    def generate_csv(filename, *args, **kwargs):
        recorder.event("download_csv:%s" % filename)
        return original(filename, *args, **kwargs)

    database.generate_csv = staticmethod(generate_csv) if isinstance(database, type) else generate_csv


def patch_spooler_open_loop(spooler_cls, database):
    """spooler.py dc_motor_open_loop_control, logging |rpm| instead of clamping to 0-60."""
    def dc_motor_open_loop_control(self, current_time):
        if current_time - self.previous_time <= spooler_cls.SAMPLE_TIME:
            return
        try:
            pwm_value = self.gui.dc_motor_pwm.value()
            delta_time = current_time - self.previous_time
            current_position = self.read_encoder()
            delta_position = current_position - self.previous_position
            current_rpm = abs((delta_position / spooler_cls.PULSES_PER_REVOLUTION) * (60.0 / delta_time))
            if delta_time > 5.0 or current_rpm > 200.0:
                current_rpm = 0.0  # first sample after a pause
            self.previous_position = current_position
            self.previous_time = current_time
            if not hasattr(self, "motor_pwm"):
                self.motor_pwm = self.pwm
            self.motor_pwm.ChangeDutyCycle(pwm_value)
            self.gui.motor_plot.update_plot(current_time, current_rpm, 0)
            database.spooler_timestamps.append(current_time)
            database.spooler_delta_time.append(delta_time)
            database.spooler_setpoint.append(0)
            database.spooler_rpm.append(current_rpm)
        except Exception as exc:
            print("[data_retrieval] open loop sample skipped: %s" % exc)
    spooler_cls.dc_motor_open_loop_control = dc_motor_open_loop_control


def start_frame_logger(recorder, ig):
    """Starts frame_logger. Call before recorder.start() so the meta lists it."""
    if frame_logger is None or not frame_logger.enabled():
        return None
    from fiber_camera import FiberCamera
    frames = frame_logger.FrameLogger(recorder.stamp, recorder.out_dir, t0=recorder.t0, ig=ig)
    frame_logger.patch_fiber_camera(FiberCamera, frames)
    frames.start()
    recorder.frames = frames
    return frames


def wait_for_ig(ig, timeout=6.0):
    """Waits up to `timeout` s for the first IG sample and reports it."""
    t_end = time.time() + timeout
    while time.time() < t_end and ig.samples == 0:
        time.sleep(0.1)
    last = ig.latest()
    if last is not None:
        print("[ig_sensor] streaming: %.3f mm (%.1f mV) from %s" % (last[1], last[2], ig.port))
        return
    print("[ig_sensor] NO DATA from %s yet (%s)." % (ig.port, ig.last_error or "port opened, nothing received"))
    print("            Check the USB cable and `ls /dev/ttyACM*`, and that no other program holds the port "
          "(Arduino Serial Monitor).")
    print("            The GUI starts anyway; the sensor reconnects by itself when the Teensy shows up.")


def compare_after_run(recorder, ig):
    """Runs compare_camera_ig.py on the session and prints the summary."""
    if not os.path.exists(COMPARE_SCRIPT):
        return
    if os.environ.get("IG_NO_COMPARE") == "1" or ig.samples < 100:
        return
    import subprocess
    try:
        done = subprocess.run([sys.executable, COMPARE_SCRIPT, recorder.path, "--stream", ig.stream_path],
                              capture_output=True, text=True, timeout=120)
        print("\n[camera vs IG]\n" + (done.stdout or "").strip())
        if done.returncode != 0:
            print((done.stderr or "").strip().splitlines()[-1:] or "comparison skipped")
    except Exception as exc:
        print("[camera vs IG] skipped: %s" % exc)


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import main as fred_main
    from database import Database
    from user_interface import UserInterface
    from spooler import Spooler

    print("Starting FrED Device with data retrieval...")
    ui = UserInterface()
    recorder = Recorder(ui, Database)
    patch_database(Database, recorder)
    patch_spooler_open_loop(Spooler, Database)
    ig = None
    if ig_sensor is not None and os.environ.get("IG_DISABLE") != "1":
        ig = ig_sensor.IGSensor(stamp=recorder.stamp, out_dir=recorder.out_dir)
        if ig.start() is not None:
            wait_for_ig(ig)
    recorder.ig = ig
    frames = start_frame_logger(recorder, ig)
    rec_thread = recorder.start()
    time.sleep(2)

    hardware_thread = threading.Thread(target=fred_main.hardware_control, args=(ui,))
    hardware_thread.start()
    try:
        ui.start_gui()
    except KeyboardInterrupt:
        print("GUI stopped.")
    recorder.event("gui_closed")
    time.sleep(2 * SAMPLE_PERIOD)
    recorder.stop()
    rec_thread.join(timeout=3)
    if frames is not None:
        frames.stop()
    if ig is not None:
        ig.stop()
    print("[data_retrieval] %d rows in %s" % (recorder.rows, recorder.path))
    if ig is not None:
        compare_after_run(recorder, ig)
    hardware_thread.join()
    print("FrED Device Closed.")


if __name__ == "__main__":
    main()
