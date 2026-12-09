"""Camera video for the digital twin on the PC: the newest frame the camera measured, as a small JPEG, a few per second.

camera_measure.process_frame offers every frame it measured; offer() only keeps a reference to the newest one, so the
control loop is never slowed. A thread encodes that frame FRAME_STREAM_FPS times a second (scaled to
FRAME_STREAM_WIDTH, JPEG quality FRAME_STREAM_QUALITY) and hands it to the twin link (link.py), which sends it only to
the clients that asked for video ({"video": true}):

    {"frame": {"cam": "microscope", "n": 12, "t_s": 34.5, "t_epoch": 1765..., "w": 640, "h": 480, "jpeg": "<base64>"}}

One FrameStream per camera: "microscope" (the measuring camera, fed by camera_measure.py) and "webcam" (webcam.py).

t_s is on the session clock of the rows (Recorder.t0), so a frame lines up with the row of the same t_s. No camera
feed ("Start Camera Feed" off, or no camera), no frames: the twin shows the camera as not connected, like the IG.

Options through the environment:
    FRAME_STREAM=0            no video for the twin
    FRAME_STREAM_FPS=5        frames per second sent (1..15)
    FRAME_STREAM_WIDTH=640    width of the sent frames in px (the height keeps the aspect)
    FRAME_STREAM_QUALITY=70   JPEG quality (30..95)
"""
import base64
import os
import threading
import time

FPS = min(max(float(os.environ.get("FRAME_STREAM_FPS", "5")), 1.0), 15.0)
WIDTH = int(os.environ.get("FRAME_STREAM_WIDTH", "640"))
QUALITY = min(max(int(os.environ.get("FRAME_STREAM_QUALITY", "70")), 30), 95)


def enabled():
    return os.environ.get("FRAME_STREAM", "1") != "0"


def encode(frame_bgr, width=WIDTH, quality=QUALITY):
    """(jpeg bytes, w, h) of a BGR frame scaled down to width (never up)."""
    import cv2
    h, w = frame_bgr.shape[:2]
    if w > width:
        frame_bgr = cv2.resize(frame_bgr, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)
        h, w = frame_bgr.shape[:2]
    ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return buf.tobytes(), w, h


class FrameStream:
    """Newest camera frame -> link.publish_frame at FPS, only while somebody wants video."""

    def __init__(self, link, t0, fps=FPS, cam="microscope"):
        self.link, self.t0, self.period, self.cam = link, t0, 1.0 / fps, cam
        self.lock = threading.Lock()
        self.newest = None          # (t_epoch, frame)
        self.n = 0
        self.sent = 0
        self.running = False

    def offer(self, t_epoch, frame_bgr):
        """From the camera thread: keep a reference to the newest frame. Never blocks."""
        with self.lock:
            self.newest = (t_epoch, frame_bgr)

    def _run(self):
        last = None
        while self.running:
            time.sleep(self.period)
            if not self.link.wants_video():
                continue
            with self.lock:
                item, self.newest = self.newest, None
            if item is None or item is last:
                continue
            last = item
            t_epoch, frame = item
            try:
                jpeg, w, h = encode(frame)
            except Exception:
                continue
            self.n += 1
            self.link.publish_frame({"cam": self.cam, "n": self.n, "t_s": round(t_epoch - self.t0, 3), "t_epoch": round(t_epoch, 3),
                                     "w": w, "h": h, "jpeg": base64.b64encode(jpeg).decode("ascii")})
            self.sent += 1

    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True, name="frame-stream-" + self.cam).start()
        print("[frame_stream] %s video for the twin: %.0f fps, %d px wide, JPEG %d (sent only when asked)"
              % (self.cam, 1 / self.period, WIDTH, QUALITY))
        return self

    def stop(self):
        self.running = False
        print("[frame_stream] %s: %d frames sent" % (self.cam, self.sent))
