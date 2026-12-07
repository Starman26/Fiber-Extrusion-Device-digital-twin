"""Hooks between the GUI's ESP32 layer and the twin modules. Imported by serial_manager.py and command_manager.py,
so it must stay free of Qt and of the other twin modules.

The ESP32 runs the control loops; the Pi sends commands and receives a 28-byte STATUS packet every 100 ms. Two hooks:

  on_status(serial_manager, status)   called by SerialManager._handle_status with the dict it just parsed. The dict
                                      is first completed by STATUS_FIXES (duty.py: closed-loop duty), then goes through STATUS_FILTERS (faults: what the controller "sees"), both versions
                                      are kept in STATE for the recorder, and the filtered one is returned to the GUI.
  @command                            decorator on every CommandManager.set_* / stop_all. The arguments go through
                                      COMMAND_FILTERS (faults) before they are encoded. STATE.sent keeps what the GUI
                                      asked, STATE.applied what was really sent.

With no filter installed (twin off) both hooks only store a copy: the GUI behaves exactly as the original.
"""
import functools
import inspect
import threading
import time

COMMAND_FILTERS = []   # f(name, kwargs) -> kwargs   (called in the thread that sends the command)
STATUS_FILTERS = []    # f(status) -> status         (called in the serial RX thread)
STATUS_FIXES = []      # f(status, t) -> status      (before the raw copy: what the ESP32 should have reported)


class Esp32State:
    """Latest STATUS (as sent and as shown to the GUI), its Pi time and counters; last command of each kind."""

    def __init__(self):
        self.lock = threading.Lock()
        self.raw = None
        self.status = None
        self.t_epoch = None
        self.dt = None
        self.n = 0
        self.sent = {}
        self.applied = {}
        self.n_commands = 0
        self.serial = None

    def update(self, raw, status, t):
        with self.lock:
            self.dt = None if self.t_epoch is None else t - self.t_epoch
            self.raw, self.status, self.t_epoch = raw, status, t
            self.n += 1

    def command(self, name, asked, applied):
        with self.lock:
            self.sent[name] = asked
            self.applied[name] = applied
            self.n_commands += 1

    def snapshot(self):
        with self.lock:
            return {"raw": dict(self.raw or {}), "status": dict(self.status or {}), "t_epoch": self.t_epoch,
                    "dt": self.dt, "n": self.n, "sent": {k: dict(v) for k, v in self.sent.items()},
                    "applied": {k: dict(v) for k, v in self.applied.items()},
                    "connected": bool(getattr(self.serial, "connected", False))}


STATE = Esp32State()


def on_status(serial_manager, status):
    """SerialManager._handle_status: returns the status the GUI (and its own DataManager) should see."""
    STATE.serial = serial_manager
    t = time.time()
    for f in STATUS_FIXES:
        try:
            status = f(status, t)
        except Exception as exc:
            print("[twin] status fix skipped: %s" % exc)
    raw = dict(status)
    for f in STATUS_FILTERS:
        try:
            status = f(status)
        except Exception as exc:
            print("[twin] status filter skipped: %s" % exc)
    STATE.update(raw, status, t)
    return status


def command(method):
    """Decorator for the CommandManager methods that send a packet."""
    name = method.__name__
    signature = inspect.signature(method)

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        asked = {k: v for k, v in bound.arguments.items() if k != "self"}
        applied = dict(asked)
        for f in COMMAND_FILTERS:
            try:
                applied = f(name, applied)
            except Exception as exc:
                print("[twin] command filter skipped: %s" % exc)
        STATE.command(name, asked, applied)
        return method(self, **applied)

    return wrapper
