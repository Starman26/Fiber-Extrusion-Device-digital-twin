"""Our fiber measurement inside the FrED 3.0 GUI: calibrated width at any angle (fiber_width.py) on every camera frame.

CameraProcessor.process_frame (python/hardware/camera_processor.py) hands the frame to process_frame() below once
enable() has been called (python/twin/runtime.py). On the same frame it:
  - runs the GUI's own pipeline (preprocess, measure_diameter, median + EMA filters, DIAMETER_COEFFICIENT): kept as
    diameter_legacy_mm ("stock" method) for comparison, and its gray/Gaussian images still feed the GUI views
  - measures the band with fiber_width.measure (largest blob, fitted axis, width across the axis per slice) on the
    fiber_width.preprocess binary, converts it with the calibration in calibration.yaml and filters it with an EMA of
    CAMERA_FILTER_TAU_S seconds (default 3, the filter chosen on the 2026-11-03 IG run)
and gives ONE of them to the GUI (diameter label, graph, data and the value sent to the ESP32 diameter PID), chosen by
CAMERA_METHOD:
    width   (default) ours; when the fiber is lost for more than 2*tau the GUI gets 0 and keeps its last value
    stock   the GUI's original value (ours is still measured and logged)
The Binary and Scan views of the GUI show our binary image and our measurement (axis and slice edges).
CAMERA_TWIN=0 turns all of this off: the GUI runs its original process_frame and the camera columns stay empty.

Calibration: calibration.yaml (width_mm_per_px, width_offset_mm, width_min_sharpness), or the GUI's own Calibration
page: with the width method its samples are our filtered width in px, so the coefficient it computes is saved to
calibration.yaml (source "gui calibration").

LAST holds the latest measurement for the session recorder (columns MEASURE_COLUMNS) and the frame logger.
"""
import math
import os
import threading
import time

import cv2
import numpy as np

from . import fiber_width as fw

METHOD = os.environ.get("CAMERA_METHOD", "width").strip().lower()
FILTER_TAU_S = float(os.environ.get("CAMERA_FILTER_TAU_S", "3.0"))
HOLD_FACTOR = 2.0

MEASURE_COLUMNS = ["cam_method", "diameter_raw_mm", "filter_tau_s", "diameter_legacy_mm", "legacy_px", "width_px",
                   "width_valid", "width_reject_reason", "fiber_angle_deg", "fiber_center_x_px", "width_spread",
                   "edge_sharpness"]

fault_hook = None   # set by faults.py: (raw_mm, usable) -> (raw_mm, usable)
ACTIVE = False      # set by enable(); CameraProcessor.process_frame calls process_frame() below when True

LAST = {"t_epoch": None, "diameter_mm": "", "diameter_px": "", "mm_per_px": "", "n": 0, "measure": {}}
_lock = threading.Lock()
_state = {"cal": None, "frames": None, "method": "width", "coefficient": 0.0105966}
stream = None    # frame_stream.FrameStream: video for the twin, set by runtime.py


def _r(v, n):
    try:
        return round(float(v), n) if np.isfinite(v) else ""
    except (TypeError, ValueError):
        return ""


class EmaFilter:
    """Time-based exponential moving average that holds through short gaps of rejected frames."""

    def __init__(self, tau_s, hold_s):
        self.tau, self.hold = tau_s, hold_s
        self.y = None
        self.t_last = None

    def reset(self):
        self.y, self.t_last = None, None

    def update(self, t, value):
        """value: accepted measurement, or None for a rejected frame. Returns the output (0.0 when there is none)."""
        if self.t_last is not None and t - self.t_last > self.hold:
            self.y = None
        if value is None:
            return self.y if self.y is not None else 0.0
        if self.y is None or self.tau <= 0:
            self.y = value
        else:
            self.y += (1.0 - math.exp(-(t - self.t_last) / self.tau)) * (value - self.y)
        self.t_last = t
        return self.y


def calibration():
    return _state["cal"]


def _scale(cal):
    if cal is not None:
        return cal.mm_per_px, cal.offset_mm
    return float(_state["coefficient"]), 0.0


def _draw(binary, m):
    scan = cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)
    if "axis" not in m:
        return scan
    x0, y0, vx, vy = m["axis"]
    for s, t_min, t_max in m["slices"][::2]:
        p1 = (int(round(x0 + s * vx - t_min * vy)), int(round(y0 + s * vy + t_min * vx)))
        p2 = (int(round(x0 + s * vx - t_max * vy)), int(round(y0 + s * vy + t_max * vx)))
        cv2.line(scan, p1, p2, (0, 255, 0), 1)
    h = binary.shape[0]
    if abs(vy) > 1e-6:
        top = (int(round(x0 + vx * (0 - y0) / vy)), 0)
        bottom = (int(round(x0 + vx * (h - 1 - y0) / vy)), h - 1)
        cv2.line(scan, top, bottom, (0, 0, 255), 1)
    return scan


def enabled():
    return os.environ.get("CAMERA_TWIN", "1") != "0"


def enable(processor_cls, frame_logger=None):
    """Turns our measurement on for every CameraProcessor. Returns the method in use ('width' or 'stock')."""
    global ACTIVE
    cal = fw.load_calibration()
    method = METHOD if METHOD in ("width", "stock") else "width"
    _state.update({"cal": cal, "frames": frame_logger, "method": method,
                   "coefficient": float(processor_cls.DIAMETER_COEFFICIENT)})
    if cal is None:
        print("[camera] no width calibration in calibration.yaml: using the GUI coefficient %.6f mm/px until it is "
              "calibrated (GUI Calibration page)" % processor_cls.DIAMETER_COEFFICIENT)
    else:
        print("[camera] calibrated width: %r" % cal)
    print("[camera] diameter given to the GUI: %s method, EMA tau %.1f s"
          % ("our width" if method == "width" else "stock FrED 3.0", FILTER_TAU_S))
    ACTIVE = True
    return method


def reset(processor):
    """CameraProcessor.reset_measurement_filters."""
    if hasattr(processor, "_width_ema"):
        processor._width_ema.reset()


def process_frame(self):
    """Replaces the body of CameraProcessor.process_frame (self is the CameraProcessor)."""
    method = _state["method"]
    if not self.running:
        return False
    ok, full = self.cap.read()
    if not ok:
        return False
    t = time.time()
    if not hasattr(self, "_width_ema"):
        self._width_ema = EmaFilter(FILTER_TAU_S, HOLD_FACTOR * FILTER_TAU_S)
        self._stock_mm = 0.0
        self._stock_px = float("nan")
    h = full.shape[0]
    frame = full[h // 4:3 * h // 4, :]
    self.raw_frame = frame.copy()

    _, gaussian, stock_binary = self.preprocess(frame)
    self.gaussian_frame = gaussian.copy()
    stock_px, _ = self.measure_diameter(stock_binary)
    stock_ok = self.is_measurement_valid(stock_px)
    if stock_ok:
        px = self.ema_filter(self.median_filter(stock_px))
        self._stock_px = px
        self._stock_mm = px * self.DIAMETER_COEFFICIENT

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    gray, binary = fw.preprocess(rgb)
    m = fw.measure(binary, gray, details=True)
    cal = _state["cal"]
    usable = bool(m["valid"]) if cal is None else cal.accepts(m)
    reason = m["reason"] or ("" if usable else "out of focus")
    a, b = _scale(cal)
    raw_mm = a * m["width_px"] + b if usable else float("nan")
    if fault_hook is not None:
        raw_mm, still = fault_hook(raw_mm, usable)
        if usable and not still:
            usable, reason = False, "fault dropout"
    raw_px = (raw_mm - b) / a if usable else None
    px_f = self._width_ema.update(t, raw_px)
    width_mm = a * px_f + b if px_f > 0 else 0.0

    self.binary_frame = binary
    self.scan_frame = _draw(binary, m)
    if method == "width":
        self.diameter_mm = width_mm
        self.measurement_valid = usable
        if px_f > 0:
            self.filtered_pixel_diameter = px_f
    else:
        self.measurement_valid = stock_ok
        self.diameter_mm = self._stock_mm
        self.filtered_pixel_diameter = self._stock_px

    measure = {"cam_method": method, "diameter_raw_mm": _r(raw_mm, 4),
               "filter_tau_s": FILTER_TAU_S, "diameter_legacy_mm": _r(self._stock_mm, 4),
               "legacy_px": _r(self._stock_px, 2), "width_px": _r(m["width_px"], 2), "width_valid": int(usable),
               "width_reject_reason": reason, "fiber_angle_deg": _r(m["angle_deg"], 2),
               "fiber_center_x_px": _r(m["center_x"], 1), "width_spread": _r(m["spread"], 3),
               "edge_sharpness": _r(m["sharpness"], 3)}
    diameter = self.diameter_mm
    if method == "width":
        d_px, mm_px = (_r(px_f, 2) if px_f > 0 else 0.0), a
    else:
        d_px, mm_px = _r(self._stock_px, 2), self.DIAMETER_COEFFICIENT
    with _lock:
        LAST.update({"t_epoch": t, "diameter_mm": _r(diameter, 4), "diameter_px": d_px, "mm_per_px": mm_px,
                     "n": LAST["n"] + 1, "measure": measure, "width_mm": _r(width_mm, 4)})
    self.last_measure = dict(measure, diameter_px=d_px, diameter_coefficient_mm_per_px=mm_px)
    if stream is not None:
        stream.offer(t, full)
    logger = _state["frames"]
    if logger is not None:
        logger.offer(t, t, full, binary, None, diameter, _FrameInfo(self.last_measure))
    return True


class _FrameInfo:
    """What frame_logger.offer reads from the camera object."""
    erode_enabled = dilate_enabled = gaussian_enabled = binary_enabled = True

    def __init__(self, last_measure):
        self.last_measure = last_measure


def save_gui_calibration(coefficient, median_pixels, known_mm=None):
    """Slot for CameraWorker.calibration_finished: keeps the GUI calibration of our width in calibration.yaml."""
    if METHOD != "width":
        print("[camera] GUI calibration (stock method) not saved to calibration.yaml")
        return
    try:
        old = _state["cal"]
        source = "gui calibration %s, %.2f px%s" % (time.strftime("%Y-%m-%d %H:%M"), float(median_pixels),
                                                    "" if known_mm is None else ", %.3f mm" % known_mm)
        cal = fw.Calibration(float(coefficient), 0.0, source, old.min_sharpness if old is not None else 0.0)
        fw.save_calibration(cal)
        _state["cal"] = cal
        print("[camera] GUI calibration saved to %s: %r" % (fw.CALIBRATION_PATH, cal))
    except Exception as exc:
        print("[camera] GUI calibration not saved: %s" % exc)


def last():
    with _lock:
        return dict(LAST, measure=dict(LAST["measure"]))
