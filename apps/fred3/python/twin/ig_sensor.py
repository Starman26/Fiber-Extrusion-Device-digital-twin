"""Keyence IG-028 diameter reference read through the Teensy 4.1 (USB serial), for data_retrieval.py.

The Teensy (IG028_test/teensy_ig028_reader) prints "t_ms,mv,raw" at 100 Hz. This module reads that stream in a background
thread on the Raspberry Pi, converts mV to mm with ig_calibration.json (written by IG028_test/ig028_logger.py calibrate) and
stamps every sample with the Pi clock, the same clock data_retrieval.py and the camera use, so both can be compared directly.

  - A ring buffer keeps the last HISTORY_S seconds for window means (mean_between).
  - Every sample is also appended to results/ig_stream_<stamp>.csv (t_epoch, t_ms, mv, raw, mm) for offline alignment.
  - Nothing here raises into the application: a missing port, pyserial or calibration only disables the sensor columns.

Usage:  ig = IGSensor(stamp="20261019_101500"); ig.start(); ig.latest(); ig.mean_between(t0, t1); ig.stop()
"""
import csv
import json
import math
import os
import threading
import time
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
CALIB_PATH = os.environ.get("IG_CALIBRATION", os.path.join(HERE, "ig_calibration.json"))
from . import paths

BAUD = 115200
HISTORY_S = 60.0
TEENSY_VID = 0x16C0  # PJRC


def find_port():
    """Port named in IG_PORT, else the first Teensy (USB vendor 0x16C0 or 'Teensy' in the description), else /dev/ttyACM0."""
    forced = os.environ.get("IG_PORT")
    if forced:
        return forced
    try:
        from serial.tools import list_ports
        for p in list_ports.comports():
            if p.vid == TEENSY_VID or "teensy" in (p.description or "").lower():
                return p.device
    except Exception:
        pass
    return "/dev/ttyACM0"


class IGSensor:
    def __init__(self, port=None, baud=BAUD, calib_path=CALIB_PATH, out_dir=None, stamp=None, history_s=HISTORY_S):
        out_dir = out_dir or paths.results_dir()
        self.port = port or find_port()
        self.baud = baud
        self.calib = self._load_calibration(calib_path)
        self.calib_path = calib_path
        os.makedirs(out_dir, exist_ok=True)
        self.stream_path = os.path.join(out_dir, "ig_stream_%s.csv" % (stamp or time.strftime("%Y%m%d_%H%M%S")))
        self.buf = deque(maxlen=int(history_s * 150))   # (t_epoch, mm, mv)
        self.lock = threading.Lock()
        self.running = False
        self.connected = False
        self.samples = 0
        self.last_error = ""
        self._offset = None   # t_epoch - t_ms/1000, tracked as a slow minimum to remove USB/serial buffering jitter
        self._last_t_ms = None
        self._thread = None

    @staticmethod
    def _load_calibration(path):
        try:
            with open(path, encoding="utf-8") as fh:
                c = json.load(fh)
            return float(c["slope_mm_per_mv"]), float(c["offset_mm"])
        except Exception:
            return None

    def mv_to_mm(self, mv):
        if self.calib is None:
            return float("nan")
        return self.calib[0] * mv + self.calib[1]

    # ---- time stamping -------------------------------------------------------------------------------------------
    def _stamp(self, t_arrival, t_ms):
        """Teensy millis() + a tracked offset to the Pi clock. The offset follows the minimum (earliest-looking arrival)."""
        if self._last_t_ms is not None and t_ms < self._last_t_ms:   # Teensy rebooted
            self._offset = None
        self._last_t_ms = t_ms
        candidate = t_arrival - t_ms / 1000.0
        if self._offset is None or candidate < self._offset:
            self._offset = candidate
        else:
            self._offset += 0.0005 * (candidate - self._offset)       # slow drift between the two clocks
        return t_ms / 1000.0 + self._offset

    # ---- reader thread -------------------------------------------------------------------------------------------
    def _open(self):
        import serial
        ser = serial.serial_for_url(self.port, self.baud, timeout=1)
        return ser

    def _run(self):
        try:
            fh = open(self.stream_path, "w", newline="", encoding="utf-8")
        except Exception as exc:
            self.last_error = "cannot write %s: %s" % (self.stream_path, exc)
            fh = None
        writer = csv.writer(fh) if fh else None
        if writer:
            writer.writerow(["t_epoch", "t_ms", "mv", "raw", "mm"])
        last_flush = time.time()
        ser = None
        while self.running:
            if ser is None:
                try:
                    ser = self._open()
                    self.connected = True
                    self.last_error = ""
                    self._offset = None
                    self._last_t_ms = None
                    print("[ig_sensor] connected to %s" % self.port)
                except Exception as exc:
                    self.connected = False
                    self.last_error = str(exc)
                    time.sleep(2.0)
                    continue
            try:
                line = ser.readline().decode("ascii", errors="ignore").strip()
                t_arrival = time.time()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(",")
                if len(parts) != 3:
                    continue
                t_ms, mv, raw = int(parts[0]), float(parts[1]), int(parts[2])
            except ValueError:
                continue
            except Exception as exc:   # port unplugged: reconnect
                self.connected = False
                self.last_error = str(exc)
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                time.sleep(1.0)
                continue
            t = self._stamp(t_arrival, t_ms)
            mm = self.mv_to_mm(mv)
            with self.lock:
                self.buf.append((t, mm, mv))
            self.samples += 1
            if writer:
                writer.writerow([round(t, 4), t_ms, "%.2f" % mv, raw, "%.4f" % mm])
                if time.time() - last_flush > 1.0:
                    fh.flush()
                    last_flush = time.time()
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
        if fh:
            fh.close()

    def start(self):
        try:
            import serial  # noqa: F401
        except ImportError:
            self.last_error = "pyserial missing (pip install pyserial)"
            print("[ig_sensor] %s" % self.last_error)
            return None
        if self.calib is None:
            print("[ig_sensor] no calibration at %s: mm columns will be empty, mV still logged" % self.calib_path)
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print("[ig_sensor] reading %s, stream to %s" % (self.port, self.stream_path))
        return self._thread

    def stop(self):
        self.running = False
        if self._thread:
            self._thread.join(timeout=2.0)

    # ---- queries -------------------------------------------------------------------------------------------------
    def latest(self):
        with self.lock:
            return self.buf[-1] if self.buf else None

    def mean_between(self, t0, t1):
        """(mean mm, number of samples) of the samples with t0 <= t <= t1; (nan, 0) when there are none."""
        with self.lock:
            vals = [mm for t, mm, _ in self.buf if t0 <= t <= t1 and not math.isnan(mm)]
        if not vals:
            return float("nan"), 0
        return sum(vals) / len(vals), len(vals)
