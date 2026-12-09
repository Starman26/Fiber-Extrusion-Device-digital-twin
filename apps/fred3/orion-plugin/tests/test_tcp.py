"""The handler over real TCP against a fake twin-link server (tests/fake_twin_server.py)."""

from __future__ import annotations

import socket
import time

import pytest

from orion_bridge.handlers.base import HandlerError

import orion_bridge_fred3.handler as handler_module
from conftest import make_handler, wait_until


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ── basics ────────────────────────────────────────────────────────────────────

def test_hello_meta_rows_and_wire_format(tcp_dev):
    dev, srv = tcp_dev()
    info = dev.handle("get_machine_info", {})
    assert info["session_stamp"] == "20261123_101500"
    assert info["machine_meta"]["twin_machine"] == "fred3"
    status = dev.handle("get_status", {})
    assert status["temperature_C"] == 25.0 and status["diameter_camera_mm"] is None
    assert "diameter_ig_mm" not in status and "ig_connected" not in status   # the gauge is hidden by default
    assert status["loops_reported_by_machine"] == {"temperature": True}
    assert "mock" not in status

    out = dev.handle("set_setpoints", {"target_temperature_C": 110, "fan_duty_pct": 30})
    assert out["applied"] == {"target_temperature_C": 110, "fan_duty_pct": 30}
    sent = [m for m in srv.received if "set" in m][-1]
    assert sent["set"] == {"target_temperature_C": 110.0, "fan_duty_pct": 30.0}
    assert isinstance(sent["id"], int)

    dev.handle("set_phase", {"phase": "fiber_broke"})
    assert [m for m in srv.received if "phase" in m][-1]["phase"] == "fiber_broke"


def test_event_rows_reach_get_history(tcp_dev):
    dev, srv = tcp_dev()
    dev.handle("set_setpoints", {"motor_setpoint_rpm": 25})
    assert wait_until(lambda: any("twin_set" in e["event"]
                                  for e in dev.handle("get_history", {"seconds": 10})["events"]))


# ── refusals ──────────────────────────────────────────────────────────────────

def test_refused_teleop_off(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", {"extrusion_motor_rpm": 0.5})
    assert err.value.error_code == "teleop_disabled"
    assert "tick 'Allow digital twin control' in the FrED window" in str(err.value)
    assert getattr(err.value, "fault_type", None) is None
    assert srv.setpoints["extrusion_motor_rpm"] == 0.2
    permissions = dev.handle("get_status", {})["permissions"]
    assert permissions["teleop_enabled"] is False
    assert "control is off" in permissions["last_refusal"]["reason"]


def test_refused_host_not_allowed(tcp_dev):
    dev, srv = tcp_dev(host_allowed=False)
    for action, params in (("set_setpoints", {"fan_duty_pct": 10}),
                           ("inject_fault", {"fault": "feed_slip"}),
                           ("set_phase", {"phase": "waiting"})):
        with pytest.raises(HandlerError) as err:
            dev.handle(action, params)
        assert err.value.error_code == "host_not_allowed", action
        assert "TWIN_CONTROL_FROM" in str(err.value)
    assert srv.fault == "" and dev._link.held_fault() is None


def test_refused_fault_injection_off(tcp_dev):
    dev, srv = tcp_dev(faults_enabled=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("inject_fault", {"fault": "camera_bias", "max_s": 10})
    assert err.value.error_code == "fault_injection_disabled"
    assert srv.fault == "" and dev._link.held_fault() is None
    time.sleep(0.5)
    assert srv.count("ping") == 0                    # no heartbeat for a fault that never started


def test_refused_spooler_setpoint_while_diameter_loop_runs(tcp_dev):
    dev, srv = tcp_dev()
    srv.flags["camera_feedback_enabled"] = 1
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", {"motor_setpoint_rpm": 20})
    assert err.value.error_code == "blocked_by_diameter_loop"
    assert srv.setpoints["motor_setpoint_rpm"] == 30.0


def test_no_reply_is_a_timeout_error_not_success(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "REQUEST_TIMEOUT_S", 0.4)
    dev, srv = tcp_dev()
    srv.mute.add("set")
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", {"fan_duty_pct": 10})
    assert err.value.error_code == "machine_timeout"
    assert dev.is_connected is True


# ── faults and the heartbeat ──────────────────────────────────────────────────

def test_heartbeat_keeps_the_fault_alive(tcp_dev):
    dev, srv = tcp_dev(heartbeat_s=1.0, hidden_fields="ig")
    dev._link.ping_period_s = 0.3
    out = dev.handle("inject_fault", {"fault": "heater_degraded", "max_s": 60})
    assert out["confirmed_in_telemetry"] is True
    sent = [m for m in srv.received if "fault" in m][-1]
    assert sent["fault"] == "heater_degraded" and sent["max_s"] == 60.0
    time.sleep(2.5)                                  # 2.5 heartbeat windows
    assert srv.fault == "heater_degraded"
    assert srv.count("ping") >= 5
    assert all(m == {"ping": 1} for m in srv.received if "ping" in m)
    held = dev.handle("get_status", {})["fault_held_by_bridge"]
    assert held["name"] == "heater_degraded" and held["heartbeats_sent"] >= 5

    dev.handle("clear_fault", {})
    assert srv.fault == ""
    pings = srv.count("ping")
    time.sleep(0.8)
    assert srv.count("ping") == pings                # heartbeat stops with the fault


def test_without_heartbeat_the_machine_drops_the_fault_and_the_bridge_notices(tcp_dev):
    dev, srv = tcp_dev(heartbeat_s=0.6, hidden_fields="ig")
    dev._link.ping_period_s = 3600.0                 # simulate a bridge that stops pinging
    dev.handle("inject_fault", {"fault": "encoder_missed", "max_s": 60})
    assert wait_until(lambda: srv.fault == "", timeout=3.0)
    assert ("off", "encoder_missed", "no heartbeat from the twin") in srv.fault_log
    assert wait_until(lambda: dev._link.held_fault() is None, timeout=2.0)
    ended = dev.handle("get_status", {})["last_fault_ended"]
    assert ended["name"] == "encoder_missed"
    assert "cleared by the machine" in ended["reason"] and "no heartbeat" in ended["reason"]


def test_operator_unticking_the_box_ends_the_hold(tcp_dev):
    dev, srv = tcp_dev()
    dev.handle("inject_fault", {"fault": "camera_dropout", "max_s": 60})
    srv._set_fault("", "injection turned off")       # what unticking does on the machine
    assert wait_until(lambda: dev._link.held_fault() is None, timeout=2.0)
    assert "injection turned off" in dev._link.last_fault_end()["reason"]
    # and a new fault can be injected afterwards
    assert dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 10})["fault"] == "feed_slip"


def test_machine_caps_and_bridge_bounds_max_s(tcp_dev):
    dev, srv = tcp_dev()
    with pytest.raises(HandlerError):
        dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 3600})
    assert srv.count("fault") == 0
    dev.handle("inject_fault", {"fault": "feed_slip"})
    assert [m for m in srv.received if "fault" in m][-1]["max_s"] == 60.0      # default


# ── reconnect ─────────────────────────────────────────────────────────────────

def test_reconnects_after_a_drop_and_never_reinjects_a_fault(tcp_dev):
    dev, srv = tcp_dev(hidden_fields="ig")
    dev.handle("inject_fault", {"fault": "bearing_wear", "max_s": 120})
    srv.drop_clients()
    assert wait_until(lambda: dev._link.info()["connections_made"] >= 2 and dev.is_connected, timeout=5.0)
    assert wait_until(lambda: dev._link.latest()[0] is not None)
    assert srv.fault == ""                           # the machine cleared it on disconnect
    assert srv.count("fault") == 1                   # not sent again after reconnecting
    status = dev.handle("get_status", {})
    assert status["fault"] is None and status["fault_held_by_bridge"] is None
    assert "link to the machine lost" in status["last_fault_ended"]["reason"]
    assert dev.handle("set_setpoints", {"fan_duty_pct": 20})["applied"] == {"fan_duty_pct": 20}


def test_survives_a_machine_restart_on_the_same_port(tcp_dev, server):
    dev, srv = tcp_dev()
    port = srv.port
    srv.stop()
    assert wait_until(lambda: not dev.is_connected, timeout=3.0)
    with pytest.raises(HandlerError) as err:
        dev.handle("get_status", {})
    assert err.value.error_code == "link_down"
    srv2 = server(port=port, control_enabled=False)
    assert wait_until(lambda: dev.is_connected, timeout=8.0)
    assert wait_until(lambda: dev._link.latest()[0] is not None)
    assert dev.handle("get_status", {})["permissions"]["teleop_enabled"] is False
    assert srv2.count("status") >= 1


def test_connect_is_bounded_and_recovers_when_the_machine_appears(server):
    port = _free_port()
    dev = make_handler(host="127.0.0.1", port=port, connect_timeout_s=0.5)
    try:
        t0 = time.monotonic()
        with pytest.raises(ConnectionError, match="not reachable"):
            dev.connect()
        assert time.monotonic() - t0 < 6.0
        assert dev.is_connected is False
        assert dev.capability_card()["connected"] is False
        server(port=port)                            # the operator starts the GUI later
        assert wait_until(lambda: dev.is_connected, timeout=10.0)
        assert wait_until(lambda: dev._link.latest()[0] is not None)
        assert dev.handle("get_status", {})["status"] == "ok"
    finally:
        dev.disconnect()


def test_stale_stream_is_flagged(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "STALE_AFTER_S", 0.3)
    dev, srv = tcp_dev()
    srv.streaming = False
    time.sleep(0.6)
    status = dev.handle("get_status", {})
    assert status["data_stale"] is True and status["data_age_s"] >= 0.3
    assert any("Do not act" in w for w in status["warnings"])


# ── older GUI: no "stop", no "status" ─────────────────────────────────────────

def test_old_server_permissions_are_reported_unknown_and_probed_once(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "STATUS_TIMEOUT_S", 0.3)
    dev, srv = tcp_dev(supports_status=False, supports_stop=False)
    first = dev.handle("get_status", {})
    assert first["permissions"]["teleop_enabled"] is None
    assert first["permissions"]["source"].startswith("unknown")
    assert "loops_reported_by_machine" not in first
    t0 = time.monotonic()
    dev.handle("get_status", {})
    assert time.monotonic() - t0 < 0.25              # no second 0.3 s probe
    assert srv.count("status") == 1
    assert dev.handle("get_machine_info", {})["machine_answers"]["status"].startswith("no")


def test_old_server_emergency_stop_falls_back_and_says_so(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "STOP_TIMEOUT_S", 0.4)
    dev, srv = tcp_dev(supports_stop=False, supports_status=False)
    dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 60})
    out = dev.handle("emergency_stop", {})
    assert out["status"] == "error" and out["stopped"] is False
    assert out["error_code"] == "stop_not_performed"
    assert "ACTUATORS WERE NOT STOPPED" in out["error"]
    assert out["operator_action_required"] == "press stop at the machine"
    assert out["fallback"]["fault_cleared"] is True and srv.fault == ""
    assert set(out["fallback"]["setpoints_zeroed"]) == {
        "target_temperature_C", "extrusion_motor_rpm", "motor_setpoint_rpm"}
    assert srv.setpoints["target_temperature_C"] == 0 and srv.setpoints["extrusion_motor_rpm"] == 0
    assert srv.setpoints["fan_duty_pct"] == 65
    assert srv.flags["device_started"] == 1          # nothing was actually stopped
    assert dev._link.held_fault() is None
    assert dev.handle("get_machine_info", {})["machine_answers"]["stop"].startswith("no")


def test_old_server_emergency_stop_with_teleop_off_zeroes_nothing(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "STOP_TIMEOUT_S", 0.4)
    dev, srv = tcp_dev(supports_stop=False, supports_status=False, control_enabled=False)
    srv.flags["camera_feedback_enabled"] = 1
    out = dev.handle("emergency_stop", {})
    assert out["stopped"] is False and out["fallback"]["setpoints_zeroed"] == {}
    assert "no setpoint could be zeroed" in out["error"]
    assert all("control is off" in why for why in out["fallback"]["setpoints_not_zeroed"].values())
    assert srv.setpoints["target_temperature_C"] == 100


def test_old_server_fallback_zeroes_what_it_can_when_one_setpoint_is_refused(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "STOP_TIMEOUT_S", 0.4)
    dev, srv = tcp_dev(supports_stop=False, supports_status=False)
    srv.flags["camera_feedback_enabled"] = 1         # spooler setpoint will be refused
    out = dev.handle("emergency_stop", {})
    assert set(out["fallback"]["setpoints_zeroed"]) == {"target_temperature_C", "extrusion_motor_rpm"}
    assert "diameter loop" in out["fallback"]["setpoints_not_zeroed"]["motor_setpoint_rpm"]


def test_new_server_stop_works_with_teleop_off(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False)
    out = dev.handle("emergency_stop", {})
    assert out["stopped"] is True and out["confirmed_in_telemetry"] is True
    assert [m for m in srv.received if "stop" in m][-1]["stop"] is True
    assert all(v == 0 for v in srv.flags.values())

