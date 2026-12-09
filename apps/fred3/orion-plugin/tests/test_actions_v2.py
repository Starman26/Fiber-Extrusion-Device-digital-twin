"""0.2.0: remote permissions, fault scenarios and starting the machine's program.

What they promise:
  * set_permissions switches the two buttons, and a person at the machine wins:
    a button switched off by hand cannot be switched on from here;
  * a fault scenario runs baseline / fault / recovery by itself, leaves the
    permission and the machine as it found them, and always clears the fault;
  * launch_gui runs the configured command and nothing else, and the device
    stays usable while the program is closed so that it can be asked for.
"""

from __future__ import annotations

import os
import socket
import sys
import time

import pytest

from orion_bridge.handlers.base import HandlerError

import orion_bridge_fred3.handler as handler_module
from orion_bridge_fred3 import launcher as launcher_module
from orion_bridge_fred3.scenario import changes, summarize
from conftest import make_handler, wait_until

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE_GUI = os.path.join(HERE, "fake_gui.py")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _code(excinfo):
    return excinfo.value.error_code


# ── set_permissions ───────────────────────────────────────────────────────────

def test_set_permissions_switches_both_buttons_and_status_reports_it(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False, faults_enabled=False)
    out = dev.handle("set_permissions", {"teleop": True, "fault_injection": True})
    assert (out["teleop_enabled"], out["fault_injection_enabled"]) == (True, True)
    assert srv.control_enabled and srv.faults_enabled
    assert [m["permit"] for m in srv.received if "permit" in m] == [{"control": True, "faults": True}]
    permissions = dev.handle("get_status", {})["permissions"]
    assert permissions["teleop_enabled"] is True and permissions["can_be_set_remotely"] is True
    assert permissions["operator_locked"] == []
    # and what needed the permission now works
    assert dev.handle("set_setpoints", {"fan_duty_pct": 40})["applied"] == {"fan_duty_pct": 40}

    out = dev.handle("set_permissions", {"teleop": False})
    assert out["teleop_enabled"] is False and out["fault_injection_enabled"] is True


def test_a_button_switched_off_at_the_machine_cannot_be_switched_on_from_here(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False, faults_enabled=False)
    srv.operator_locked.add("faults")                     # the operator pressed it OFF
    with pytest.raises(HandlerError) as err:
        dev.handle("set_permissions", {"teleop": True, "fault_injection": True})
    assert _code(err) == "operator_locked" and "Do not retry" in str(err.value)
    assert srv.control_enabled is False and srv.faults_enabled is False     # all or nothing
    assert dev.handle("get_status", {})["permissions"]["operator_locked"] == ["fault_injection"]
    # switching OFF is always allowed, and the unlocked button still works
    assert dev.handle("set_permissions", {"teleop": True})["teleop_enabled"] is True
    assert dev.handle("set_permissions", {"fault_injection": False})["fault_injection_enabled"] is False


def test_machine_set_up_for_local_buttons_only_refuses(tcp_dev):
    dev, srv = tcp_dev(control_enabled=False, remote_permit=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_permissions", {"teleop": True})
    assert _code(err) == "remote_permit_disabled" and srv.control_enabled is False
    assert dev.handle("get_status", {})["permissions"]["can_be_set_remotely"] is False


def test_older_program_and_host_not_allowed(tcp_dev, monkeypatch):
    monkeypatch.setattr(handler_module, "REQUEST_TIMEOUT_S", 0.3)
    dev, _ = tcp_dev(control_enabled=False, supports_permit=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_permissions", {"teleop": True})
    assert _code(err) == "unsupported_by_machine"
    assert "can_be_set_remotely" not in dev.handle("get_status", {})["permissions"]

    dev2, srv2 = tcp_dev(control_enabled=False, host_allowed=False)
    with pytest.raises(HandlerError) as err:
        dev2.handle("set_permissions", {"teleop": True})
    assert _code(err) == "host_not_allowed" and srv2.control_enabled is False


@pytest.mark.parametrize("params", [{}, {"teleop": "yes"}, {"fault_injection": 1}, {"teleop": True, "heater": True}])
def test_set_permissions_rejects_bad_parameters_and_sends_nothing(tcp_dev, params):
    dev, srv = tcp_dev(control_enabled=False)
    with pytest.raises(HandlerError) as err:
        dev.handle("set_permissions", params)
    assert _code(err) == "invalid_params"
    assert not [m for m in srv.received if "permit" in m]


def test_switching_fault_injection_off_ends_the_fault(tcp_dev):
    dev, srv = tcp_dev()
    dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 30})
    assert srv.fault == "feed_slip"
    dev.handle("set_permissions", {"fault_injection": False})
    assert wait_until(lambda: srv.fault == "") and dev._link.held_fault() is None


# ── fault scenario ────────────────────────────────────────────────────────────

@pytest.fixture
def quick(monkeypatch):
    """Scenario steps of a fraction of a second instead of the 5 s minimum."""
    monkeypatch.setattr(handler_module, "FAULT_MIN_S", 0.2)


def _finished(dev, timeout=8.0):
    assert wait_until(lambda: dev.handle("fault_scenario_status", {})["state"]
                      not in ("starting", "running"), timeout=timeout)
    return dev.handle("fault_scenario_status", {})


def test_scenario_runs_the_three_steps_and_leaves_everything_as_it_was(tcp_dev, quick):
    dev, srv = tcp_dev(faults_enabled=False, hidden_fields="ig")
    assert dev.handle("fault_scenario_status", {})["state"] == "none"
    srv.values["temperature_filtered_C"] = 95.0
    assert wait_until(lambda: dev._link.latest()[0]["temperature_filtered_C"] == 95.0)
    time.sleep(0.15)                                      # the last 25 C row is behind us
    started = dev.handle("start_fault_scenario",
                         {"fault": "heater_degraded", "baseline_s": 0.5, "fault_s": 0.8, "recovery_s": 0.5})
    assert started["started"] is True and started["total_s"] == pytest.approx(1.8)

    assert wait_until(lambda: srv.fault == "heater_degraded")
    running = dev.handle("fault_scenario_status", {})
    assert running["state"] == "running" and running["step"] == "fault" and running["remaining_s"] > 0
    assert dev.handle("get_status", {})["fault_scenario"]["fault"] == "heater_degraded"
    srv.values["temperature_filtered_C"] = 85.0           # what the fault does to the machine
    assert wait_until(lambda: srv.fault == "", timeout=4.0)
    srv.values["temperature_filtered_C"] = 95.0

    done = _finished(dev)
    assert done["state"] == "done" and done["notes"] == []
    assert done["prepared"] == {"fault_injection": "switched on for this run"}
    assert set(done["windows"]) == {"baseline", "fault", "recovery"}
    assert all(done["windows"][w]["samples"] >= 3 for w in done["windows"])
    assert done["windows"]["baseline"]["temperature_C"]["mean"] == pytest.approx(95.0)
    assert done["result"]["fault_vs_baseline"]["temperature_C"]["delta"] < -1.0
    assert abs(done["result"]["recovery_vs_baseline"]["temperature_C"]["delta"]) < 3.0
    # as found: no fault, the permission back off, no heartbeat left running
    assert srv.fault == "" and srv.faults_enabled is False and dev._link.held_fault() is None
    assert [m["permit"] for m in srv.received if "permit" in m] == [{"faults": True}, {"faults": False}]


def test_scenario_leaves_a_permission_that_was_already_on(tcp_dev, quick):
    dev, srv = tcp_dev(faults_enabled=True)
    dev.handle("start_fault_scenario", {"fault": "feed_slip", "baseline_s": 0, "fault_s": 0.4, "recovery_s": 0})
    done = _finished(dev)
    assert done["state"] == "done" and done["prepared"] == {"fault_injection": "left as it was"}
    assert srv.faults_enabled is True and not [m for m in srv.received if "permit" in m]
    assert set(done["windows"]) == {"fault"} and done["result"] == {}


def test_scenario_without_permission_fails_when_told_not_to_enable_it(tcp_dev, quick):
    dev, srv = tcp_dev(faults_enabled=False)
    dev.handle("start_fault_scenario", {"fault": "feed_slip", "baseline_s": 0, "fault_s": 0.4,
                                        "recovery_s": 0, "enable_permission": False})
    done = _finished(dev)
    assert done["state"] == "failed" and done["error"]["error_code"] == "fault_injection_disabled"
    assert srv.fault == "" and srv.faults_enabled is False


@pytest.mark.parametrize("ender", ["stop_fault_scenario", "clear_fault", "emergency_stop"])
def test_scenario_is_ended_by_the_three_stop_actions_and_the_fault_is_cleared(tcp_dev, quick, ender):
    dev, srv = tcp_dev()
    dev.handle("start_fault_scenario", {"fault": "fan_degraded", "baseline_s": 0, "fault_s": 20, "recovery_s": 5})
    assert wait_until(lambda: srv.fault == "fan_degraded")
    out = dev.handle(ender, {})
    assert out["status"] == "ok"
    assert wait_until(lambda: srv.fault == "")
    done = _finished(dev, timeout=4.0)
    assert done["state"] == "aborted" and ender.split("_")[0] in done["abort_reason"]
    assert dev._link.held_fault() is None
    assert dev.handle("stop_fault_scenario", {})["was_running"] is False       # safe to repeat


def test_scenario_notices_when_the_machine_ends_the_fault_first(tcp_dev, quick):
    dev, srv = tcp_dev()
    dev.handle("start_fault_scenario", {"fault": "bearing_wear", "baseline_s": 0, "fault_s": 20, "recovery_s": 5})
    assert wait_until(lambda: srv.fault == "bearing_wear")
    time.sleep(2.2)                                   # past the grace period
    srv.faults_enabled = False                        # the operator presses the button off
    srv._set_fault("", "injection turned off")
    done = _finished(dev, timeout=5.0)
    assert done["state"] == "ended_early" and "ended the fault" in done["notes"][0]
    assert "recovery" not in done["windows"]


def test_one_scenario_at_a_time_and_none_over_an_active_fault(tcp_dev, quick):
    dev, srv = tcp_dev()
    dev.handle("start_fault_scenario", {"fault": "feed_slip", "baseline_s": 5, "fault_s": 5, "recovery_s": 0})
    with pytest.raises(HandlerError) as err:
        dev.handle("start_fault_scenario", {"fault": "feed_slip"})
    assert _code(err) == "scenario_running"
    dev.handle("stop_fault_scenario", {})

    dev.handle("inject_fault", {"fault": "feed_slip", "max_s": 30})
    with pytest.raises(HandlerError) as err:
        dev.handle("start_fault_scenario", {"fault": "bearing_wear"})
    assert _code(err) == "fault_already_active"


@pytest.mark.parametrize("params", [{"fault": "meltdown"}, {"fault": "feed_slip", "fault_s": 999},
                                    {"fault": "feed_slip", "baseline_s": -1},
                                    {"fault": "feed_slip", "enable_permission": "yes"}])
def test_scenario_rejects_bad_parameters(tcp_dev, params):
    dev, srv = tcp_dev()
    with pytest.raises(HandlerError) as err:
        dev.handle("start_fault_scenario", params)
    assert _code(err) in ("invalid_params", "out_of_range") and srv.fault == ""
    assert dev.handle("fault_scenario_status", {})["state"] == "none"


def test_scenario_warns_when_nothing_is_running(tcp_dev, quick):
    dev, srv = tcp_dev()
    for flag in srv.flags:
        srv.flags[flag] = 0
    assert wait_until(lambda: not any(dev._link.latest()[0].get(f) for f in srv.flags))
    out = dev.handle("start_fault_scenario", {"fault": "feed_slip", "baseline_s": 0, "fault_s": 0.3, "recovery_s": 0})
    assert "No loop is running" in out["warnings"][0]
    _finished(dev)


def test_summaries_ignore_missing_values_and_changes_need_both_sides():
    rows = [{"a": 1.0}, {"a": 3.0}, {"a": None}, {}]
    field = lambda row, name: row.get("a") if name == "temperature_C" else None  # noqa: E731
    window = summarize(rows, field)
    assert window == {"samples": 4, "temperature_C": {"mean": 2.0, "min": 1.0, "max": 3.0}}
    other = {"samples": 1, "temperature_C": {"mean": 1.0, "min": 1.0, "max": 1.0}}
    assert changes(window, other) == {"temperature_C": {"delta": -1.0, "percent": -50.0}}
    assert changes(window, {"samples": 0}) == {}


# ── the machine's program ─────────────────────────────────────────────────────

def _launchable(port, *extra, **config):
    command = '"%s" "%s" %d %s' % (sys.executable, FAKE_GUI, port, " ".join(extra))
    return make_handler(host="127.0.0.1", port=port, connect_timeout_s=0.5,
                        gui_command=command.strip(), gui_cwd=HERE, **config)


@pytest.fixture
def launch_dev(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher_module, "default_log_path", lambda device_id: str(tmp_path / "gui.log"))
    monkeypatch.setattr(handler_module, "default_log_path", lambda device_id: str(tmp_path / "gui.log"))
    made = []

    def factory(*extra, **config):
        dev = _launchable(_free_port(), *extra, **config)
        made.append(dev)
        return dev

    yield factory
    for dev in made:
        try:
            if dev._launcher.running():
                dev._launcher.stop(3.0)
        finally:
            dev.disconnect()


def test_device_is_usable_while_the_program_is_closed_and_launch_gui_starts_it(launch_dev):
    dev = launch_dev()
    assert dev.connect() is True and dev.is_connected is True          # so the bridge keeps dispatching
    status = dev.handle("get_status", {})
    assert status["machine_link"] == "down" and status["program"]["started_by_this_bridge"] is False
    with pytest.raises(HandlerError) as err:
        dev.handle("set_setpoints", {"fan_duty_pct": 40})
    assert _code(err) == "link_down" and "launch_gui" in str(err.value)

    out = dev.handle("launch_gui", {"wait_s": 20})
    assert out["status"] == "ok" and out["started"] is True and out["connected"] is True
    assert out["program"]["process_running"] is True and out["program"]["pid"] > 0
    assert dev.handle("get_status", {})["temperature_C"] == 25.0       # the machine answers now

    again = dev.handle("launch_gui", {})
    assert again["already_running"] is True and "started" not in again

    with pytest.raises(HandlerError) as err:                           # the fake machine has loops running
        dev.handle("close_gui", {})
    assert _code(err) == "loops_running"
    closed = dev.handle("close_gui", {"force": True})
    assert closed["closed"] is True and closed["was_running"] is True
    assert wait_until(lambda: not dev._link.connected, timeout=5.0)
    assert dev.handle("get_status", {})["machine_link"] == "down"


def test_launch_gui_runs_only_the_configured_command(launch_dev):
    dev = launch_dev()
    dev.connect()
    before = dev._launcher.argv()
    dev.handle("launch_gui", {"wait_s": 20, "command": "rm -rf /", "gui_command": "evil", "cwd": "/"})
    assert dev._launcher.argv() == before and before[0] == sys.executable
    assert dev._launcher.command.startswith('"%s"' % sys.executable)


def test_a_program_that_cannot_start_reports_its_own_last_words(launch_dev):
    dev = launch_dev("exit")
    dev.connect()
    out = dev.handle("launch_gui", {"wait_s": 10})
    assert out["status"] == "error" and out["error_code"] == "launch_failed"
    assert "exited with code 3" in out["error"] and "could not connect to display" in out["log_tail"]
    assert out["connected"] is False and out["waited_s"] < 9


def test_launch_errors_are_named(tmp_path, monkeypatch):
    monkeypatch.setattr(handler_module, "default_log_path", lambda device_id: str(tmp_path / "gui.log"))
    port = _free_port()
    plain = make_handler(host="127.0.0.1", port=port, connect_timeout_s=0.3)
    try:
        with pytest.raises(ConnectionError):                 # no launch command: as before
            plain.connect()
        assert plain.is_connected is False
        with pytest.raises(HandlerError) as err:
            plain.handle("launch_gui", {})
        assert _code(err) == "not_configured"
        with pytest.raises(HandlerError) as err:
            plain.handle("close_gui", {})
        assert _code(err) == "not_configured"
    finally:
        plain.disconnect()

    missing = make_handler(host="127.0.0.1", port=port, connect_timeout_s=0.3,
                           gui_command="definitely-not-a-program-on-this-computer --x")
    try:
        missing.connect()
        with pytest.raises(HandlerError) as err:
            missing.handle("launch_gui", {"wait_s": 5})
        assert _code(err) == "launch_failed"
        with pytest.raises(HandlerError) as err:
            missing.handle("close_gui", {})
        assert _code(err) == "not_started_by_bridge"
    finally:
        missing.disconnect()

    bad_folder = make_handler(host="127.0.0.1", port=port, connect_timeout_s=0.3,
                              gui_command='"%s" -c "pass"' % sys.executable, gui_cwd=str(tmp_path / "nope"))
    try:
        bad_folder.connect()
        with pytest.raises(HandlerError) as err:
            bad_folder.handle("launch_gui", {"wait_s": 5})
        assert _code(err) == "launch_failed" and "gui_cwd" in str(err.value)
    finally:
        bad_folder.disconnect()


def test_the_mock_machine_never_launches_anything():
    dev = make_handler(host="mock", gui_command="anything at all")
    try:
        assert dev._launcher.configured is False
        dev.connect()
        assert dev.handle("launch_gui", {})["already_running"] is True
    finally:
        dev.disconnect()


def test_display_variables_are_filled_in_only_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    (tmp_path / "wayland-1").write_text("")
    (tmp_path / "wayland-1.lock").write_text("")
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert launcher_module.display_environment(env) == {"WAYLAND_DISPLAY": "wayland-1"}
    assert launcher_module.display_environment({"XDG_RUNTIME_DIR": str(tmp_path / "empty")}) == {"DISPLAY": ":0"}
    assert launcher_module.display_environment({"DISPLAY": ":1"}) == {}
    assert launcher_module.display_environment({"WAYLAND_DISPLAY": "wayland-0"}) == {}
    monkeypatch.setattr(sys, "platform", "win32")
    assert launcher_module.display_environment({}) == {}


def test_the_card_declares_the_new_actions(mock_dev):
    card = mock_dev().capability_card()
    for action in ("set_permissions", "start_fault_scenario", "fault_scenario_status",
                   "stop_fault_scenario", "launch_gui", "close_gui"):
        assert action in card["actions"]
    assert "fault_scenario_status" in card["read_only_actions"]
    assert "launch_gui" not in card["read_only_actions"]
    assert not any("cannot be enabled remotely" in str(n) for n in card["notes_for_agent"])
