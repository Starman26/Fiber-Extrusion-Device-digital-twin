"""Remote permissions (python/twin/control.py: "permit"), without Qt installed.

    python tests/test_remote_permit.py        (from the GUI folder; any Python, no packages)

control.py only needs three things from PySide6: QObject, Signal and QSpinBox. A tiny stand-in for
them is put in sys.modules, so the REAL control.py and link.py run here with fake buttons. The
stand-in delivers signals at once, in the calling thread; the real GUI delivers them in the GUI
thread. That difference is not what is tested here: tests/test_twin_gui.py covers the real window.

What is checked: who may switch the buttons, that a click at the machine wins over the PC, that
the reply and the status tell the truth, and that the request travels through the real TCP link.
"""
import json
import os
import socket
import sys
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))


# ── stand-in for PySide6 ─────────────────────────────────────────────────────
class _Bound:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class Signal:
    def __init__(self, *_types):
        self.name = None

    def __set_name__(self, owner, name):
        self.name = "_signal_" + name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        if self.name not in obj.__dict__:
            obj.__dict__[self.name] = _Bound()
        return obj.__dict__[self.name]


class QObject:
    def __init__(self, *args, **kwargs):
        pass


class QSpinBox:
    pass


qtcore = types.ModuleType("PySide6.QtCore")
qtcore.QObject, qtcore.Signal = QObject, Signal
qtwidgets = types.ModuleType("PySide6.QtWidgets")
qtwidgets.QSpinBox = QSpinBox
pyside = types.ModuleType("PySide6")
sys.modules.update({"PySide6": pyside, "PySide6.QtCore": qtcore, "PySide6.QtWidgets": qtwidgets})

from twin import control, link as link_module  # noqa: E402  (after the stand-in)


class Button:
    """A checkable button: setChecked emits toggled only when the state changes, like Qt."""

    def __init__(self):
        self.checked = False
        self.toggled = _Bound()

    def setChecked(self, on):
        on = bool(on)
        if on != self.checked:
            self.checked = on
            self.toggled.emit(on)

    def click(self):                       # what a finger does
        self.setChecked(not self.checked)


class Recorder:
    def __init__(self):
        self.events, self.phase, self.fault = [], "", ""
        self.stamp, self.meta_path = "test", os.devnull

    def event(self, text):
        self.events.append(text)


class Faults:
    """The part of faults.PhysicalFaults that control.py touches."""

    def __init__(self, button):
        self.enabled = False
        self.cleared = []
        button.toggled.connect(self._toggled)

    def _toggled(self, on):
        self.enabled = bool(on)
        if not on:
            self.clear("injection turned off")

    def clear(self, reason):
        self.cleared.append(reason)

    def current(self):
        return ""


class Window:
    def __init__(self):
        state = types.SimpleNamespace(**{attr: False for attr in control.LOOPS.values()})
        self.main_page = types.SimpleNamespace(state=state)
        self.serial_manager = types.SimpleNamespace(connected=True)


def make(env=None):
    for key in ("TWIN_CONTROL_FROM", "TWIN_REMOTE_PERMIT"):
        os.environ.pop(key, None)
    os.environ.update(env or {})
    recorder, control_button, fault_button = Recorder(), Button(), Button()
    twin = control.TwinControl(Window(), recorder, control_button)
    twin.faults = Faults(fault_button)
    twin.watch_fault_button(fault_button)
    return twin, recorder, control_button, fault_button


def ask(twin, what, host="127.0.0.1"):
    replies = []
    twin.permit(what, 7, host, replies.append)
    assert len(replies) == 1, replies
    return replies[0]


CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


@check
def the_pc_switches_both_buttons_and_it_is_logged():
    twin, recorder, control_button, fault_button = make()
    reply = ask(twin, {"control": True, "faults": True})
    assert reply == {"permit_ack": {"control_enabled": True, "faults_enabled": True}, "id": 7}
    assert control_button.checked and fault_button.checked and twin.enabled and twin.faults.enabled
    assert "twin_control_on" in recorder.events
    assert "remote_permit control=on faults=on from 127.0.0.1" in recorder.events
    snap = twin.snapshot()
    assert snap["control_enabled"] and snap["faults_enabled"]
    assert snap["remote_permit"] is True and snap["operator_locked"] == []

    reply = ask(twin, {"faults": False})
    assert reply["permit_ack"] == {"control_enabled": True, "faults_enabled": False}
    assert twin.faults.cleared == ["injection turned off"]       # same path as a click: the fault ends
    assert twin.snapshot()["operator_locked"] == []              # the PC switching off locks nothing


@check
def a_click_at_the_machine_wins_over_the_pc():
    twin, recorder, control_button, fault_button = make()
    ask(twin, {"control": True, "faults": True})
    fault_button.click()                                         # the operator switches it OFF
    assert twin.snapshot()["operator_locked"] == ["faults"]
    reply = ask(twin, {"control": True, "faults": True})
    assert "the operator turned fault injection off" in reply["refused"]
    assert fault_button.checked is False                         # and nothing else changed either
    assert ask(twin, {"faults": False})["permit_ack"]["faults_enabled"] is False      # OFF is always fine
    assert ask(twin, {"control": False})["permit_ack"]["control_enabled"] is False    # the other one is free
    assert ask(twin, {"control": True})["permit_ack"]["control_enabled"] is True

    fault_button.click()                                         # the operator switches it back ON
    assert twin.snapshot()["operator_locked"] == [] and twin.faults.enabled
    control_button.click()                                       # ... and locks the other one
    assert twin.snapshot()["operator_locked"] == ["control"]
    assert "refused" in ask(twin, {"control": True})


@check
def a_request_with_a_locked_button_changes_nothing_at_all():
    twin, _, control_button, fault_button = make()
    control_button.click()
    control_button.click()                                       # on, then off by hand: locked
    reply = ask(twin, {"faults": True, "control": True})
    assert "refused" in reply and fault_button.checked is False and control_button.checked is False


@check
def only_allowed_pcs_and_only_when_the_machine_allows_it():
    twin, _, control_button, _ = make()
    reply = ask(twin, {"control": True}, host="10.0.0.99")
    assert "not allowed to change permissions" in reply["refused"] and not control_button.checked

    twin, _, control_button, _ = make({"TWIN_CONTROL_FROM": "10.0.0.99"})
    assert ask(twin, {"control": True}, host="10.0.0.99")["permit_ack"]["control_enabled"] is True
    assert "refused" in ask(twin, {"control": False}, host="127.0.0.1")

    twin, _, control_button, _ = make({"TWIN_REMOTE_PERMIT": "0"})
    reply = ask(twin, {"control": True})
    assert "TWIN_REMOTE_PERMIT=0" in reply["refused"] and not control_button.checked
    assert twin.snapshot()["remote_permit"] is False
    control_button.click()                                       # the button itself still works
    assert twin.enabled


@check
def bad_requests_are_refused():
    twin, _, control_button, fault_button = make()
    for what in ({}, None, [], "control", {"heater": True}, {"control": 1}, {"control": "true"},
                 {"control": True, "faults": None}):
        assert "refused" in ask(twin, what), what
    assert not control_button.checked and not fault_button.checked


@check
def the_request_travels_through_the_real_tcp_link():
    twin, recorder, control_button, fault_button = make()
    port = socket.socket()
    port.bind(("127.0.0.1", 0))
    number = port.getsockname()[1]
    port.close()
    link = link_module.TwinLink(recorder, port=number)
    link.control, link.faults = twin, None
    started = link.start()
    assert started is not None
    try:
        client = socket.create_connection(("127.0.0.1", number), timeout=5)
        client.settimeout(5)
        reader = client.makefile("r", encoding="utf-8")
        assert "meta" in json.loads(reader.readline())           # the hello

        def call(message):
            client.sendall((json.dumps(message) + "\n").encode("utf-8"))
            return json.loads(reader.readline())

        assert call({"permit": {"control": True}, "id": 1}) == {
            "permit_ack": {"control_enabled": True, "faults_enabled": False}, "id": 1}
        assert control_button.checked
        status = call({"status": True, "id": 2})["status_ack"]
        assert status["control_enabled"] is True and status["remote_permit"] is True
        fault_button.click()
        fault_button.click()                                     # locked by hand
        assert "refused" in call({"permit": {"faults": True}, "id": 3})
        assert call({"status": True, "id": 4})["status_ack"]["operator_locked"] == ["faults"]
        client.close()
    finally:
        link.running = False
        try:
            link.server.close()
        except Exception:
            pass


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
