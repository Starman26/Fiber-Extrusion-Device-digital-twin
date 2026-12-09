"""Live rows: the machine's rows go to the relay the device was told about, and nowhere else."""
import json
import threading
import time

import pytest

from orion_bridge.handlers.base import HandlerError
from orion_bridge_fred3 import streaming

from conftest import wait_until

websockets_server = pytest.importorskip("websockets.sync.server")

TOKEN = "t" * 32


class Relay:
    """A stand-in for ORION's /ws/live/publish: records every init and every text message."""

    def __init__(self, close_after=None):
        self.inits, self.messages, self.close_after = [], [], close_after
        self.connected = threading.Event()
        self._server = websockets_server.serve(self._handle, "127.0.0.1", 0)
        self.port = self._server.socket.getsockname()[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def _handle(self, ws):
        self.inits.append(json.loads(ws.recv()))
        self.connected.set()
        try:
            for message in ws:
                self.messages.append(message)
                if self.close_after and len(self.messages) >= self.close_after:
                    ws.close()
                    return
        except Exception:  # noqa: BLE001
            pass

    @property
    def url(self):
        return f"ws://127.0.0.1:{self.port}/ws/live/publish"

    def decoded(self):
        return [json.loads(m) for m in list(self.messages) if isinstance(m, str)]

    def frames(self):
        return [streaming.split_meta(m) for m in list(self.messages) if isinstance(m, bytes)]

    def rows(self):
        return [m["row"] for m in self.decoded() if "row" in m]

    def stop(self):
        self._server.shutdown()


@pytest.fixture
def relay():
    r = Relay()
    yield r
    r.stop()


def params(relay, **extra):
    p = {"kind": "rows", "url": relay.url, "stream_id": "s1", "token": TOKEN}
    p.update(extra)
    return p


# ── where rows may go ─────────────────────────────────────────────────────────

def test_known_servers_and_this_computer_are_allowed():
    assert streaming.check_url("ws://127.0.0.1:9/ws/live/publish").startswith("ws://127.0.0.1")
    assert streaming.check_url("wss://localhost/x")
    try:
        from orion_bridge.servers import SERVERS
    except Exception:  # noqa: BLE001
        return
    for info in SERVERS.values():
        host = streaming.urlsplit(info.get("url") or "").hostname
        if host:
            assert streaming.check_url(f"wss://{host}/ws/live/publish")


@pytest.mark.parametrize("url,why", [
    ("https://127.0.0.1/x", "ws:// or wss://"),
    ("wss://evil.example/ws/live/publish", "does not publish"),
    ("", "ws:// or wss://"),
])
def test_other_destinations_are_refused(url, why):
    with pytest.raises(ValueError, match=why):
        streaming.check_url(url)


def test_operator_can_allow_a_host_but_only_encrypted():
    assert streaming.check_url("wss://10.0.0.5/x", ["10.0.0.5"])
    with pytest.raises(ValueError, match="wss://"):
        streaming.check_url("ws://10.0.0.5/x", ["10.0.0.5"])


# ── the actions ───────────────────────────────────────────────────────────────

def test_stream_actions_are_not_in_the_card(mock_dev):
    h = mock_dev()
    assert "_stream_start" in h._actions and "_stream_stop" in h._actions
    card = h.capability_card()
    assert "_stream_start" not in card["actions"] and "_stream_stop" not in card["actions"]
    assert card["live_rows"]["rate_hz_max"] == 10.0


def test_video_is_refused_here_and_nothing_starts(mock_dev, relay):
    h = mock_dev()
    with pytest.raises(HandlerError, match="rows, not video"):
        h.handle("_stream_start", params(relay, kind="video"))
    assert h._stream is None and relay.inits == []


def test_refused_destination_is_a_handler_error_and_nothing_starts(mock_dev):
    h = mock_dev()
    with pytest.raises(HandlerError, match="does not publish"):
        h.handle("_stream_start", params(Relay(), url="wss://evil.example/x"))
    assert h._stream is None


def test_missing_token_is_refused(mock_dev, relay):
    h = mock_dev()
    with pytest.raises(HandlerError, match="token"):
        h.handle("_stream_start", params(relay, token=""))
    assert relay.inits == []


def test_header_first_then_every_row_at_the_machine_rate(mock_dev, relay):
    h = mock_dev()
    out = h.handle("_stream_start", params(relay))
    assert out["status"] == "ok" and out["streaming"] is True and out["kind"] == "rows"
    assert relay.connected.wait(3.0)
    assert relay.inits == [{"stream_id": "s1", "token": TOKEN}]
    assert wait_until(lambda: len(relay.rows()) >= 10, timeout=4.0)
    msgs = relay.decoded()
    assert "meta" in msgs[0] and msgs[0]["stamp"]                 # the session header first
    assert "columns" in msgs[0]["meta"]
    rows = relay.rows()
    assert all("t_s" in r for r in rows) and len(rows[0]) >= 20          # whole rows, every column
    assert all(b["t_s"] >= a["t_s"] for a, b in zip(rows, rows[1:]))
    seconds = time.monotonic() - h._stream.started
    assert len(rows) / seconds > 7.0                               # 10 Hz, less the start-up
    h.handle("_stream_stop", {"stream_id": "s1"})


def test_rows_are_thinned_to_the_requested_rate(mock_dev, relay):
    h = mock_dev()
    h.handle("_stream_start", params(relay, rate_hz=2))
    assert relay.connected.wait(3.0)
    time.sleep(2.2)
    n = len(relay.rows())
    assert 3 <= n <= 6, n
    assert h._stream.status()["rate_hz"] == 2.0


def test_stop_ends_the_stream_and_the_machine_info_says_so(mock_dev, relay):
    h = mock_dev()
    h.handle("_stream_start", params(relay))
    assert relay.connected.wait(3.0)
    assert h.handle("get_machine_info", {})["live_rows"]["active"] is True
    pub = h._stream
    out = h.handle("_stream_stop", {"stream_id": "s1"})
    assert out["streaming"] is False and out["ended_because"] == "stopped by the server"
    assert pub.finished.is_set() and h._stream is None
    assert h.handle("get_machine_info", {})["live_rows"] is None
    assert h.handle("_stream_stop", {"stream_id": "s1"})["note"]
    assert h._link.running                                         # the link to the machine is untouched


def test_when_the_relay_closes_the_device_stops_by_itself(mock_dev):
    relay = Relay(close_after=3)
    try:
        h = mock_dev()
        h.handle("_stream_start", params(relay))
        pub = h._stream
        assert pub.finished.wait(5.0)
        assert pub.ended_because == "closed by the server" and not pub.error
        assert h._stream.status()["active"] is False
    finally:
        relay.stop()


def test_a_new_start_replaces_the_old_stream(mock_dev, relay):
    h = mock_dev()
    h.handle("_stream_start", params(relay, stream_id="s1"))
    first = h._stream
    h.handle("_stream_start", params(relay, stream_id="s2"))
    assert first.finished.wait(3.0) and first.ended_because == "replaced by a new stream"
    assert h._stream.stream_id == "s2"
    assert [i["stream_id"] for i in relay.inits] == ["s1", "s2"]


def test_disconnecting_the_device_stops_the_stream(mock_dev, relay):
    h = mock_dev()
    h.handle("_stream_start", params(relay))
    pub = h._stream
    h.disconnect()
    assert pub.finished.wait(3.0) and pub.ended_because == "the bridge disconnected the device"
    assert h._stream is None


def test_no_relay_listening_is_reported(mock_dev):
    h = mock_dev()
    with pytest.raises(HandlerError, match="could not open the rows channel"):
        h.handle("_stream_start", params(Relay(), url="ws://127.0.0.1:1/ws/live/publish"))
    assert h._stream is None


def test_a_slow_relay_drops_the_oldest_rows_and_counts_them():
    class Link:
        def add_listener(self, fn):
            pass

        def remove_listener(self, fn):
            pass

        def meta(self):
            return {}, None

    pub = streaming.RowPublisher(Link(), url="ws://127.0.0.1:1/x", stream_id="s", token=TOKEN,
                                 rate_hz=10, max_seconds=60, max_message_bytes=64_000)
    for i in range(streaming.QUEUE_ROWS + 10):
        pub._listen("row", {"i": i})
    assert pub.dropped == 10
    assert pub._queue.get_nowait() == ("row", {"i": 10})           # the newest rows stayed


# ── camera frames on the same socket ──────────────────────────────────────────

def test_camera_frames_ride_with_the_rows_and_carry_their_time(mock_dev, relay):
    h = mock_dev()
    h.handle("_stream_start", params(relay))
    assert relay.connected.wait(3.0)
    assert wait_until(lambda: len(relay.frames()) >= 5, timeout=4.0)
    meta, data = relay.frames()[-1]
    assert data[:2] == bytes([0xFF, 0xD8]) and set(meta) == {"cam", "n", "t_s", "t_epoch", "w", "h"}
    rows = relay.rows()
    assert rows and abs(meta["t_s"] - rows[-1]["t_s"]) < 2.0           # on the clock of the rows
    by_cam = {}
    for m, _ in relay.frames():
        by_cam.setdefault(m["cam"], []).append(m["n"])
    assert set(by_cam) == {"microscope", "webcam"}                     # both cameras, each in its own order
    assert all(ns == sorted(ns) for ns in by_cam.values())
    status = h._stream.status()
    assert status["frames"] >= 5 and status["video_fps"] == streaming.VIDEO_FPS
    assert len(relay.rows()) / (time.monotonic() - h._stream.started) > 7.0    # frames never slow the rows
    assert h._link.info()["camera"] is True and sorted(h._link.info()["cameras"]) == ["microscope", "webcam"]
    h.handle("_stream_stop", {"stream_id": "s1"})
    assert wait_until(lambda: h._link._video_wanted == 0)


def test_video_fps_zero_sends_rows_only(mock_dev, relay):
    h = mock_dev(video_fps=0)
    h.handle("_stream_start", params(relay))
    assert relay.connected.wait(3.0)
    assert wait_until(lambda: len(relay.rows()) >= 10, timeout=4.0)
    assert relay.frames() == [] and h._link._video_wanted == 0
    h.handle("_stream_stop", {"stream_id": "s1"})


def test_no_camera_feed_means_no_frames_and_the_link_says_so(mock_dev, relay):
    h = mock_dev()
    h._mock.camera = h._mock.webcam = False
    h.handle("_stream_start", params(relay))
    assert relay.connected.wait(3.0)
    assert wait_until(lambda: h._link.info()["camera"] is False, timeout=3.0)
    time.sleep(0.5)
    assert relay.frames() == [] and len(relay.rows()) > 0
    h.handle("_stream_stop", {"stream_id": "s1"})


def test_frame_meta_round_trip_and_plain_jpegs_pass_through():
    jpeg = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"rest"
    meta, data = streaming.split_meta(streaming.with_meta(jpeg, {"n": 3, "t_s": 1.5}))
    assert meta == {"n": 3, "t_s": 1.5} and data.endswith(b"rest")
    assert streaming.split_meta(jpeg) == (None, jpeg)
    with pytest.raises(ValueError):
        streaming.with_meta(b"PNG", {})
