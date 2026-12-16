"""The handler against the built-in mock (host = "mock")."""

from __future__ import annotations

import json
import time

import pytest

from orion_bridge.card_schema import assert_valid_card, envelope_digest
from orion_bridge.handlers.base import HandlerError
from orion_bridge.handlers.registry import get_handler_class

import orion_bridge_fred3.handler as handler_module
from orion_bridge_fred3 import protocol
from orion_bridge_fred3.handler import CARD, READ_ONLY_ACTIONS, Fred3Handler

from conftest import make_handler, wait_until


# ── card / contract ───────────────────────────────────────────────────────────

def test_registered_under_fred3():
    assert get_handler_class("fred3") is Fred3Handler
    assert Fred3Handler.device_type == "fred3"


def test_card_is_valid_before_connect_and_declares_read_only():
    handler = make_handler(host="mock")
    card = handler.capability_card()                 # must not raise while disconnected
    wire = assert_valid_card(card, source="fred3", expect_device_type="fred3")
    assert wire["connected"] is False
    assert wire["read_only_actions"] == list(READ_ONLY_ACTIONS)
    assert set(wire["read_only_actions"]) <= set(wire["actions"])
    for action in ("set_setpoints", "inject_fault", "clear_fault", "emergency_stop", "set_phase"):
        assert action not in wire["read_only_actions"]
    assert set(wire["action_schemas"]["set_setpoints"]) == set(protocol.SETPOINTS)
    assert wire["notes_for_agent"] and wire["description"]


def test_card_restrictions_carry_the_gui_spin_box_ranges():
    card = CARD.build()
    ranges = {r["param"]: (r["min"], r["max"]) for r in card["restrictions"]
              if r["type"] == "range" and r.get("action") == "set_setpoints"}
    assert ranges == {
        "target_temperature_C": (0.0, 130.0),     # Temp_SpinBox.setMaximum(130)
        "extrusion_motor_rpm": (0.0, 10.0),       # Extruder_DoubleSpinBox.setMaximum(10)
        "motor_setpoint_rpm": (0.0, 60.0),        # Spooler_DoubleSpinBox.setMaximum(60)
        "fan_duty_pct": (0.0, 100.0),             # Fans_SpinBox.setMaximum(100)
        "target_diameter_mm": (0.0, 10.0),        # Diameter_DoubleSpinBox.setMaximum(10)
    }


def test_card_envelope_is_stable_across_connection_state(mock_dev):
    handler = make_handler(host="mock")
    before = envelope_digest(handler.capability_card())
    live = mock_dev()
    assert envelope_digest(live.capability_card()) == envelope_digest(live.capability_card())
    assert live.capability_card()["connected"] is True
    assert envelope_digest(handler.capability_card()) == before


def test_conformance_battery_has_no_failures(mock_dev):
    conformance = pytest.importorskip("orion_bridge.conformance")
    report = conformance.run_conformance(mock_dev(), "fred3", max_level=2, allow_actuation=True)
    failures = report.failures() if callable(report.failures) else report.failures
    assert not failures, failures
    assert report.level >= 1


def test_config_schema_and_required_host():
    schema = Fred3Handler.config_schema()
    assert schema["host"]["required"] is True
    assert schema["port"]["default"] == 5555
    with pytest.raises(ValueError, match="host"):
        Fred3Handler.from_device_config({"type": "fred3", "id": "x"})


def test_unknown_action_raises(mock_dev):
    with pytest.raises(ValueError, match="unknown action"):
        mock_dev().handle("open_the_pod_bay_doors", {})


def test_movement_classification():
    handler = make_handler(host="mock")
    assert handler.is_movement_action("set_setpoints")
    assert handler.is_movement_action("emergency_stop")
    assert not handler.is_movement_action("get_status")
    assert not handler.is_movement_action("nonsense")


def test_disconnect_is_idempotent_and_handle_needs_a_link(mock_dev):
    dev = mock_dev()
    dev.disconnect()
    dev.disconnect()
    assert dev.is_connected is False
    with pytest.raises(HandlerError) as err:
        dev.handle("get_status", {})
    assert err.value.error_code == "link_down"


# ── observe ───────────────────────────────────────────────────────────────────

def test_get_status_is_condensed_with_units_and_permissions(mock_dev):
    status = mock_dev(hidden_fields="ig").handle("get_status", {})
    assert status["status"] == "ok" and status["mock"] is True
    assert status["data_stale"] is False and status["data_age_s"] < 1.0
    for key in ("temperature_C", "temperature_setpoint_C", "spooler_rpm", "extruder_rpm",
                "fan_duty_pct", "heater_duty_pct", "diameter_setpoint_mm"):
        assert isinstance(status[key], float), key
    assert status["temperature_setpoint_C"] == 100.0
    assert status["loops_running"]["temperature_closed_loop"] is True
    assert status["fault"] is None
    assert status["permissions"]["teleop_enabled"] is True
    assert status["permissions"]["fault_injection_enabled"] is True
    json.dumps(status)                               # must cross the wire


def test_get_history_is_bounded_and_downsampled(mock_dev):
    dev = mock_dev(hidden_fields="ig")
    assert wait_until(lambda: len(dev._link.history(60)) >= 15)
    hist = dev.handle("get_history", {"seconds": 60, "max_points": 5,
                                      "fields": ["temperature_C", "temperature_true_C", "fault"]})
    assert hist["points"] == 5 and hist["rows_available"] >= 15
    assert len(hist["seconds_ago"]) == 5
    assert hist["seconds_ago"] == sorted(hist["seconds_ago"], reverse=True)     # oldest first
    assert hist["seconds_ago"][-1] < 0.5                                        # newest kept
    assert set(hist["series"]) == {"temperature_C", "temperature_true_C", "fault"}
    assert all(len(v) == 5 for v in hist["series"].values())
    assert all(isinstance(v, float) for v in hist["series"]["temperature_true_C"])


def test_get_history_rejects_out_of_bounds_and_flags_unknown_fields(mock_dev):
    dev = mock_dev()
    with pytest.raises(HandlerError) as err:
        dev.handle("get_history", {"max_points": 5000})
    assert err.value.error_code == "out_of_range"
    with pytest.raises(HandlerError):
        dev.handle("get_history", {"seconds": 99999})
    with pytest.raises(HandlerError):
        dev.handle("get_history", {"fields": ["f%d" % i for i in range(17)]})
    hist = dev.handle("get_history", {"seconds": 5, "fields": ["no_such_column"]})
    assert hist["unknown_fields"] == ["no_such_column"]


def test_get_machine_info(mock_dev):
    dev = mock_dev()
    info = dev.handle("get_machine_info", {})
    assert info["machine_meta"]["machine"] == "edu_fred_3.0"
    assert "columns" not in info["machine_meta"] and info["machine_meta"]["column_count"] > 10
    assert info["link"]["connected"] is True and info["link"]["mock"] is True
    assert "columns" in dev.handle("get_machine_info", {"include_columns": True})["machine_meta"]


def test_telemetry_is_small_and_rate_limited(mock_dev):
    dev = mock_dev()
    first = dev.get_telemetry()
    assert first is not None and "temperature_C" in first and len(first) <= 12
    assert "error_code" not in first and "warn_code" not in first
    assert dev.get_telemetry() is None               # second call inside the same second


# ── setpoints ─────────────────────────────────────────────────────────────────

def test_set_setpoints_partial_returns_what_the_machine_applied(mock_dev):
    dev = mock_dev()
    out = dev.handle("set_setpoints", {"target_temperature_C": 90.4, "extrusion_motor_rpm": 0.333})
    assert out["applied"] == {"target_temperature_C": 90, "extrusion_motor_rpm": 0.33}
    assert out["machine_adjusted"]["target_temperature_C"] == {"requested": 90.4, "applied": 90}
    assert dev._mock.setpoints["target_temperature_C"] == 90.0
    assert dev._mock.setpoints["fan_duty_pct"] == 65.0               # untouched
    exact = dev.handle("set_setpoints", {"fan_duty_pct": 40})
    assert exact["applied"] == {"fan_duty_pct": 40} and "machine_adjusted" not in exact
    assert wait_until(lambda: dev.handle("get_status", {})["temperature_setpoint_C"] == 90.0)


@pytest.mark.parametrize("params", [
    {"target_temperature_C": 131},
    {"target_temperature_C": -1},
    {"extrusion_motor_rpm": 10.01},
    {"motor_setpoint_rpm": 61},
    {"fan_duty_pct": 101},
    {"target_diameter_mm": 10.5},
    {"fan_duty_pct": 50, "target_temperature_C": 400},      # one bad value rejects the whole request
])
def test_out_of_range_is_rejected_not_clamped(mock_dev, params):
    dev = mock_dev()
    before = dict(dev._mock.setpoints)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", params)
    assert err.value.error_code == "out_of_range"
    assert "nothing was sent" in str(err.value)
    time.sleep(0.15)
    assert dev._mock.setpoints == before


@pytest.mark.parametrize("params", [
    {},
    {"temperature_kp": 1.0},
    {"target_temperature_C": "hot"},
    {"target_temperature_C": True},
    {"target_temperature_C": float("nan")},
])
def test_invalid_setpoint_params(mock_dev, params):
    with pytest.raises(HandlerError) as err:
        mock_dev().handle("set_setpoints", params)
    assert err.value.error_code == "invalid_params"


def test_teleop_off_is_an_error_with_the_machines_reason(mock_dev):
    dev = mock_dev(mock_control_enabled=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", {"target_temperature_C": 80})
    assert err.value.error_code == "teleop_disabled"
    assert "control is off" in str(err.value)
    assert dev._mock.setpoints["target_temperature_C"] == 100.0
    assert dev.handle("get_status", {})["permissions"]["teleop_enabled"] is False


def test_warning_when_the_loop_is_not_running(mock_dev):
    dev = mock_dev()
    dev._mock.loops["temperature_closed_loop"] = False
    assert wait_until(lambda: dev.handle("get_status", {})["loops_running"]["temperature_closed_loop"] is False)
    out = dev.handle("set_setpoints", {"target_temperature_C": 80})
    assert out["applied"] == {"target_temperature_C": 80}
    assert any("not running" in w for w in out["warnings"])


# ── wait_for_temperature ──────────────────────────────────────────────────────

def test_wait_for_temperature_reached(mock_dev):
    dev = mock_dev()
    dev.handle("set_setpoints", {"target_temperature_C": 60})
    out = dev.handle("wait_for_temperature", {"timeout_s": 20, "tolerance_C": 3, "hold_s": 0.3})
    assert out["reached"] is True and out["target_C"] == 60.0
    assert abs(out["temperature_C"] - 60.0) <= 3


def test_wait_for_temperature_timeout_is_a_result_not_an_error(mock_dev):
    dev = mock_dev(mock_time_scale=0.01)             # the plant barely moves
    t0 = time.monotonic()
    out = dev.handle("wait_for_temperature", {"target_C": 120, "timeout_s": 1})
    assert out["status"] == "ok" and out["reached"] is False and out["reason"] == "timeout"
    assert 0.9 <= time.monotonic() - t0 < 3.0
    with pytest.raises(HandlerError):
        dev.handle("wait_for_temperature", {"timeout_s": 301})
    with pytest.raises(HandlerError):
        dev.handle("wait_for_temperature", {"target_C": 200})


# ── phase ─────────────────────────────────────────────────────────────────────

def test_set_phase(mock_dev):
    dev = mock_dev()
    out = dev.handle("set_phase", {"phase": "extrusion_ok", "note": "steady, no breaks"})
    assert out == {"status": "ok", "phase": "extrusion_ok", "note": "steady; no breaks"}
    assert wait_until(lambda: dev.handle("get_status", {})["phase"] == "extrusion_ok")
    with pytest.raises(HandlerError) as err:
        dev.handle("set_phase", {"phase": "melting"})
    assert err.value.error_code == "invalid_params"


# ── faults ────────────────────────────────────────────────────────────────────

def test_list_faults_matches_the_machine_catalog(mock_dev):
    out = mock_dev(hidden_fields="ig").handle("list_faults", {})
    assert [f["name"] for f in out["faults"]] == [
        "heater_degraded", "thermistor_drift", "feed_slip", "bearing_wear", "encoder_missed",
        "fan_degraded", "camera_bias", "camera_dropout",
        "spool_friction", "encoder_fault", "supply_sag", "heater_power_loss", "feed_surging", "feeder_slip",
        "camera_degraded", "camera_wobble", "fan_failure"]
    assert out["rules"]["max_s"] == 300.0 and out["rules"]["one_at_a_time"] is True
    assert out["active_on_machine"] is None


def test_inject_one_fault_at_a_time_then_clear(mock_dev):
    dev = mock_dev(hidden_fields="ig")
    out = dev.handle("inject_fault", {"fault": "thermistor_drift", "max_s": 30})
    assert out["fault"] == "thermistor_drift" and out["confirmed_in_telemetry"] is True
    status = dev.handle("get_status", {})
    assert status["fault"] == "thermistor_drift"
    assert status["fault_held_by_bridge"]["name"] == "thermistor_drift"
    with pytest.raises(HandlerError) as err:
        dev.handle("inject_fault", {"fault": "feed_slip"})
    assert err.value.error_code == "fault_already_active"
    assert dev._mock.fault == "thermistor_drift"
    cleared = dev.handle("clear_fault", {})
    assert cleared["cleared"] == "thermistor_drift" and cleared["confirmed_in_telemetry"] is True
    status = dev.handle("get_status", {})
    assert status["fault"] is None and status["fault_held_by_bridge"] is None
    assert status["last_fault_ended"]["reason"] == "cleared by clear_fault"
    assert dev.handle("clear_fault", {})["was_active"] is False       # harmless when idle


def test_fault_params_are_validated(mock_dev):
    dev = mock_dev()
    for params in ({"fault": "nozzle_clog"}, {}, {"fault": 3}):
        with pytest.raises(HandlerError) as err:
            dev.handle("inject_fault", params)
        assert err.value.error_code == "invalid_params"
    for max_s in (301, 1, -5):
        with pytest.raises(HandlerError) as err:
            dev.handle("inject_fault", {"fault": "feed_slip", "max_s": max_s})
        assert err.value.error_code == "out_of_range"
    assert dev._mock.fault == ""


def test_fault_injection_off_is_an_error(mock_dev):
    dev = mock_dev(mock_faults_enabled=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("inject_fault", {"fault": "feed_slip"})
    assert err.value.error_code == "fault_injection_disabled"
    assert "fault injection is off" in str(err.value)
    assert dev.handle("get_status", {})["fault_held_by_bridge"] is None


def test_fault_expires_after_max_s(mock_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "FAULT_MIN_S", 0.5)
    dev = mock_dev(hidden_fields="ig")
    dev.handle("inject_fault", {"fault": "fan_degraded", "max_s": 1.0})
    assert dev._mock.fault == "fan_degraded"
    assert wait_until(lambda: dev._mock.fault == "", timeout=3.0)
    assert wait_until(lambda: dev._link.held_fault() is None, timeout=2.0)
    assert wait_until(lambda: dev.handle("get_status", {})["fault"] is None)   # next 10 Hz row
    assert dev.handle("get_status", {})["last_fault_ended"]["name"] == "fan_degraded"


def test_disconnect_clears_a_held_fault(mock_dev):
    dev = mock_dev()
    mock = dev._mock
    dev.handle("inject_fault", {"fault": "bearing_wear", "max_s": 60})
    dev._mock = None                                 # keep the mock alive past disconnect()
    try:
        dev.disconnect()
        assert wait_until(lambda: mock.fault == "", timeout=2.0)
    finally:
        mock.stop()


# ── emergency stop ────────────────────────────────────────────────────────────

def test_emergency_stop_on_a_machine_that_supports_it(mock_dev):
    dev = mock_dev(mock_control_enabled=False)       # allowed even with teleop off
    dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 60})
    out = dev.handle("emergency_stop", {})
    assert out["status"] == "ok" and out["stopped"] is True
    assert out["confirmed_in_telemetry"] is True
    assert not any(out["loops_running"].values())
    assert dev._mock.stops == 1 and dev._mock.fault == ""
    assert dev._link.held_fault() is None


def test_emergency_stop_fallback_on_an_old_machine_says_not_stopped(mock_dev):
    dev = mock_dev(mock_legacy_server=True)
    out = dev.handle("emergency_stop", {})
    assert out["status"] == "error" and out["stopped"] is False
    assert out["error_code"] == "stop_not_performed"
    assert "NOT STOPPED" in out["error"] and "press stop" in out["error"]
    assert out["fallback"]["setpoints_zeroed"] == {
        "target_temperature_C": 0, "extrusion_motor_rpm": 0.0, "motor_setpoint_rpm": 0.0}
    assert dev._mock.stops == 0
    assert dev._mock.loops["temperature_closed_loop"] is True        # loops really still run
    assert dev._mock.setpoints["fan_duty_pct"] == 65.0               # fan deliberately untouched


# ── through the bridge dispatcher ─────────────────────────────────────────────

def test_dispatcher_turns_refusals_into_error_responses(mock_dev):
    from orion_bridge.dispatcher import BridgeDispatcher

    dev = mock_dev(mock_control_enabled=False)
    dispatcher = BridgeDispatcher()
    dispatcher.register("fred3-test", dev)

    def call(action, params=None):
        return dispatcher.dispatch({"id": "1", "device_type": "fred3", "device_id": "fred3-test",
                                    "action": action, "params": params or {}})

    ok = call("get_status")
    assert ok["status"] == "ok" and ok["data"]["temperature_C"] is not None
    refused = call("set_setpoints", {"target_temperature_C": 80})
    assert refused["status"] == "error" and refused["error_code"] == "teleop_disabled"
    assert "fault_type" not in refused               # a refusal is not a machine fault
    bad = call("set_setpoints", {"target_temperature_C": 500})
    assert bad["status"] == "error" and bad["error_code"] == "out_of_range"
    assert call("no_such_action")["status"] == "error"
