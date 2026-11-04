"""Camera frames saved next to the session CSV, for data_retrieval.py and experiment_runner.py.

Every FRAMES_PERIOD_S seconds, the frame that camera_feedback just MEASURED (the same one whose diameter goes into the
Database and the session CSV) is saved as two PNGs plus one row in an index CSV:

    retrieval/frames_<stamp>/000123_1761170769512_raw.png      camera frame as captured (BGR, full size, no crop)
    retrieval/frames_<stamp>/000123_1761170769512_binary.png   output of get_edges (cropped to the middle half rows)
    retrieval/frames_<stamp>.csv                               one row per saved frame: time, diameter, lines, IG

The number is frame_id (zero padded, so files sort in time order) and the capture time in epoch milliseconds. The
session CSV gets a frame_id column (last frame saved), so every row can be joined to its image.

How it hooks in: FiberCamera.camera_feedback is replaced in memory by a copy with the same steps (fiber_camera.py is not
modified). The copy keeps the raw frame, the binary image and the Hough lines and hands them to a writer thread, so PNG
encoding never slows the control loop. If the queue is full the frame is skipped, never the measurement.

Frames are only saved while "Start Camera Feed" is on (that is when camera_feedback runs and diameters are logged).

Options through the environment:
    FRAMES_DISABLE=1         do not save frames
    FRAMES_PERIOD_S=1.0      seconds between saved frames (a 640x480 raw PNG is ~0.3-0.6 MB: ~1-2 GB per hour at 1 s;
                             0 = every measured frame, several GB per 10 min)
    FRAMES_MIN_FREE_MB=1000  stop saving when the disk has less free space than this
"""
import csv
import os
import queue
import shutil
import sys
import threading
import time

import cv2
import numpy as np

PERIOD_S = float(os.environ.get("FRAMES_PERIOD_S", "1.0"))
MIN_FREE_MB = float(os.environ.get("FRAMES_MIN_FREE_MB", "1000"))
IG_WINDOW_S = 0.6   # same window as data_retrieval.IG_WINDOW_S
QUEUE_SIZE = 8

INDEX_COLUMNS = ["frame_id", "t_epoch", "t_s", "hw_time_s", "raw_png", "binary_png",
                 "diameter_mm", "diameter_px", "diameter_coefficient_mm_per_px", "n_lines", "lines_x0y0x1y1",
                 "crop_row_start", "crop_row_end", "cam_erode", "cam_dilate", "cam_gaussian", "cam_binary",
                 "ig_mm_latest", "ig_mm_mean_window", "ig_n_window", "ig_age_s"]


def enabled():
    return os.environ.get("FRAMES_DISABLE") != "1"


class FrameLogger:
    """Rate-limits, queues and writes frames. Never raises into the camera loop."""

    def __init__(self, stamp, out_dir, t0=None, period=PERIOD_S, ig=None):
        self.stamp, self.out_dir, self.period, self.ig = stamp, out_dir, period, ig
        self.t0 = t0 if t0 is not None else time.time()
        self.dir = os.path.join(out_dir, "frames_%s" % stamp)
        self.index_path = os.path.join(out_dir, "frames_%s.csv" % stamp)
        self.queue = queue.Queue(maxsize=QUEUE_SIZE)
        self.next_id = 0
        self.last_id = ""          # last frame written, read by the session CSV
        self.saved = 0
        self.dropped = 0
        self.last_offer = 0.0
        self.disk_full = False
        self.running = False
        self._thread = None

    def meta(self):
        return {"dir": os.path.basename(self.dir), "index_csv": os.path.basename(self.index_path),
                "period_s": self.period, "raw": "BGR as captured, full frame", "binary": "get_edges output, rows crop_row_start:crop_row_end"}

    # ---- called from the camera loop (hardware thread) --------------------------------------------------------------
    def offer(self, t_capture, hw_time, raw_bgr, binary, lines, diameter_mm, coefficient, camera):
        if not self.running or self.disk_full or t_capture - self.last_offer < self.period:
            return
        self.last_offer = t_capture
        item = {"frame_id": self.next_id, "t_epoch": t_capture, "hw_time_s": hw_time, "raw": raw_bgr, "binary": binary,
                "lines": lines, "diameter_mm": diameter_mm, "coefficient": coefficient,
                "flags": [int(bool(getattr(camera, a, False))) for a in ("erode_enabled", "dilate_enabled",
                                                                          "gaussian_enabled", "binary_enabled")],
                "crop": (raw_bgr.shape[0] // 4, 3 * raw_bgr.shape[0] // 4)}
        item["ig"] = self._ig_at(t_capture)
        try:
            self.queue.put_nowait(item)
            self.next_id += 1
        except queue.Full:
            self.dropped += 1

    def _ig_at(self, t):
        out = {"ig_mm_latest": "", "ig_mm_mean_window": "", "ig_n_window": "", "ig_age_s": ""}
        if self.ig is None:
            return out
        try:
            last = self.ig.latest()
            if last is not None:
                out["ig_mm_latest"] = round(last[1], 4)
                out["ig_age_s"] = round(t - last[0], 3)
            mean, n = self.ig.mean_between(t - IG_WINDOW_S, t)
            out["ig_n_window"] = n
            if n:
                out["ig_mm_mean_window"] = round(mean, 4)
        except Exception:
            pass
        return out

    # ---- writer thread ------------------------------------------------------------------------------------------------
    def _write(self, writer, fh, item):
        free_mb = shutil.disk_usage(self.dir).free / 1e6
        if free_mb < MIN_FREE_MB:
            self.disk_full = True
            print("[frames] stopped: %.0f MB free on disk (limit FRAMES_MIN_FREE_MB=%.0f)" % (free_mb, MIN_FREE_MB))
            return
        base = "%06d_%d" % (item["frame_id"], int(round(item["t_epoch"] * 1000)))
        raw_name, bin_name = base + "_raw.png", base + "_binary.png"
        # HoughLinesP gives (N, 1, 4) or (N, 4) depending on the OpenCV version
        lines = None if item["lines"] is None else np.asarray(item["lines"]).reshape(-1, 4)
        coefficient = item["coefficient"]
        try:
            px = round(float(item["diameter_mm"]) / float(coefficient), 2) if float(coefficient) > 0 else ""
        except (TypeError, ValueError, ZeroDivisionError):
            px = ""
        row = {"frame_id": item["frame_id"], "t_epoch": round(item["t_epoch"], 3),
               "t_s": round(item["t_epoch"] - self.t0, 3), "hw_time_s": round(item["hw_time_s"], 3),
               "raw_png": raw_name, "binary_png": bin_name, "diameter_mm": item["diameter_mm"], "diameter_px": px,
               "diameter_coefficient_mm_per_px": coefficient, "n_lines": 0 if lines is None else len(lines),
               "lines_x0y0x1y1": "" if lines is None else ";".join(" ".join(str(int(v)) for v in line) for line in lines),
               "crop_row_start": item["crop"][0], "crop_row_end": item["crop"][1]}
        for col, val in zip(("cam_erode", "cam_dilate", "cam_gaussian", "cam_binary"), item["flags"]):
            row[col] = val
        row.update(item["ig"])
        cv2.imwrite(os.path.join(self.dir, raw_name), item["raw"])
        cv2.imwrite(os.path.join(self.dir, bin_name), item["binary"])
        writer.writerow(row)
        fh.flush()
        self.saved += 1
        self.last_id = item["frame_id"]

    def _run(self):
        with open(self.index_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=INDEX_COLUMNS)
            writer.writeheader()
            fh.flush()
            while self.running or not self.queue.empty():
                try:
                    item = self.queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                try:
                    self._write(writer, fh, item)
                except Exception as exc:
                    print("[frames] frame %s skipped: %s" % (item.get("frame_id"), exc))

    def start(self):
        os.makedirs(self.dir, exist_ok=True)
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print("[frames] saving 1 frame every %.1f s to %s (only while Start Camera Feed is on)" % (self.period, self.dir))
        return self._thread

    def stop(self):
        """Stops accepting frames and writes what is still queued."""
        self.running = False
        if self._thread:
            self._thread.join(timeout=10.0)
        print("[frames] %d frames saved (%d skipped because the writer was busy) in %s" % (self.saved, self.dropped, self.dir))


def patch_fiber_camera(fiber_camera_cls, frame_logger):
    """Same steps as fiber_camera.py's camera_feedback, plus frame_logger.offer() with the frame that was measured."""
    database = sys.modules[fiber_camera_cls.__module__].Database

    def camera_feedback(self, current_time):
        try:
            success, raw_bgr = self.capture.read()
            t_capture = time.time()
            if not success:
                return

            frame = cv2.cvtColor(raw_bgr, cv2.COLOR_BGR2RGB)
            height, _, _ = frame.shape
            frame = frame[height // 4:3 * height // 4, :]

            edges, binary_frame = self.get_edges(frame)
            detected_lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 30,
                                             minLineLength=30, maxLineGap=100)

            current_diameter = self.get_fiber_diameter(detected_lines)

            self.gui.diameter_plot.update_plot(current_time, current_diameter, self.target_diameter.value())

            database.camera_timestamps.append(current_time)
            database.diameter_delta_time.append(current_time - self.previous_time)
            database.diameter_readings.append(current_diameter)
            database.diameter_setpoint.append(self.target_diameter.value())
            self.previous_time = current_time

            frame_logger.offer(t_capture, current_time, raw_bgr, binary_frame, detected_lines,
                               current_diameter, self.diameter_coefficient, self)
        except Exception as e:
            print(f"Error in camera feedback: {e}")

    fiber_camera_cls.camera_feedback = camera_feedback
