"""Fiber width measured at any angle, and its calibration to mm. No GUI: used live and on saved frames.

Why: the original get_fiber_diameter takes the x spread of the Hough line END POINTS. That is the width only when the fiber
is vertical; tilted, it adds the tilt (the 2026-11-03 run: fiber at ~9-10 deg, 48.5 px reported for a 36.5 px band).

Method, on the binary image of get_edges:
  1. largest white connected component = the fiber (specks and reflections are smaller)
  2. its axis with cv2.fitLine (any angle, vertical or horizontal)
  3. every pixel projected on the axis (s) and across it (t); the band is cut in slices along s, and in each slice the
     width is the spread of t (max - min + 1), which ignores dark streaks inside the band
  4. width = median of the slices away from the image borders (where the crop cuts the band at a slant)
Quality, logged with every measurement:
  angle_deg   fiber axis from vertical (+ leans right going up)
  center_x    where the axis crosses the middle row
  spread      (p75 - p25) / median of the slice widths: a clean straight band is < 0.1
  sharpness   edge gradient / band contrast on the gray image, 1/px: drops when the fiber leaves the focal plane
A measurement is valid when the band is long enough and its slices agree (spread); live, it must also be sharper than
width_min_sharpness (chosen by calibrate_camera.py from the run it calibrates on).

Calibration: diameter_mm = width_mm_per_px * width_px + width_offset_mm, in calibration.yaml (written by calibrate_camera.py).
"""
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
from . import paths

CALIBRATION_PATH = paths.calibration_path()

MIN_AREA_PX = 300        # smaller white blobs are not a fiber
MIN_LENGTH_FRAC = 0.6    # band length along its axis / crop height
MAX_SPREAD = 0.25
SLICE_PX = 4.0           # slice length along the axis
TRIM_FRAC = 0.15         # slices dropped at each end of the band


def preprocess(frame_rgb, erode=True, dilate=True, gaussian=True, binary=True, threshold=100):
    """Same filters as FiberCamera.get_edges (for calibration without the GUI); returns (gray, binary)."""
    gray = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2GRAY)
    f = gray
    kernel = np.ones((5, 5), np.uint8)
    if erode:
        f = cv2.erode(f, kernel, iterations=2)
    if dilate:
        f = cv2.dilate(f, kernel, iterations=2)
    if gaussian:
        f = cv2.GaussianBlur(f, (5, 5), 0)
    if binary:
        _, f = cv2.threshold(f, threshold, 255, cv2.THRESH_BINARY)
    return gray, f


def crop_rows(frame):
    """The rows fiber_camera.py measures: the middle half of the image."""
    h = frame.shape[0]
    return frame[h // 4:3 * h // 4]


def _invalid(reason, **extra):
    out = {"valid": False, "reason": reason, "width_px": float("nan"), "angle_deg": float("nan"),
           "center_x": float("nan"), "spread": float("nan"), "sharpness": float("nan"), "length_px": 0.0}
    out.update(extra)
    return out


def measure(binary, gray=None, details=False):
    """Width of the fiber band in px, perpendicular to its axis. binary: uint8 image, fiber white (>127).
    details=True adds "axis" (x0, y0, vx, vy) and "slices" [(s_center, t_min, t_max), ...] to draw how it measured:
    a point (s, t) is at x = x0 + s*vx - t*vy, y = y0 + s*vy + t*vx."""
    mask = (binary > 127).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n < 2:
        return _invalid("no fiber")
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[k, cv2.CC_STAT_AREA] < MIN_AREA_PX:
        return _invalid("too small")
    ys, xs = np.nonzero(labels == k)
    pts = np.column_stack([xs, ys]).astype(np.float32)
    vx, vy, x0, y0 = [float(v) for v in cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()]
    if vy < 0:   # axis pointing down the image, so the angle sign is stable
        vx, vy = -vx, -vy
    dx, dy = xs - x0, ys - y0
    s = dx * vx + dy * vy          # along the axis
    t = -dx * vy + dy * vx         # across the axis
    s_min, s_max = float(s.min()), float(s.max())
    length = s_max - s_min
    h, w = binary.shape[:2]
    angle = math.degrees(math.atan2(-vx, vy))   # 0 = vertical, + = leans right going up
    center_x = x0 + vx * ((h / 2.0 - y0) / vy) if abs(vy) > 1e-6 else float("nan")
    expected = min(h / max(abs(vy), 1e-6), w / max(abs(vx), 1e-6))   # length of a band crossing the whole crop
    if length < MIN_LENGTH_FRAC * expected:
        return _invalid("too short", angle_deg=angle, center_x=center_x, length_px=length)

    lo, hi = s_min + TRIM_FRAC * length, s_max - TRIM_FRAC * length
    keep = (s >= lo) & (s < hi)
    idx = ((s[keep] - lo) // SLICE_PX).astype(np.int64)
    tk = t[keep]
    n_slices = int(idx.max()) + 1 if idx.size else 0
    if n_slices < 5:
        return _invalid("too short", angle_deg=angle, center_x=center_x, length_px=length)
    t_max = np.full(n_slices, -np.inf)
    t_min = np.full(n_slices, np.inf)
    np.maximum.at(t_max, idx, tk)
    np.minimum.at(t_min, idx, tk)
    ok = np.isfinite(t_max) & np.isfinite(t_min)
    widths = (t_max[ok] - t_min[ok]) + 1.0
    width = float(np.median(widths))
    p25, p75 = np.percentile(widths, [25, 75])
    spread = float((p75 - p25) / width) if width > 0 else float("inf")

    sharpness = float("nan")
    if gray is not None:
        sharpness = _sharpness(gray, labels == k)
    out = {"valid": spread <= MAX_SPREAD, "reason": "" if spread <= MAX_SPREAD else "uneven band",
           "width_px": width, "angle_deg": angle, "center_x": float(center_x), "spread": spread,
           "sharpness": sharpness, "length_px": length}
    if details:
        centers = lo + (np.arange(n_slices) + 0.5) * SLICE_PX
        out["axis"] = (x0, y0, vx, vy)
        out["slices"] = [(float(centers[i]), float(t_min[i]), float(t_max[i])) for i in np.flatnonzero(ok)]
        out["component"] = labels == k
    return out


def _sharpness(gray, band):
    """Mean gradient on the band border divided by the band/background contrast (1/px, ~1/edge blur width)."""
    band_u8 = band.astype(np.uint8)
    border = cv2.dilate(band_u8, np.ones((3, 3), np.uint8)) ^ cv2.erode(band_u8, np.ones((3, 3), np.uint8))
    if not border.any():
        return float("nan")
    g = gray.astype(np.float32)
    grad = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) / 8.0
    inside = g[band & ~border.astype(bool)]
    outside = g[~cv2.dilate(band_u8, np.ones((9, 9), np.uint8)).astype(bool)]
    if inside.size == 0 or outside.size == 0:
        return float("nan")
    contrast = float(np.median(inside) - np.median(outside))
    if contrast <= 1:
        return float("nan")
    return float(np.mean(grad[border.astype(bool)]) / contrast)


# ---- calibration ------------------------------------------------------------------------------------------------------
class Calibration:
    def __init__(self, mm_per_px, offset_mm=0.0, source="", min_sharpness=0.0):
        self.mm_per_px, self.offset_mm, self.source = float(mm_per_px), float(offset_mm), source
        self.min_sharpness = float(min_sharpness)

    def accepts(self, m):
        """Valid band and in focus (a NaN sharpness, no gray image, is not rejected)."""
        return bool(m["valid"]) and not (m["sharpness"] < self.min_sharpness)

    def to_mm(self, width_px):
        return self.mm_per_px * width_px + self.offset_mm

    def __repr__(self):
        return "%.6f mm/px %+.4f mm, min sharpness %.3f (%s)" % (self.mm_per_px, self.offset_mm, self.min_sharpness,
                                                                 self.source or "no source")


def load_calibration(path=None):
    """Calibration from calibration.yaml, or None when width_mm_per_px is not there yet."""
    path = path or paths.calibration_to_read()
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        if float(data.get("width_mm_per_px", -1)) > 0:
            return Calibration(data["width_mm_per_px"], data.get("width_offset_mm", 0.0),
                               str(data.get("width_calibration_source", "")), data.get("width_min_sharpness", 0.0))
    except Exception:
        pass
    return None


def save_calibration(cal, path=CALIBRATION_PATH):
    """Adds / replaces the width_* keys and keeps everything else in calibration.yaml."""
    import yaml
    data = {}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    source = path if os.path.exists(path) else paths.calibration_to_read()
    if os.path.exists(source):
        with open(source, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    data["width_mm_per_px"] = float(cal.mm_per_px)
    data["width_offset_mm"] = float(cal.offset_mm)
    data["width_calibration_source"] = cal.source
    data["width_min_sharpness"] = float(cal.min_sharpness)
    with open(path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, default_flow_style=False)
