"""twin/graph.py and twin/observers: the FrED graph and the feedback of real measurements into its parameters."""
import pytest

from twin.graph import FEEDBACK, OBSERVERS, PLANT, build_graph
from twin.observers import heater_observer, motor_observer
from twin.pipeline.twin import FrEDTwin
from twin.sync import ShadowTwin


def test_graph_declares_the_fred_architecture():
    graph = build_graph("mit")
    assert list(graph.nodes) == ["controller", *PLANT]
    assert tuple(graph.memory) == FEEDBACK and tuple(graph.observers) == OBSERVERS
    heater, motor = graph.observers["heater"], graph.observers["motor"]
    assert (heater.needs, motor.needs) == ("heater_pwm", "motor_pwm")        # a parameter learns only on the real duty
    assert heater.min_sensitivity == pytest.approx(12.0 / 6.0 / 100.0) and heater.poles == heater_observer().poles
    assert build_graph("fred3").observers["heater"].min_sensitivity < heater.min_sensitivity
    assert [o["corrects"] + " <- " + o["output"] for o in graph.describe()["observers"] if "corrects" in o] == [
        "heater.T <- measured_temperature", "motor.rpm <- measured_rpm"]
    late = {(src, dst, signal) for src, dst, signal, is_late in graph.edges if is_late}
    assert ("spinline", "spool", "fiber_diameter") in late and ("thermistor", "controller", "measured_temperature") in late
    assert ("heater", "nozzle", "hot_end_temperature", False) in graph.edges


@pytest.mark.parametrize("physics", ["model", "handcoded"])
def test_observers_recover_the_heater_and_motor_gains_of_another_twin(physics):
    """A twin with other gains plays the real machine; both run open loop on the same duties."""
    run = dict(t_end=150.0, heater_mode="open", heater_pwm=30.0, motor_mode="open", motor_pwm=40.0, fail_hold=float("inf"),
               physics=physics)
    real = FrEDTwin(**run)
    real.blocks["heater"].params["K2"] = 0.70
    real.blocks["motor"].params["K"] = 0.50
    twin = FrEDTwin(observers=("heater", "motor"), **run)
    twin.graph.set_observer("heater", heater_observer(poles=(-0.5, -0.05), settle_s=0.0, filter_s=1.0))
    twin.graph.set_observer("motor", motor_observer(poles=(-4.0, -0.2), settle_s=0.0, filter_s=0.5))
    for real_row, twin_row in zip(real.iter_rows(), twin.iter_rows()):
        twin.graph.correct({"measured_temperature": real_row["measured_temperature"],
                            "measured_rpm": real_row["measured_rpm"]}, dt=0.1, t=real_row["t"])
    assert twin.blocks["heater"].params["K2"] == pytest.approx(0.70, rel=0.03)
    assert twin.blocks["motor"].params["K"] == pytest.approx(0.50, rel=0.03)
    assert twin_row["measured_temperature"] == pytest.approx(real_row["measured_temperature"], abs=0.5)
    assert twin_row["measured_rpm"] == pytest.approx(real_row["measured_rpm"], abs=0.5)


def device_row(t, **kw):
    row = {"t_s": t, "device_started": 1, "heater_open_loop_enabled": 0, "dc_motor_close_loop_enabled": 1,
           "dc_motor_open_loop_enabled": 0, "target_temperature_C": 95, "motor_setpoint_rpm": 30, "target_diameter_mm": 0.35,
           "extrusion_motor_rpm": 0.2, "fan_duty_pct": 30, "temperature_kp": 1, "temperature_ki": 0.001, "temperature_kd": 0.05,
           "motor_kp": 0.5, "motor_ki": 0.5, "motor_kd": 0.05}
    row.update(kw)
    return row


def test_shadow_twin_learns_the_heater_gain_from_device_rows():
    """Device rows from a twin with a weaker heater (K2 0.70) under its own PID: closed loop, like the machine."""
    real = FrEDTwin(t_end=400.0, temperature_setpoint=95.0, initial_temperature=60.0, fail_hold=float("inf"))
    real.blocks["heater"].params["K2"] = 0.70
    shadow = ShadowTwin(machine="mit")
    shadow_heater = heater_observer(poles=(-0.2, -0.02), settle_s=20.0)
    out = {}
    for row in real.iter_rows():
        if shadow.synced is not None and shadow.synced.twin.graph.observers["heater"] is not shadow_heater:
            shadow.synced.twin.graph.set_observer("heater", shadow_heater)
        out = shadow.advance(device_row(row["t"], temperature_filtered_C=row["measured_temperature"],
                                        heater_duty_pct=row["heater_pwm"], spooler_rpm=row["measured_rpm"],
                                        spooler_duty_pct=row["motor_pwm"]))
    assert out["heater_duty_pct_sync"] == pytest.approx(row["heater_pwm"])          # the synced heater follows the real duty
    assert out["heater_K2_sync"] == pytest.approx(0.70, rel=0.05)
    assert out["temperature_filtered_C_sync"] == pytest.approx(row["measured_temperature"], abs=0.5)
    assert out["motor_K_sync"] == 0.410 and out["motor_K_learning"] == 0             # spooler duty not followed by default
    assert shadow.free.twin.blocks["heater"].params["K2"] == 0.92                    # the free twin keeps the nominal model


def test_parameters_hold_during_faults_and_without_the_real_duty():
    shadow = ShadowTwin(machine="mit", follow=True)
    for i in range(1500):
        t = i / 10
        row = device_row(t, temperature_filtered_C=80.0, spooler_rpm=25.0, spooler_duty_pct=30.0,
                         fault="heater_degraded" if t >= 120 else "")
        if t < 100:
            row["heater_duty_pct"] = 20.0
        out = shadow.advance(row)
        if t == 99.0:
            assert (out["heater_K2_learning"], out["motor_K_learning"]) == (1, 1)
        if t == 119.0:
            assert (out["heater_K2_learning"], out["motor_K_learning"]) == (0, 1)     # no heater duty in the rows
        if t == 149.0:
            assert (out["heater_K2_learning"], out["motor_K_learning"]) == (0, 0)     # fault: everything held
    observers = shadow.synced.twin.graph.observers
    assert observers["heater"].hold and observers["motor"].hold and shadow.observer.hold


def test_legacy_synced_twin_is_available():
    shadow = ShadowTwin(machine="mit", observers=("diameter",), follow=False)
    out = shadow.advance(device_row(0.0, temperature_filtered_C=80.0, heater_duty_pct=20.0))
    assert "heater_K2_sync" not in out and "k_sync" in out
    assert shadow.synced.twin.controller.follow == {"heater_pwm": None, "motor_pwm": None}
