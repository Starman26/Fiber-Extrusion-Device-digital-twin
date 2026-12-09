"""Starts and stops the FrED 3.0 GUI on the computer where the bridge runs.

The command comes ONLY from the device configuration (``gui_command``,
``gui_cwd``), written by whoever set the bridge up. An agent can ask for the
GUI to be started or closed; it can never choose what is run, where, or with
which arguments. There is no shell: the command is split into arguments and
executed directly.

The GUI is started detached, so it keeps running if the bridge restarts: a
machine with loops running must not lose its operator screen because a bridge
was updated. The price is that a bridge that restarted no longer holds the
process, so ``stop()`` only closes a GUI this bridge process started.

Standard library only.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional

LOG_TAIL_BYTES = 4000
STOP_WAIT_S = 8.0


class LauncherError(RuntimeError):
    pass


def default_log_path(device_id: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(device_id or "fred3"))
    return os.path.join(os.path.expanduser("~"), ".orion", "logs", "fred3_gui_%s.log" % safe)


def display_environment(env: Dict[str, str]) -> Dict[str, str]:
    """A bridge started from a service or over SSH has no display variables, and
    a Qt program then exits at once. Point it at the desktop session of the same
    user, the way a terminal on that desktop would be. Linux only; a value that
    is already set is never replaced."""
    if not sys.platform.startswith("linux") or env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        return {}
    added: Dict[str, str] = {}
    runtime = env.get("XDG_RUNTIME_DIR") or "/run/user/%d" % getattr(os, "getuid", lambda: 0)()
    if os.path.isdir(runtime):
        if not env.get("XDG_RUNTIME_DIR"):
            added["XDG_RUNTIME_DIR"] = runtime
        try:
            sockets = sorted(n for n in os.listdir(runtime)
                             if n.startswith("wayland-") and not n.endswith(".lock"))
        except OSError:
            sockets = []
        if sockets:
            added["WAYLAND_DISPLAY"] = sockets[0]
            return added
    added["DISPLAY"] = ":0"
    return added


class GuiLauncher:
    def __init__(self, command: str = "", cwd: str = "", log_path: str = ""):
        self.command = str(command or "").strip()
        self.cwd = str(cwd or "").strip()
        self.log_path = log_path
        self._proc: Optional[subprocess.Popen] = None
        self._started_mono = 0.0
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.command)

    def argv(self) -> List[str]:
        try:
            parts = shlex.split(self.command, posix=(os.name != "nt"))
        except ValueError as exc:
            raise LauncherError("gui_command cannot be parsed (%s): %r" % (exc, self.command)) from None
        if os.name == "nt":                         # non-posix split keeps the quotes
            parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
        if not parts:
            raise LauncherError("gui_command is empty")
        return parts

    def running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def info(self) -> Dict[str, Any]:
        with self._lock:
            proc = self._proc
            out: Dict[str, Any] = {"launch_configured": self.configured,
                                   "started_by_this_bridge": proc is not None}
            if proc is not None:
                code = proc.poll()
                out["pid"] = proc.pid
                out["process_running"] = code is None
                if code is None:
                    out["running_for_s"] = round(time.monotonic() - self._started_mono, 1)
                else:
                    out["exit_code"] = code
        return out

    def start(self) -> Dict[str, Any]:
        if not self.configured:
            raise LauncherError("no gui_command in this device's configuration")
        argv = self.argv()
        cwd = self.cwd or None
        if cwd and not os.path.isdir(cwd):
            raise LauncherError("gui_cwd is not a folder on this computer: %r" % cwd)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return {"started": False, "pid": self._proc.pid}
            env = dict(os.environ)
            added = display_environment(env)
            env.update(added)
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            log = open(self.log_path, "ab")
            log.write(("\n--- %s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), self.command)).encode("utf-8"))
            log.flush()
            options: Dict[str, Any] = {}
            if os.name == "nt":
                options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                options["start_new_session"] = True
            try:
                self._proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                              stdout=log, stderr=subprocess.STDOUT, **options)
            except OSError as exc:
                raise LauncherError("could not start %r: %s" % (argv[0], exc)) from None
            finally:
                log.close()                         # the child has its own handle
            self._started_mono = time.monotonic()
            return {"started": True, "pid": self._proc.pid, "display_variables_set": sorted(added)}

    def exit_code(self) -> Optional[int]:
        with self._lock:
            return None if self._proc is None else self._proc.poll()

    def stop(self, wait_s: float = STOP_WAIT_S) -> Dict[str, Any]:
        """Ask the GUI to close (it stops every actuator and saves on SIGTERM),
        and only kill it if it does not."""
        with self._lock:
            proc = self._proc
        if proc is None:
            raise LauncherError("this bridge did not start the GUI, so it cannot close it")
        if proc.poll() is not None:
            return {"closed": True, "was_running": False, "exit_code": proc.returncode}
        proc.terminate()
        try:
            proc.wait(wait_s)
            return {"closed": True, "was_running": True, "exit_code": proc.returncode, "forced": False}
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(3.0)
            except subprocess.TimeoutExpired:
                return {"closed": False, "was_running": True, "forced": True}
            return {"closed": True, "was_running": True, "exit_code": proc.returncode, "forced": True}

    def log_tail(self) -> str:
        try:
            with open(self.log_path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - LOG_TAIL_BYTES))
                return fh.read().decode("utf-8", "replace").strip()
        except OSError:
            return ""
