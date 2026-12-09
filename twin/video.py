"""Camera frames of the FrED next to its rows: a short buffer in memory and the clip of every fault.

Frames arrive as JPEGs that carry their own time (apps/fred3 twin/frame_stream.py on the Pi; the fred3 plugin of
ORION puts the same values in a COM segment, ``fred3:{"cam", "n", "t_s", "t_epoch", "w", "h"}``, read by split_meta).
t_s is the session clock of the rows, so a frame lines up with the row of the same t_s. cam is "microscope" (the
measuring camera; frames without cam are its) or "webcam" (the overview webcam); each camera has its own buffer.

FrameBuffer keeps the last BUFFER_S seconds; while a fault is open it keeps everything from PRE_S before its start.
write_clip saves a clip folder:

    frames/000123.jpg     the JPEGs as received (n zero-padded)
    frames.csv            n, t_s, t_epoch, w, h, file
    video.mp4             the same frames at their own pace, when OpenCV is installed (mp4v)

Nothing is written unless a fault happens: the rest of the run is only streamed.
"""
import collections
import csv
import json
import os
import struct
import threading

__all__ = ["BUFFER_S", "PRE_S", "POST_S", "split_meta", "FrameBuffer", "write_clip"]

BUFFER_S = 120.0   # seconds of frames kept in memory when no fault is open
PRE_S = 30.0       # seconds before a fault's start that its clip keeps
POST_S = 30.0      # seconds after its end
META_TAG = b"fred3:"


def split_meta(data):
    """(meta or None, data) of a JPEG with a ``fred3:`` COM segment right after SOI (the fred3 plugin's frames)."""
    if data[:4] == b"\xff\xd8\xff\xfe" and len(data) > 6:
        size = struct.unpack(">H", data[4:6])[0]
        body = data[6:4 + size]
        if body.startswith(META_TAG):
            try:
                return json.loads(body[len(META_TAG):].decode("utf-8")), data
            except ValueError:
                pass
    return None, data


class FrameBuffer:
    """Frames (t_s, meta, jpeg) of the last `seconds`, or since hold(t) while a fault is open. Thread-safe."""

    def __init__(self, seconds=BUFFER_S):
        self.seconds = float(seconds)
        self.items = collections.deque()
        self.lock = threading.Lock()
        self.held_from = None
        self.count = 0

    def add(self, meta, jpeg):
        t = meta.get("t_s")
        if not isinstance(t, (int, float)):
            return
        with self.lock:
            if self.items and t < self.items[-1][0] - 5.0:
                self.items.clear()                  # a new session: its clock starts again
            self.items.append((float(t), meta, jpeg))
            self.count += 1
            keep = t - self.seconds
            if self.held_from is not None:
                keep = min(keep, self.held_from)
            while self.items and self.items[0][0] < keep:
                self.items.popleft()

    def hold(self, t_from):
        """Keep every frame from t_from on (a fault started), until release()."""
        with self.lock:
            self.held_from = t_from if self.held_from is None else min(self.held_from, t_from)

    def release(self):
        with self.lock:
            self.held_from = None

    def latest(self):
        with self.lock:
            return self.items[-1] if self.items else None

    def between(self, t0, t1):
        with self.lock:
            return [item for item in self.items if t0 <= item[0] <= t1]


def write_clip(frames, folder):
    """Writes frames [(t_s, meta, jpeg)] as a clip folder. Returns {"frames", "seconds", "video"}."""
    os.makedirs(os.path.join(folder, "frames"), exist_ok=True)
    with open(os.path.join(folder, "frames.csv"), "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["n", "t_s", "t_epoch", "w", "h", "file"])
        for i, (t, meta, jpeg) in enumerate(frames):
            name = "frames/%06d.jpg" % int(meta.get("n") or i)
            with open(os.path.join(folder, name), "wb") as out:
                out.write(jpeg)
            writer.writerow([meta.get("n"), t, meta.get("t_epoch"), meta.get("w"), meta.get("h"), name])
    seconds = frames[-1][0] - frames[0][0] if len(frames) > 1 else 0.0
    return {"frames": len(frames), "seconds": round(seconds, 1), "video": _mp4(frames, os.path.join(folder, "video.mp4"))}


def _mp4(frames, path):
    """video.mp4 at the frames' mean rate, or None without OpenCV (the JPEGs are always there)."""
    if len(frames) < 2:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    fps = max(1.0, min(30.0, (len(frames) - 1) / max(1e-6, frames[-1][0] - frames[0][0])))
    writer, size = None, None
    try:
        for _, _, jpeg in frames:
            image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                continue
            if writer is None:
                size = (image.shape[1], image.shape[0])
                writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
            if (image.shape[1], image.shape[0]) != size:
                image = cv2.resize(image, size)
            writer.write(image)
    finally:
        if writer is not None:
            writer.release()
    return os.path.basename(path) if writer is not None and os.path.isfile(path) else None
