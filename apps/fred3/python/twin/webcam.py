"""Overview webcam of the FrED for the digital twin (cam "webcam"), next to the measuring camera (cam "microscope").

It looks for a USB camera that is not the microscope (hardware/camera_detector.py, a16f:0304), opens it only while a
twin client wants video (link.wants_video) and hands its frames to a FrameStream("webcam") (frame_stream.py). It lets
the camera go 10 s after the last client stopped asking. No webcam, no frames: the twin shows it as not connected and
everything else runs as before. A webcam plugged in later is found on the next try (every 10 s while video is wanted).

    FRED3_WEBCAM=auto           (default) the first USB camera that is not the microscope
    FRED3_WEBCAM=0              no webcam
    FRED3_WEBCAM=/dev/video2    that device (or its number, 2)
    FRED3_WEBCAM_FPS=10         frames read per second (the twin gets FRAME_STREAM_FPS of them)
"""
import math
import os
import subprocess
import threading
import time
from pathlib import Path

SETTING = os.environ.get("FRED3_WEBCAM", "auto").strip()
READ_FPS = min(max(float(os.environ.get("FRED3_WEBCAM_FPS", "10")), 1.0), 30.0)
RETRY_S = 10.0
IDLE_RELEASE_S = 10.0
MICROSCOPE = ("a16f", "0304")


def _props(device):
    try:
        out = subprocess.run(["udevadm", "info", "--query=property", "--name", str(device)],
                             capture_output=True, text=True, timeout=1)
    except (subprocess.SubprocessError, OSError):
        return {}
    if out.returncode != 0:
        return {}
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)


def candidates(setting=SETTING):
    """Devices to try, in order: the configured one, or every USB capture node that is not the microscope."""
    if setting.lower() in ("0", "off", "no", "none", ""):
        return []
    if setting.lower() != "auto":
        return ["/dev/video%s" % setting if setting.isdigit() else setting]
    nodes = sorted(Path("/dev").glob("video*"), key=lambda p: int(p.name[5:]) if p.name[5:].isdigit() else 1 << 30)
    found = []
    for node in nodes:
        p = _props(node)
        if p.get("ID_BUS") != "usb" or ":capture:" not in p.get("ID_V4L_CAPABILITIES", ""):
            continue
        if (p.get("ID_VENDOR_ID"), p.get("ID_MODEL_ID")) == MICROSCOPE:
            continue
        found.append(str(node))
    return found


class FakeWebcam:
    """A drawn view of the machine for `main.py --fake`: spool turning, filament, the time."""

    def __init__(self):
        self.t0 = time.time()

    def read(self):
        import cv2
        import numpy as np
        time.sleep(1.0 / READ_FPS)
        t = time.time() - self.t0
        img = np.full((360, 640, 3), (48, 44, 40), np.uint8)
        cv2.rectangle(img, (60, 60), (200, 300), (90, 90, 95), -1)
        cv2.line(img, (200, 180), (470, 180), (230, 230, 230), 2)
        cv2.circle(img, (520, 180), 70, (120, 120, 130), 6)
        a = t * 1.5
        for k in range(4):
            x = int(520 + 60 * math.cos(a + k * math.pi / 2))
            y = int(180 + 60 * math.sin(a + k * math.pi / 2))
            cv2.line(img, (520, 180), (x, y), (160, 160, 170), 3)
        cv2.putText(img, "fake FrED webcam  t=%.1f s" % t, (20, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        return True, img

    def release(self):
        pass


class Webcam:
    def __init__(self, link, stream, fake=False):
        self.link, self.stream, self.fake = link, stream, fake
        self.cap = None
        self.device = None
        self.running = False
        self.last_wanted = 0.0
        self.next_try = 0.0

    def _open(self):
        if self.fake:
            return FakeWebcam(), "fake"
        import cv2
        for device in candidates():
            cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok, _ = cap.read()
            if ok:
                return cap, device
            cap.release()
        return None, None

    def _release(self, why):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            print("[webcam] %s released (%s)" % (self.device, why))

    def _run(self):
        while self.running:
            now = time.time()
            if self.link.wants_video():
                self.last_wanted = now
            elif self.cap is None or now - self.last_wanted > IDLE_RELEASE_S:
                self._release("nobody wants video")
                time.sleep(0.5)
                continue
            if self.cap is None:
                if now < self.next_try:
                    time.sleep(0.5)
                    continue
                self.cap, self.device = self._open()
                if self.cap is None:
                    self.next_try = now + RETRY_S
                    continue
                self.link.cameras["webcam"] = self.stream
                print("[webcam] streaming %s to the twin" % self.device)
            ok, frame = self.cap.read()
            if not ok:
                self._release("read failed")
                self.next_try = time.time() + RETRY_S
                continue
            self.stream.offer(time.time(), frame)
            if not self.fake:
                time.sleep(max(0.0, 1.0 / READ_FPS - (time.time() - now)))

    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True, name="webcam").start()
        return self

    def stop(self):
        self.running = False
        self._release("stop")
        self.stream.stop()


def start(link, t0, fake=False):
    """The webcam for the twin, or None when FRED3_WEBCAM turns it off."""
    from . import frame_stream
    if SETTING.lower() in ("0", "off", "no", "none", ""):
        return None
    found = "fake" if fake else (", ".join(candidates()) or "none yet, looked for every 10 s while video is wanted")
    print("[webcam] overview webcam: %s" % found)
    stream = frame_stream.FrameStream(link, t0, cam="webcam").start()
    return Webcam(link, stream, fake=fake).start()
