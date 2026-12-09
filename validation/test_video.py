"""Camera frames next to the rows: the buffer, the clip of a fault, and the shadow twin fed by a stand-in Pi."""
import base64
import csv
import json
import os
import socket
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from twin import video  # noqa: E402

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"not a real image" + bytes([0xFF, 0xD9])


def frame(n, t):
    return {"n": n, "t_s": t, "t_epoch": 1000.0 + t, "w": 48, "h": 24}


def test_the_plugin_meta_segment_is_read_and_a_plain_jpeg_passes():
    import struct
    body = b"fred3:" + json.dumps(frame(7, 1.5)).encode()
    data = JPEG[:2] + bytes([0xFF, 0xFE]) + struct.pack(">H", len(body) + 2) + body + JPEG[2:]
    meta, out = video.split_meta(data)
    assert meta == frame(7, 1.5) and out == data
    assert video.split_meta(JPEG) == (None, JPEG)


def test_the_buffer_keeps_two_minutes_or_everything_since_a_fault():
    buf = video.FrameBuffer(seconds=10)
    for i in range(300):
        buf.add(frame(i, i * 0.1), JPEG)
    assert buf.between(0, 100)[0][0] >= 19.9
    buf.hold(20.0)
    for i in range(300, 600):
        buf.add(frame(i, i * 0.1), JPEG)
    assert buf.between(0, 100)[0][0] == 20.0
    buf.release()
    buf.add(frame(600, 60.0), JPEG)
    assert buf.between(0, 100)[0][0] >= 50.0
    buf.add(frame(601, 1.0), JPEG)                 # a new session: its clock starts again
    assert [t for t, _, _ in buf.between(0, 100)] == [1.0]


def test_a_clip_has_its_frames_and_their_index(tmp_path):
    frames = [(i * 0.2, frame(i, i * 0.2), JPEG) for i in range(5)]
    out = video.write_clip(frames, str(tmp_path))
    assert out["frames"] == 5 and out["seconds"] == 0.8
    with open(tmp_path / "frames.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["file"] for r in rows] == ["frames/%06d.jpg" % i for i in range(5)]
    assert (tmp_path / "frames" / "000004.jpg").read_bytes() == JPEG


class FakePi:
    """Meta, then rows at 10 Hz of device time (sent fast); a frame every other row once video was asked for."""

    def __init__(self, rows=600):
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.rows, self.video, self.go, self.sent = rows, threading.Event(), threading.Event(), 0
        self.requests = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        conn, _ = self.server.accept()
        threading.Thread(target=self.read, args=(conn,), daemon=True).start()
        send = lambda obj: conn.sendall((json.dumps(obj) + "\n").encode())  # noqa: E731
        send({"meta": {"twin_machine": "fred3"}, "stamp": "20261209_120000"})
        n = 0
        for i in range(self.rows):
            if i == 20:
                self.go.wait(10)
            t = round(i * 0.1, 1)
            send({"row": {"t_s": t, "diameter_mm": 0.35, "temperature_filtered_C": 90.0, "ig_mm_latest": 0.34,
                          "spooler_rpm": 30.0}})
            if self.video.is_set() and i % 2 == 0:
                n += 1
                send({"frame": dict(frame(n, t), jpeg=base64.b64encode(JPEG).decode())})      # microscope (no cam)
                if i % 4 == 0:
                    send({"frame": dict(frame(n, t), cam="webcam", jpeg=base64.b64encode(JPEG).decode())})
            self.sent = i + 1
            time.sleep(0.002)
        time.sleep(0.5)
        conn.close()

    def read(self, conn):
        buf = b""
        while True:
            try:
                chunk = conn.recv(4096)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                msg = json.loads(line)
                self.requests.append(msg)
                if msg.get("video"):
                    self.video.set()


def test_the_shadow_streams_the_camera_and_writes_the_clip_of_a_fault(tmp_path, capsys):
    from twin import shadow
    pi = FakePi(rows=600)
    clips = tmp_path / "failures"
    done = threading.Event()

    def run():
        shadow.main(["--host", "127.0.0.1", "--port", str(pi.port), "--no-stdin", "--clips", str(clips),
                     "--machine", "fred3"])
        done.set()

    threading.Thread(target=run, daemon=True).start()
    deadline = time.time() + 10
    while (shadow.state.last_t or 0) < 1.0 and time.time() < deadline:
        time.sleep(0.01)
    shadow.queue_fault("feed_slip", twin=True, physical=False, duration_s=5)
    shadow.start_fault_now(1)
    pi.go.set()
    while pi.sent < 600 and time.time() < deadline + 20:
        time.sleep(0.05)
    time.sleep(0.5)
    shadow.stop_flag.set()
    assert done.wait(15)

    assert {"video": True} == {k: v for k, v in pi.requests[0].items() if k == "video"}
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    assert {"camera": True, "cam": "microscope"} in lines and {"camera": True, "cam": "webcam"} in lines
    frames = [x["frame"] for x in lines if "frame" in x]
    assert frames and base64.b64decode(frames[-1]["jpeg"]) == JPEG
    assert {f["cam"] for f in frames} == {"microscope", "webcam"}
    clip = next(x["clip"] for x in lines if "clip" in x)
    folder = clips / "fault_01_feed_slip"
    assert clip["folder"] == str(folder) and clip["frames"] > 50
    assert 0.4 * clip["frames"] < clip["webcam_frames"] < 0.6 * clip["frames"]       # the webcam in webcam/
    assert (folder / "webcam" / "frames.csv").is_file()
    info = json.loads((folder / "fault.json").read_text(encoding="utf-8"))
    assert info["kind"] == "feed_slip" and info["ig"] is True and info["session"] == "20261209_120000"
    assert info["end_t"] - info["start_t"] == 5.0
    t0, t1 = info["window"]
    assert t0 == round(info["start_t"] - video.PRE_S, 3) and t1 == round(info["end_t"] + video.POST_S, 3)
    with open(folder / "rows.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert "ig_mm_latest" in rows[0] and "fiber_diameter_mm_twin" in rows[0]
    assert any(r["fault"] == "feed_slip" for r in rows)
    with open(folder / "frames.csv", encoding="utf-8") as fh:
        times = [float(r["t_s"]) for r in csv.DictReader(fh)]
    assert times[0] >= t0 and times[-1] <= t1


def test_runner_writes_the_failure_report_into_each_clip(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "apps", "scripts"))
    import workflow_run
    clip_dir = tmp_path / "failures" / "fault_01_feed_slip"
    clip_dir.mkdir(parents=True)
    run = workflow_run.Run.__new__(workflow_run.Run)
    run.id, run.d = "r1", {"name": "first"}
    run.shadow = type("S", (), {"clips": [{"fault_id": 1, "kind": "feed_slip", "folder": str(clip_dir), "frames": 300,
                                            "video": True, "rows": 900}]})()
    run.injected = [{"kind": "feed_slip", "id": 1, "start_t": 200.0, "end_t": 260.0}]
    run.trigger = {"reason": "after_fault", "t": 230.0, "latency_s": 30.0}
    run.verdict = {"truth": "feed_slip", "said": "feed_slip", "correct": True}
    run.action = None
    run.agents = [{"label": "A", "provider": "p", "model": "m", "error": None, "seconds": 3.0, "correct": True,
                   "skeleton": {"id": "twin_tools"}, "calls": [{"name": "twin_residuals"}],
                   "answer": {"fault": "feed_slip", "confidence": 0.8, "evidence": "rpm drop"}}]
    assert run.failure_reports() == [str(clip_dir)]
    report = json.loads((clip_dir / "failure.json").read_text(encoding="utf-8"))
    assert report["fault"]["kind"] == "feed_slip" and report["agents"][0]["tool_calls"] == ["twin_residuals"]
    assert report["verdict"]["correct"] is True and report["trigger"]["latency_s"] == 30.0
    md = (clip_dir / "report.md").read_text(encoding="utf-8")
    assert md.startswith("# Failure: feed_slip") and "| A | twin_tools | feed_slip | yes | twin_residuals |" in md
