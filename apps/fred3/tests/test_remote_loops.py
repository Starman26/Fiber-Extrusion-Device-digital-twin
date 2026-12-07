"""Remote play (python/twin/control.py: "loops"), without Qt installed.

    python tests/test_remote_loops.py         (from the GUI folder; any Python, no packages)

Same idea as test_remote_permit.py, whose PySide6 stand-in is reused: the REAL control.py and link.py
run against a page that behaves like pages/main_page.py where it matters here. Its toggle methods are
copied in behaviour from the real ones: they do nothing in the wrong mode, flip the state flag, and
the "closed loop" radio buttons stop what was running and set the mode. What is NOT covered is the
real window: the pictures, the spin boxes, the ESP32 packets. tests/test_twin_gui.py is for that.

What is checked: which loops can be played, that nothing moves when a check fails, that the extruder
waits for a hot nozzle, that the operator's open-loop choices are respected, and the dead man.
"""
import os
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_remote_permit as base  # noqa: E402  (installs the PySide6 stand-in, imports control)

control = base.control
from twin import hooks  # noqa: E402


class Mode:
    def __init__(self, name):
        self.name = name


class Radio:
    def __init__(self, on_checked):
        self.on_checked = on_checked

    def setChecked(self, on):
        if on:
            self.on_checked(True)


class Spin:
    def __init__(self, value):
        self._value = value

    def value(self):
        return self._value


class Page:
    """The part of MainPageController that remote play touches."""

    def __init__(self):
        self.state = types.SimpleNamespace(
            extruder_motor_active=False, fans_active=False, diameter_control_active=False,
            temperature_play_active=False, temperature_pwm_active=False,
            spooler_play_active=False, spooler_pwm_active=False,
            temperature_mode=Mode("OPEN_LOOP"), spooler_mode=Mode("OPEN_LOOP"), diameter_mode=Mode("OPEN_LOOP"))
        self.system_status = types.SimpleNamespace(SystemReady=True)
        self.ui = types.SimpleNamespace(
            Temp_SpinBox=Spin(95),
            TempClosed_RadioButton=Radio(self.temperature_closed_loop_selected),
            SpoolerClosed_RadioButton=Radio(self.spooler_closed_loop_selected))
        self.calls = []
        self.dialogs = 0

    def system_is_ready(self):
        if self.system_status.SystemReady:
            return True
        self.dialogs += 1                   # the real one opens a modal dialog here
        return False

    def temperature_closed_loop_selected(self, checked):
        self.state.temperature_mode = Mode("CLOSED_LOOP")
        self.state.temperature_play_active = self.state.temperature_pwm_active = False
        self.calls.append("temperature mode closed")

    def spooler_closed_loop_selected(self, checked):
        self.state.spooler_mode = Mode("CLOSED_LOOP")
        self.state.spooler_play_active = self.state.spooler_pwm_active = False
        self.calls.append("spooler mode closed")

    def toggle_temperature_control(self):
        if not self.system_is_ready() or self.state.temperature_mode.name != "CLOSED_LOOP":
            return
        self.state.temperature_play_active = not self.state.temperature_play_active
        self.calls.append("temperature %s" % self.state.temperature_play_active)

    def toggle_spooler_control(self):
        if not self.system_is_ready() or self.state.spooler_mode.name != "CLOSED_LOOP":
            return
        self.state.spooler_play_active = not self.state.spooler_play_active
        self.calls.append("spooler %s" % self.state.spooler_play_active)

    def toggle_extruder_motor(self):
        if not self.system_is_ready():
            return
        self.state.extruder_motor_active = not self.state.extruder_motor_active
        self.calls.append("extruder %s" % self.state.extruder_motor_active)

    def toggle_fans(self):
        if not self.system_is_ready():
            return
        self.state.fans_active = not self.state.fans_active
        self.calls.append("fans %s" % self.state.fans_active)

    def stop_all_controls(self):
        for attr in ("extruder_motor_active", "fans_active", "temperature_play_active", "temperature_pwm_active",
                     "spooler_play_active", "spooler_pwm_active"):
            setattr(self.state, attr, False)


def make(env=None, teleop=True, nozzle=25.0):
    for key in ("TWIN_CONTROL_FROM", "TWIN_REMOTE_PERMIT", "TWIN_REMOTE_LOOPS", "TWIN_EXTRUDE_MARGIN_C"):
        os.environ.pop(key, None)
    os.environ.update(env or {})
    recorder, button = base.Recorder(), base.Button()
    page = Page()
    window = types.SimpleNamespace(main_page=page, serial_manager=types.SimpleNamespace(connected=True))
    twin = control.TwinControl(window, recorder, button)
    twin._ensure_watchdog = lambda: None            # the dead man is driven by hand in these checks
    if teleop:
        button.click()
    hooks.STATE.update({"temperature": nozzle}, {"temperature": nozzle}, time.time())
    return twin, page, recorder


def ask(twin, what, max_s=None, host="127.0.0.1"):
    replies = []
    twin.loops(what, max_s, 9, host, replies.append)
    assert len(replies) == 1, replies
    return replies[0]


CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


@check
def fans_and_temperature_start_through_the_pages_own_buttons():
    twin, page, recorder = make()
    reply = ask(twin, {"temperature": True, "fans": True}, max_s=600)
    ack = reply["loops_ack"]
    assert ack["started"] == ["fans", "temperature"] and ack["stopped"] == [] and ack["already"] == []
    assert page.calls == ["fans True", "temperature mode closed", "temperature True"]     # fans first
    assert ack["loops"]["temperature_closed"] is True and ack["loops"]["fans"] is True
    assert ack["remote_started"] == ["fans", "temperature"] and 595 <= ack["remote_stop_in_s"] <= 600
    assert "remote_loops temperature=on fans=on from 127.0.0.1" in recorder.events
    assert page.dialogs == 0

    again = ask(twin, {"temperature": True})["loops_ack"]
    assert again["already"] == ["temperature"] and again["started"] == []
    assert page.calls.count("temperature True") == 1                 # not toggled twice (that would stop it)
    assert again["remote_stop_in_s"] > 1700                          # asking again renews the time


@check
def the_extruder_waits_for_a_hot_nozzle_and_nothing_moves_when_refused():
    twin, page, _ = make(nozzle=25.0)
    reply = ask(twin, {"extruder": True, "spooler": True})
    assert "closed-loop temperature is not running" in reply["refused"]
    assert page.calls == []                                          # not even the spooler

    ask(twin, {"temperature": True})
    reply = ask(twin, {"extruder": True})
    assert "the nozzle is at 25 C and the setpoint is 95 C" in reply["refused"]
    assert page.state.extruder_motor_active is False

    hooks.STATE.update({"temperature": 86.0}, {"temperature": 60.0}, time.time())
    ack = ask(twin, {"spooler": True, "extruder": True})["loops_ack"]    # 86 is within 10 C; the faked reading is ignored
    assert ack["started"] == ["spooler", "extruder"]
    assert page.calls[-3:] == ["spooler mode closed", "spooler True", "extruder True"]

    twin, page, _ = make(env={"TWIN_EXTRUDE_MARGIN_C": "3"}, nozzle=90.0)
    ask(twin, {"temperature": True})
    assert "within 3 C" in ask(twin, {"extruder": True})["refused"]


@check
def the_operators_open_loop_choices_are_refused_not_switched():
    twin, page, _ = make()
    page.state.temperature_pwm_active = True
    assert "open loop (PWM)" in ask(twin, {"temperature": True})["refused"]
    assert page.state.temperature_mode.name == "OPEN_LOOP" and page.state.temperature_pwm_active is True

    twin, page, _ = make()
    page.state.spooler_pwm_active = True
    assert "open loop (PWM)" in ask(twin, {"spooler": True})["refused"]
    page.state.spooler_pwm_active = False
    page.state.diameter_mode = Mode("CLOSED_LOOP")
    assert "owns the spooler" in ask(twin, {"spooler": True})["refused"]
    assert page.calls == []


@check
def a_machine_that_is_not_ready_refuses_without_opening_a_dialog():
    twin, page, _ = make()
    page.system_status.SystemReady = False
    reply = ask(twin, {"fans": True})
    assert "not ready" in reply["refused"] and page.dialogs == 0 and page.calls == []


@check
def starting_needs_teleop_and_stopping_does_not():
    twin, page, _ = make(teleop=False)
    assert "control is off" in ask(twin, {"fans": True})["refused"]
    page.state.fans_active = page.state.extruder_motor_active = True      # the operator started them
    ack = ask(twin, {"extruder": False, "fans": False, "temperature": False})["loops_ack"]
    assert ack["stopped"] == ["extruder", "fans"] and ack["already"] == ["temperature"]
    assert page.calls == ["extruder False", "fans False"]                 # the feed stops before the fans


@check
def only_allowed_pcs_only_four_loops_and_only_when_the_machine_allows_it():
    twin, page, _ = make()
    assert "not allowed to start or stop loops" in ask(twin, {"fans": True}, host="10.0.0.9")["refused"]
    for what in ({}, None, [], {"heater_pwm": True}, {"diameter": True}, {"fans": 1}, {"fans": "on"}):
        assert "refused" in ask(twin, what), what
    assert "refused" in ask(twin, {"fans": True}, max_s="soon")
    assert page.calls == []
    twin, page, _ = make(env={"TWIN_REMOTE_LOOPS": "0"})
    assert "TWIN_REMOTE_LOOPS=0" in ask(twin, {"fans": True})["refused"]
    assert twin.snapshot()["remote_loops"] is False and page.calls == []


@check
def the_time_limit_is_clamped():
    twin, _, _ = make()
    assert ask(twin, {"fans": True}, max_s=1)["loops_ack"]["remote_stop_in_s"] in (29, 30)
    assert ask(twin, {"fans": True}, max_s=10 ** 9)["loops_ack"]["remote_stop_in_s"] in (7199, 7200)
    assert 1795 <= ask(twin, {"fans": True})["loops_ack"]["remote_stop_in_s"] <= 1800


@check
def the_dead_man_stops_what_the_pc_started_and_leaves_the_fans():
    twin, page, recorder = make(nozzle=95.0)
    assert "refused" in ask(twin, {"fans": True, "temperature": True, "spooler": True, "extruder": True})
    assert page.calls == []                                # the extruder needs the heat already running
    ask(twin, {"fans": True, "temperature": True})
    ask(twin, {"spooler": True, "extruder": True})
    page.calls.clear()
    twin.remote_until = time.time() - 1                    # nobody asked again
    twin._on_expire()
    assert page.calls == ["extruder False", "spooler False", "temperature False"]
    assert page.state.fans_active is True                  # cooling is the safe direction
    assert twin.remote_started == set() and twin.snapshot()["remote_stop_in_s"] is None
    assert "remote_loops_expired extruder spooler temperature" in recorder.events


@check
def the_dead_man_never_touches_what_the_operator_started():
    twin, page, _ = make()
    page.state.fans_active = True                          # by hand, before the PC connected
    page.state.spooler_mode = Mode("CLOSED_LOOP")
    page.state.spooler_play_active = True
    ask(twin, {"temperature": True})
    page.calls.clear()
    twin._on_expire()
    assert page.calls == ["temperature False"] and page.state.spooler_play_active is True


@check
def a_loop_the_operator_stopped_is_no_longer_the_pcs():
    twin, page, _ = make()
    ask(twin, {"temperature": True, "fans": True})
    page.toggle_temperature_control()                      # the operator presses stop
    state = page.state                                     # what the watchdog thread does each second
    for name in list(twin.remote_started):
        if not getattr(state, control.REMOTE_LOOPS[name][0]):
            twin.remote_started.discard(name)
    assert twin.remote_started == {"fans"}
    page.toggle_temperature_control()                      # ... and starts it again by hand
    page.calls.clear()
    twin._on_expire()
    assert page.calls == [] and page.state.temperature_play_active is True


@check
def remote_stop_clears_the_list():
    twin, page, _ = make()
    twin.faults = None
    ask(twin, {"temperature": True, "fans": True})
    replies = []
    twin.stop(1, "127.0.0.1", replies.append)
    assert replies == [{"stop_ack": True, "id": 1}]
    assert twin.remote_started == set() and not page.state.temperature_play_active


def main():
    failed = 0
    for fn in CHECKS:
        try:
            fn()
            print("ok    %s" % fn.__name__)
        except Exception as exc:
            failed += 1
            import traceback
            traceback.print_exc()
            print("FAIL  %s: %s" % (fn.__name__, exc))
    print("%d checks, %d failed" % (len(CHECKS), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
