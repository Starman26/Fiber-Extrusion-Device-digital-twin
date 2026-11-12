"""twin/sync.py: row inputs, debounce, diameter observer, fiber phase gating."""
import pytest

from twin.sync import InputTracker, DiameterObserver, ShadowTwin, row_inputs


def device_row(t, **kw):
    row = {"t_s": t, "device_started": 1, "heater_open_loop_enabled": 0, "dc_motor_close_loop_enabled": 1,
           "dc_motor_open_loop_enabled": 0, "target_temperature_C": 98, "motor_setpoint_rpm": 30, "target_diameter_mm": 0.35,
           "extrusion_motor_rpm": 0.2, "fan_duty_pct": 48, "temperature_kp": 1, "temperature_ki": 0.001, "temperature_kd": 0.05,
           "motor_kp": 0.5, "motor_ki": 0.5, "motor_kd": 0.05, "temperature_filtered_C": 97.0, "ig_mm_mean_window": ""}
    row.update(kw)
    return row


def test_row_inputs_reads_modes_and_setpoints():
    want = row_inputs(device_row(0.0, dc_motor_close_loop_enabled=0, dc_motor_open_loop_enabled=1, dc_motor_open_loop_pwm_pct=35))
    assert want["heater_mode"] == "closed" and want["motor_mode"] == "open" and want["motor_pwm"] == 35
    assert want["feed_rpm"] == 0.2 and want["fan_pwm"] == 48 and want["temperature_setpoint"] == 98


def test_debounce_skips_typing_transients_and_keeps_modes_immediate():
    tr = InputTracker(debounce_s=2.0)
    assert tr.changes(0.0, {"feed_rpm": 0.2, "motor_mode": "off"})            # initial state at once
    assert tr.changes(1.0, {"feed_rpm": 0.0, "motor_mode": "closed"}) == {"motor_mode": "closed"}
    assert tr.changes(1.5, {"feed_rpm": 0.3, "motor_mode": "closed"}) == {}   # 0.0 held 0.5 s: dropped
    assert tr.changes(3.0, {"feed_rpm": 0.3, "motor_mode": "closed"}) == {}
    assert tr.changes(3.6, {"feed_rpm": 0.3, "motor_mode": "closed"}) == {"feed_rpm": 0.3}


def test_observer_pulls_the_synced_twin_to_the_measurement():
    shadow = ShadowTwin(observer=DiameterObserver(tau_fast=3.0, tau_slow=60.0, settle_s=30.0))
    t, last = 0.0, {}
    while t < 700.0:
        cam = 0.40 if t > 150.0 else 0.0   # 0.40 mm, thicker than the model; 0 = no fiber
        last = shadow.advance(device_row(t, diameter_mm=cam))
        t = round(t + 0.1, 1)
    assert last["fiber_diameter_mm_twin"] < 0.35                        # the free twin keeps its own value
    assert last["fiber_diameter_mm_sync"] == pytest.approx(0.40, abs=0.01)
    assert last["k_sync"] > 1.05                                       # level learned once settled
    assert last["residual_mm"] == pytest.approx(0.40 - last["fiber_diameter_mm_twin"], abs=1e-6)


def test_ig_is_only_extra_information():
    shadow = ShadowTwin(observer=DiameterObserver(tau_fast=3.0))
    t, last = 0.0, {}
    while t < 200.0:
        last = shadow.advance(device_row(t, diameter_mm=0.40 if t > 100 else 0.0, ig_mm_mean_window=0.30 if t > 100 else 0.04))
        t = round(t + 0.1, 1)
    assert last["fiber_diameter_mm_sync"] == pytest.approx(0.40, abs=0.02)    # synced to the camera, not the IG
    assert last["residual_extra_mm"] == pytest.approx(0.30 - last["fiber_diameter_mm_twin"], abs=1e-6)


def test_phase_gates_the_diameter():
    shadow = ShadowTwin(observer=DiameterObserver(tau_fast=3.0))
    out = {}
    for i in range(1200):
        t = i / 10
        phase = "" if t < 40 else "extrusion_ok" if t < 80 else "fiber_broke"
        out[t] = shadow.advance(device_row(t, phase=phase, diameter_mm=0.40 if 40 <= t < 80 else 0.0))
    assert out[30.0]["fiber_ok"] == 0 and out[30.0]["fiber_diameter_mm_twin"] is None     # before extrusion_ok
    assert out[79.0]["fiber_ok"] == 1 and out[79.0]["fiber_diameter_mm_sync"] == pytest.approx(0.40, abs=0.03)
    assert out[100.0]["fiber_ok"] == 0 and out[100.0]["fiber_diameter_mm_sync"] is None   # broke: nothing to compare
    assert shadow.observer.t_change == pytest.approx(40.0, abs=0.11)                      # settling restarts at extrusion_ok
