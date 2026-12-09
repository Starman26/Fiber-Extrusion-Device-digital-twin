"""0.3.0: pressing play and stop from the bridge (start_loops / stop_loops).

What they promise:
  * four loops only (closed-loop temperature, closed-loop spooler, extruder, fans), all or nothing;
  * starting needs the teleop permission; stopping never does;
  * the extruder does not start through a cold nozzle;
  * a loop the operator runs in open loop is refused, not switched;
  * what was started remotely stops by itself when its time runs out, and the fans keep running.
"""

from __future__ import annotations

import time

import pytest

from orion_bridge.handlers.base import HandlerError

import orion_bridge_fred3.handler as handler_module
from orion_bridge_fred3 import protocol
from conftest import wait_until

ALL_OFF = dict(device_started=0, dc_motor_close_loop_enabled=0, extruder_active=0, fans_active=0)


def _code(excinfo):
    return excinfo.value.error_code


def _stopped(srv):
    srv.flags.update(ALL_OFF)
    return srv


def _loops_sent(srv):
    return [m for m in srv.received if "loops" in m]


def test_a_whole_start_sequence_and_what_get_status_says(tcp_dev):
    dev, srv = tcp_dev()
    _stopped(srv)
    srv.setpoints["target_temperature_C"] = 95
    assert wait_until(lambda: not dev.handle("get_status", {})["loops_running"]["fans"])

    out = dev.handle("start_loops", {"loops": ["fans", "temperature"], "max_s": 600})
    assert out["started"] == ["fans", "temperature"] and out["already_running"] == []
    assert out["confirmed_in_telemetry"] is True
    assert out["loops_running"]["temperature_closed_loop"] is True and out["loops_running"]["fans"] is True
    assert out["loops_running"]["extruder"] is False
    assert 590 <= out["remote_stop_in_s"] <= 600 and out["loops_started_remotely"] == ["fans", "temperature"]
    assert _loops_sent(srv)[-1] == {"loops": {"fans": True, "temperature": True}, "max_s": 600.0,
                                    "id": _loops_sent(srv)[-1]["id"]}

    with pytest.raises(HandlerError) as err:                 # 25 C against a 95 C setpoint
        dev.handle("start_loops", {"loops": ["spooler", "extruder"]})
    assert _code(err) == "nozzle_cold" and "wait_for_temperature" in str(err.value)
    assert srv.flags["dc_motor_close_loop_enabled"] == 0     # all or nothing: the spooler did not start either

    srv.values["temperature_filtered_C"] = 90.0              # within 10 C of the setpoint
    out = dev.handle("start_loops", {"loops": ["spooler", "extruder"]})
    assert out["started"] == ["spooler", "extruder"]
    status = dev.handle("get_status", {})
    assert status["permissions"]["can_start_loops_remotely"] is True
    assert status["permissions"]["loops_started_remotely"] == ["extruder", "fans", "spooler", "temperature"]
    assert status["permissions"]["remote_stop_in_s"] > 1700   # the second start renewed the time, at the default

    again = dev.handle("start_loops", {"loops": ["fans"]})
    assert again["started"] == [] and again["already_running"] == ["fans"]


def test_stop_loops_defaults_to_everything_but_the_fans_and_needs_no_permission(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False)
    out = dev.handle("stop_loops", {})
    assert out["stopped"] == ["extruder", "spooler", "temperature"] and out["confirmed_in_telemetry"] is True
    assert srv.flags["fans_active"] == 1 and srv.flags["device_started"] == 0
    assert _loops_sent(srv)[-1]["loops"] == {"extruder": False, "spooler": False, "temperature": False}
    assert "max_s" not in _loops_sent(srv)[-1]
    out = dev.handle("stop_loops", {"loops": ["fans", "extruder"]})
    assert out["stopped"] == ["fans"] and out["already_stopped"] == ["extruder"]


def test_starting_needs_the_teleop_permission(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False)
    _stopped(srv)
    with pytest.raises(HandlerError) as err:
        dev.handle("start_loops", {"loops": ["fans"]})
    assert _code(err) == "teleop_disabled" and srv.flags["fans_active"] == 0
    dev.handle("set_permissions", {"teleop": True})
    assert dev.handle("start_loops", {"loops": ["fans"]})["started"] == ["fans"]


def test_extruder_needs_the_temperature_loop_running_not_just_a_hot_nozzle(tcp_dev):
    dev, srv = tcp_dev()
    _stopped(srv)
    srv.values["temperature_filtered_C"] = 120.0
    with pytest.raises(HandlerError) as err:
        dev.handle("start_loops", {"loops": ["extruder"]})
    assert _code(err) == "nozzle_cold" and "closed-loop temperature is not running" in str(err.value)
    # starting both in one request is still refused: the loop was not running when asked
    with pytest.raises(HandlerError):
        dev.handle("start_loops", {"loops": ["temperature", "extruder"]})
    assert srv.flags["device_started"] == 0 and srv.flags["extruder_active"] == 0


@pytest.mark.parametrize("flag,loop,needle", [
    ("heater_open_loop_enabled", "temperature", "open loop"),
    ("dc_motor_open_loop_enabled", "spooler", "open loop"),
    ("camera_feedback_enabled", "spooler", "owns the spooler"),
])
def test_what_the_operator_runs_in_another_mode_is_refused_not_switched(tcp_dev, flag, loop, needle):
    dev, srv = tcp_dev()
    _stopped(srv)
    srv.flags[flag] = 1
    with pytest.raises(HandlerError) as err:
        dev.handle("start_loops", {"loops": [loop]})
    assert _code(err) == "operator_mode_conflict" and needle in str(err.value)
    assert srv.flags[flag] == 1 and srv.flags[{"temperature": "device_started",
                                               "spooler": "dc_motor_close_loop_enabled"}[loop]] == 0


def test_machine_not_ready_local_only_and_older_program(tcp_dev, monkeypatch):
    dev, srv = tcp_dev()
    _stopped(srv)
    srv.system_ready = False
    with pytest.raises(HandlerError) as err:
        dev.handle("start_loops", {"loops": ["fans"]})
    assert _code(err) == "machine_not_ready" and srv.flags["fans_active"] == 0

    dev2, srv2 = tcp_dev(remote_loops=False)
    with pytest.raises(HandlerError) as err:
        dev2.handle("start_loops", {"loops": ["fans"]})
    assert _code(err) == "remote_loops_disabled"
    assert dev2.handle("get_status", {})["permissions"]["can_start_loops_remotely"] is False

    monkeypatch.setattr(handler_module, "REQUEST_TIMEOUT_S", 0.3)
    dev3, _ = tcp_dev(supports_loops=False)
    with pytest.raises(HandlerError) as err:
        dev3.handle("stop_loops", {})
    assert _code(err) == "unsupported_by_machine"
    assert "can_start_loops_remotely" not in dev3.handle("get_status", {})["permissions"]


@pytest.mark.parametrize("action,params", [
    ("start_loops", {}), ("start_loops", {"loops": []}), ("start_loops", {"loops": ["heater_pwm"]}),
    ("start_loops", {"loops": ["diameter"]}), ("start_loops", {"loops": "all"}),
    ("start_loops", {"loops": ["fans"], "max_s": 5}), ("start_loops", {"loops": ["fans"], "max_s": 99999}),
    ("stop_loops", {"loops": ["everything"]}), ("stop_loops", {"loops": 3}),
])
def test_bad_parameters_send_nothing(tcp_dev, action, params):
    dev, srv = tcp_dev()
    with pytest.raises(HandlerError) as err:
        dev.handle(action, params)
    assert _code(err) in ("invalid_params", "out_of_range") and _loops_sent(srv) == []


def test_a_single_name_is_accepted_and_duplicates_collapse(tcp_dev):
    dev, srv = tcp_dev()
    _stopped(srv)
    dev.handle("start_loops", {"loops": "fans"})
    dev.handle("start_loops", {"loops": ["fans", "fans"]})
    assert [m["loops"] for m in _loops_sent(srv)] == [{"fans": True}, {"fans": True}]


def test_emergency_stop_still_stops_everything(tcp_dev):
    dev, srv = tcp_dev()
    dev.handle("start_loops", {"loops": ["fans", "temperature"]})
    out = dev.handle("emergency_stop", {})
    assert out["stopped"] is True and all(v is False for v in out["loops_running"].values())


def test_stopping_the_heat_or_the_feed_ends_a_fault_scenario(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "FAULT_MIN_S", 0.2)
    dev, srv = tcp_dev()
    dev.handle("start_fault_scenario", {"fault": "feed_slip", "baseline_s": 0, "fault_s": 20, "recovery_s": 0})
    assert wait_until(lambda: srv.fault == "feed_slip")
    dev.handle("stop_loops", {"loops": ["extruder"]})
    assert wait_until(lambda: srv.fault == "")
    assert dev.handle("fault_scenario_status", {})["state"] == "aborted"


# ── the built-in mock: a plant that actually warms up ─────────────────────────

def test_mock_runs_a_process_from_cold_and_the_dead_man_stops_it(mock_dev, monkeypatch):
    monkeypatch.setattr(protocol, "REMOTE_LOOPS_MIN_S", 0.5)
    dev = mock_dev()
    dev.handle("emergency_stop", {})                          # the mock starts with everything running
    assert wait_until(lambda: not any(dev.handle("get_status", {})["loops_running"].values()))
    dev._mock.T = dev._mock.T_filtered = 25.0

    with pytest.raises(HandlerError) as err:
        dev.handle("start_loops", {"loops": ["extruder"]})
    assert _code(err) == "nozzle_cold"

    dev.handle("set_setpoints", {"target_temperature_C": 95})
    dev.handle("start_loops", {"loops": ["fans", "temperature"], "max_s": 600})
    reached = dev.handle("wait_for_temperature", {"target_C": 95, "tolerance_C": 5, "timeout_s": 60})
    assert reached["reached"] is True
    out = dev.handle("start_loops", {"loops": ["spooler", "extruder"], "max_s": 1.0})
    assert out["started"] == ["spooler", "extruder"]

    # nobody asks again: after max_s the heat and the motors stop, the fans do not
    assert wait_until(lambda: not dev.handle("get_status", {})["loops_running"]["temperature_closed_loop"],
                      timeout=6.0)
    running = dev.handle("get_status", {})["loops_running"]
    assert running["extruder"] is False and running["spooler_closed_loop"] is False and running["fans"] is True
    assert dev.handle("get_status", {})["permissions"]["loops_started_remotely"] == []


def test_the_card_declares_play_and_stop(mock_dev):
    card = mock_dev().capability_card()
    assert "start_loops" in card["actions"] and "stop_loops" in card["actions"]
    assert "start_loops" not in card["read_only_actions"] and "stop_loops" not in card["read_only_actions"]
    notes = " ".join(str(n) for n in card["notes_for_agent"])
    assert "nozzle_cold" in notes and "remote_stop_in_s" in notes
    assert "You cannot start loops" not in card["description"]
