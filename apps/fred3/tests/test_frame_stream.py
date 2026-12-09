"""Camera video on the twin link without the GUI: python/twin/frame_stream.py + link.py with a stand-in recorder.

    python -m pytest apps/fred3/tests/test_frame_stream.py
"""
import base64
import json
import os
import socket
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("cv2")
from python.twin import frame_stream, link, webcam  # noqa: E402


class Recorder:
    stamp = "20261209_120000"
    meta_path = "missing.json"
    t0 = time.time() - 100.0


def read_lines(sock, out, stop):
    buf = b""
    while not stop.is_set():
        try:
            chunk = sock.recv(1 << 16)
        except socket.timeout:
            continue
        except OSError:
            return
        if not chunk:
            return
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            out.append(json.loads(line))


@pytest.fixture
def pi():
    server = link.TwinLink(Recorder(), port=0)
    server.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.server.bind(("127.0.0.1", 0))
    server.server.listen(2)
    server.port = server.server.getsockname()[1]
    server.running = True
    threading.Thread(target=server._accept, daemon=True).start()
    stream = frame_stream.FrameStream(server, Recorder.t0, fps=10).start()
    server.cameras["microscope"] = stream
    stop = threading.Event()
    frame = np.zeros((480, 1280, 3), np.uint8)
    frame[200:260, :] = 255

    def camera():
        while not stop.is_set():
            stream.offer(time.time(), frame)
            time.sleep(0.03)

    threading.Thread(target=camera, daemon=True).start()
    yield server
    stop.set()
    stream.stop()
    server.stop()


def client(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(0.2)
    msgs, stop = [], threading.Event()
    threading.Thread(target=read_lines, args=(sock, msgs, stop), daemon=True).start()
    return sock, msgs, stop


def test_frames_only_after_asking_and_only_to_that_client(pi):
    a, a_msgs, a_stop = client(pi.port)
    b, b_msgs, b_stop = client(pi.port)
    time.sleep(0.5)
    assert not any("frame" in m for m in a_msgs + b_msgs)
    assert not pi.wants_video()
    a.sendall(b'{"video": true, "id": 1}\n')
    time.sleep(1.2)
    ack = next(m for m in a_msgs if m.get("id") == 1)
    assert ack == {"video_ack": True, "camera": True, "cameras": ["microscope"], "id": 1}
    frames = [m["frame"] for m in a_msgs if "frame" in m]
    assert 5 <= len(frames) <= 13
    f = frames[-1]
    jpeg = base64.b64decode(f["jpeg"])
    assert jpeg[:2] == bytes([0xFF, 0xD8]) and (f["w"], f["h"]) == (640, 240)
    assert abs(f["t_s"] - (f["t_epoch"] - Recorder.t0)) < 0.01 and f["t_s"] > 99 and f["cam"] == "microscope"
    assert [x["n"] for x in frames] == sorted(x["n"] for x in frames)
    assert not any("frame" in m for m in b_msgs)
    a.sendall(b'{"video": false}\n')
    time.sleep(0.4)
    n = len([m for m in a_msgs if "frame" in m])
    time.sleep(0.6)
    assert len([m for m in a_msgs if "frame" in m]) <= n + 1 and not pi.wants_video()
    for sock, stop in ((a, a_stop), (b, b_stop)):
        stop.set()
        sock.close()


def test_a_client_that_leaves_stops_the_video(pi):
    a, _, stop = client(pi.port)
    a.sendall(b'{"video": true}\n')
    time.sleep(0.3)
    assert pi.wants_video()
    stop.set()
    a.close()
    time.sleep(1.5)
    assert not pi.wants_video() and pi.frame_slot == {}


class StubLink:
    def __init__(self):
        self.wanted = True
        self.cameras = {}
        self.frames = []

    def wants_video(self):
        return self.wanted

    def publish_frame(self, frame):
        self.frames.append(frame)


def test_the_webcam_streams_as_its_own_camera_only_while_video_is_wanted():
    stub = StubLink()
    cam = webcam.start(stub, Recorder.t0, fake=True)
    try:
        time.sleep(1.5)
        assert stub.cameras.get("webcam") is cam.stream and cam.cap is not None
        assert stub.frames and {f["cam"] for f in stub.frames} == {"webcam"}
        assert base64.b64decode(stub.frames[-1]["jpeg"])[:2] == bytes([0xFF, 0xD8])
        stub.wanted = False
        cam.last_wanted -= webcam.IDLE_RELEASE_S + 1
        time.sleep(1.0)
        assert cam.cap is None
        n = len(stub.frames)
        time.sleep(0.6)
        assert len(stub.frames) == n
    finally:
        cam.stop()


def test_webcam_candidates_follow_the_setting():
    assert webcam.candidates("0") == [] and webcam.candidates("off") == []
    assert webcam.candidates("2") == ["/dev/video2"] and webcam.candidates("/dev/video5") == ["/dev/video5"]
