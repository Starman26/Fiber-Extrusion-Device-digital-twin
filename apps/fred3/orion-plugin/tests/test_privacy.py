"""Neither the laser gauge nor the machine's fault state reaches the agent unless the operator opens them."""
import json

import pytest

from orion_bridge_fred3 import privacy
from orion_bridge_fred3.handler import Fred3Handler

from conftest import make_handler, wait_until


def leaks(obj, hidden=privacy.Hidden.from_config("ig")):
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if hidden.is_hidden(k):
                    found.append(k)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(obj)
    return found


@pytest.mark.parametrize("name,hidden", [
    ("diameter_ig_mm", True), ("ig_age_s", True), ("ig_connected", True), ("ig_mm_latest", True),
    ("ig_mm_mean_window", True), ("ig_n_window", True), ("residual_ig_mm", True),
    ("diameter_camera_mm", False), ("diameter_mm", False), ("big_mm", False), ("rig_speed", False), ("config_x", False),
])
def test_the_gauge_preset(name, hidden):
    assert privacy.Hidden.from_config("ig").is_hidden(name) is hidden


def test_hidden_fields_setting_forms():
    assert not privacy.Hidden.from_config("")
    assert not privacy.Hidden.from_config("none")
    default = privacy.Hidden.from_config(None)
    assert default.patterns == privacy.PRESETS["ig"] + privacy.PRESETS["fault"] and default.fault is True
    only_ig = privacy.Hidden.from_config("ig")
    assert only_ig.fault is False and not only_ig.is_hidden("fault") and only_ig.is_hidden("ig_age_s")
    only_fault = privacy.Hidden.from_config("fault")
    assert only_fault.fault and only_fault.is_hidden("fault") and not only_fault.is_hidden("diameter_ig_mm")
    custom = privacy.Hidden.from_config("ig, temperature_raw_C, cam_*")
    assert custom.is_hidden("temperature_raw_C") and custom.is_hidden("cam_erode") and custom.is_hidden("ig_age_s")
    assert not custom.is_hidden("temperature_C")


def test_strip_works_at_every_level_and_on_column_lists():
    h = privacy.Hidden.from_config("ig")
    out = h.strip({"a": 1, "ig_age_s": 2, "nested": {"diameter_ig_mm": 3, "k": 4}, "rows": [{"ig_connected": 1, "t": 0}],
                   "columns": ["t_s", "ig_mm_latest", "diameter_mm"]})
    assert out == {"a": 1, "nested": {"k": 4}, "rows": [{"t": 0}], "columns": ["t_s", "diameter_mm"]}
    assert privacy.Hidden().strip({"ig_age_s": 1}) == {"ig_age_s": 1}


def test_status_history_info_and_telemetry_hide_the_gauge_by_default(tcp_dev):
    dev, srv = tcp_dev()
    status = dev.handle("get_status", {})
    assert status["diameter_camera_mm"] is None and "diameter_ig_mm" not in status and "ig_connected" not in status
    assert leaks(status) == []
    hist = dev.handle("get_history", {"seconds": 5, "fields": ["temperature_C", "diameter_ig_mm", "ig_age_s"]})
    assert list(hist["series"]) == ["temperature_C"]              # the hidden ones never come back
    assert set(hist["unknown_fields"]) == {"diameter_ig_mm", "ig_age_s"}
    assert "not available" in hist["warnings"][0]
    default = dev.handle("get_history", {"seconds": 5})
    assert "diameter_ig_mm" not in default["series"] and "unknown_fields" not in default
    info = dev.handle("get_machine_info", {"include_columns": True})
    assert info["hidden_fields"].startswith("ig_*")
    assert not any(privacy.Hidden.from_config("ig").is_hidden(c) for c in info["machine_meta"]["columns"])
    assert info["machine_meta"]["column_count"] == len(info["machine_meta"]["columns"])
    tele = dev.get_telemetry()
    assert tele is not None and "diameter_ig_mm" not in tele and leaks(tele) == []
    card = dev.capability_card()
    assert leaks(card) == [] and "ig" not in json.dumps(card.get("status_fields", {})).lower()
    assert not any("IG-028" in n for n in card.get("notes_for_agent", []))
    faults = dev.handle("list_faults", {})
    assert "laser" not in json.dumps(faults).lower() and "IG" not in json.dumps(faults)


def test_the_operator_can_open_the_gauge(server):
    srv = server()
    dev = make_handler(host="127.0.0.1", port=srv.port, connect_timeout_s=2.0, hidden_fields="")
    try:
        assert dev.connect() is True
        assert wait_until(lambda: dev._link.latest()[0] is not None)
        status = dev.handle("get_status", {})
        assert status["diameter_ig_mm"] == 0.41 and status["ig_connected"] is True
        hist = dev.handle("get_history", {"seconds": 5, "fields": ["diameter_ig_mm"]})
        assert hist["series"]["diameter_ig_mm"][-1] == 0.41 and "unknown_fields" not in hist
        assert dev.handle("get_machine_info", {})["hidden_fields"] == "nothing"
        card = dev.capability_card()
        assert "diameter_ig_mm" in card["status_fields"]
        assert any("IG-028" in n for n in card["notes_for_agent"])
    finally:
        dev.disconnect()
        srv.stop()


def test_fault_scenario_results_hide_the_gauge(mock_dev):
    dev = mock_dev()
    out = dev.handle("start_fault_scenario", {"fault": "camera_bias", "fault_s": 5, "baseline_s": 0.3, "recovery_s": 0.3})
    assert out["status"] == "ok"
    assert wait_until(lambda: dev.handle("fault_scenario_status", {})["state"] in ("done", "aborted", "error"), timeout=30.0)
    result = dev.handle("fault_scenario_status", {})
    assert leaks(result) == []
    assert "diameter_camera_mm" in json.dumps(result)


def test_config_schema_lists_hidden_fields():
    assert Fred3Handler.config_schema()["hidden_fields"]["default"] == "ig, fault"


# ── the machine's fault state ─────────────────────────────────────────────────

FAULT_KEYS = ("fault", "last_fault_ended", "active_on_machine")


def fault_words(obj):
    """Every string in obj that names a fault or a fault event."""
    text = json.dumps(obj)
    return [w for w in ("thermistor_drift", "fault_on", "fault_off") if w in text]


def test_fault_preset_keeps_step_names_but_hides_the_true_columns():
    h = privacy.Hidden.from_config("fault")
    assert h.is_hidden("temperature_true_C") and h.is_hidden("spooler_rpm_true")
    assert h.names(["t_s", "fault", "last_fault_ended", "temperature_C"]) == ["t_s", "temperature_C"]
    # 'fault' is also a scenario step: strip() leaves plan_s / windows alone
    assert h.strip({"plan_s": {"baseline": 1, "fault": 2}, "windows": {"fault": {"n": 3}}}) == \
        {"plan_s": {"baseline": 1, "fault": 2}, "windows": {"fault": {"n": 3}}}
    assert h.events([{"event": "fault_on x"}, {"event": "setpoint a"}, {"event": "fault_off x max_s"}]) == \
        [{"event": "setpoint a"}]
    assert h.without_name({"name": "x", "remaining_s": 3}) == {"remaining_s": 3}
    assert privacy.Hidden.from_config("ig").without_name({"name": "x"}) == {"name": "x"}


def test_a_fault_set_at_the_machine_is_invisible_to_the_agent(mock_dev):
    dev = mock_dev()                                     # default: ig, fault
    dev._mock.fault_until = dev._mock.last_ping = 1e18  # the operator sets a fault at the machine:
    dev._mock._set_fault("thermistor_drift")             # the bridge holds nothing, only the rows show it
    assert wait_until(lambda: dev._link.latest()[0].get("fault") == "thermistor_drift")
    status = dev.handle("get_status", {})
    assert not any(k in status for k in FAULT_KEYS)
    assert status["fault_held_by_bridge"] is None
    hist = dev.handle("get_history", {"seconds": 10, "fields": ["temperature_C", "fault", "temperature_true_C"]})
    assert set(hist["unknown_fields"]) == {"fault", "temperature_true_C"}
    assert all(v is None for v in hist["series"]["fault"]) and fault_words(hist["events"]) == []
    assert "fault" not in dev.handle("get_history", {"seconds": 5})["series"]
    faults = dev.handle("list_faults", {})
    assert "active_on_machine" not in faults and "name" not in (faults["held_by_bridge"] or {})
    assert fault_words(dev.handle("wait_for_temperature", {"timeout_s": 1, "tolerance_C": 20})) == []
    info = dev.handle("get_machine_info", {"include_columns": True})
    columns = info["machine_meta"]["columns"]
    assert "fault" not in columns and "temperature_true_C" not in columns and "temperature_filtered_C" in columns
    assert "fault state" in info["hidden_fields"]
    card = dev.capability_card()
    notes = " ".join(card["notes_for_agent"])
    assert "does not report the machine's fault state" in notes and "last_fault_ended" not in notes \
        and "temperature_true_C" not in notes
    assert "fault" not in json.dumps(card["action_schemas"]["get_status"])
    # telemetry for the bridge UI follows the same rule
    telemetry = wait_until_value(dev.get_telemetry)
    assert "fault" not in telemetry and "diameter_ig_mm" not in telemetry
    # the agent's own injection is still answered by name; the machine's view never names it
    dev._mock._set_fault("", "operator")
    assert wait_until(lambda: not dev._link.latest()[0].get("fault"))
    out = dev.handle("inject_fault", {"fault": "thermistor_drift", "max_s": 30})
    assert out["fault"] == "thermistor_drift"
    status = dev.handle("get_status", {})
    assert "fault" not in status and "name" not in status["fault_held_by_bridge"]
    assert fault_words(dev.handle("get_history", {"seconds": 10})["events"]) == []
    dev.handle("clear_fault", {})
    assert "last_fault_ended" not in dev.handle("get_status", {})


def test_the_operator_can_open_the_fault_state_alone(mock_dev):
    dev = mock_dev(hidden_fields="ig")
    dev.handle("inject_fault", {"fault": "thermistor_drift", "max_s": 30})
    status = dev.handle("get_status", {})
    assert status["fault"] == "thermistor_drift" and status["fault_held_by_bridge"]["name"] == "thermistor_drift"
    assert "diameter_ig_mm" not in status
    assert "fault_on" in fault_words(dev.handle("get_history", {"seconds": 10})["events"])
    assert dev.handle("list_faults", {})["active_on_machine"] == "thermistor_drift"
    assert "last_fault_ended" in json.dumps(dev.capability_card()["notes_for_agent"])


def wait_until_value(fn, timeout=3.0):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        v = fn()
        if v is not None:
            return v
        time.sleep(0.05)
    raise AssertionError("no value in %.1f s" % timeout)
