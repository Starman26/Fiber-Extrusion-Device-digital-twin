"""A fault experiment as one request: baseline, fault, recovery, and what changed.

Injecting a fault by hand takes an agent a dozen calls with waits in between
(read, enable, inject, poll, clear, poll, compare). The whole sequence runs
here, in a thread of the bridge, at the machine's own 10 Hz, and the agent
gets one summary. It starts with ``start_fault_scenario`` and is read with
``fault_scenario_status``, because a scenario can last minutes and a single
bridge request cannot.

The runner owns nothing dangerous: it calls the same handler functions the
individual actions use (permission, inject, clear), so every machine-side
rule still applies, and whatever happens it ends by clearing the fault.

Standard library only.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

# What is compared between the three windows: get_status field names.
SIGNALS = ("temperature_C", "heater_duty_pct", "spooler_rpm", "spooler_duty_pct", "extruder_rpm",
           "fan_duty_pct", "diameter_camera_mm", "diameter_ig_mm")
STEPS = ("baseline", "fault", "recovery")


def summarize(rows: List[Dict[str, Any]], field_value: Callable[[Dict[str, Any], str], Any]) -> Dict[str, Any]:
    """mean / min / max per signal over rows; a signal with no numbers is left out."""
    out: Dict[str, Any] = {"samples": len(rows)}
    for name in SIGNALS:
        values = []
        for row in rows:
            v = field_value(row, name)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                values.append(float(v))
        if values:
            out[name] = {"mean": round(sum(values) / len(values), 4),
                         "min": round(min(values), 4), "max": round(max(values), 4)}
    return out


def changes(base: Dict[str, Any], other: Dict[str, Any]) -> Dict[str, Any]:
    """Mean of each signal in `other` minus its mean in `base`."""
    out: Dict[str, Any] = {}
    for name in SIGNALS:
        if isinstance(base.get(name), dict) and isinstance(other.get(name), dict):
            delta = other[name]["mean"] - base[name]["mean"]
            entry: Dict[str, Any] = {"delta": round(delta, 4)}
            if abs(base[name]["mean"]) > 1e-9:
                entry["percent"] = round(100.0 * delta / abs(base[name]["mean"]), 1)
            out[name] = entry
    return out


class FaultScenario:
    """One run. Create, start(), then read snapshot() from any thread."""

    def __init__(self, *, fault: str, baseline_s: float, fault_s: float, recovery_s: float,
                 inject: Callable[[float], Dict[str, Any]], clear: Callable[[], Any],
                 rows_since: Callable[[float], List[Dict[str, Any]]],
                 field_value: Callable[[Dict[str, Any], str], Any],
                 active_fault: Callable[[], Optional[str]],
                 before: Optional[Callable[[], Dict[str, Any]]] = None,
                 after: Optional[Callable[[], Any]] = None,
                 label: Optional[Callable[[str], Any]] = None):
        self.fault = fault
        self.durations = {"baseline": float(baseline_s), "fault": float(fault_s), "recovery": float(recovery_s)}
        self._inject, self._clear = inject, clear
        self._rows_since, self._field_value, self._active_fault = rows_since, field_value, active_fault
        self._before, self._after, self._label = before, after, label
        self._lock = threading.Lock()
        self._abort = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "state": "starting", "fault": fault, "step": None, "step_elapsed_s": 0.0,
            "plan_s": dict(self.durations), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "windows": {}, "notes": [],
        }
        self._step_started = 0.0

    # ── public ────────────────────────────────────────────────────────────────

    def start(self) -> "FaultScenario":
        self._thread = threading.Thread(target=self._run, name="fred3-fault-scenario", daemon=True)
        self._thread.start()
        return self

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def abort(self, reason: str) -> None:
        with self._lock:
            if self._state["state"] in ("starting", "running"):
                self._state["abort_reason"] = reason
        self._abort.set()

    def join(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
                   for k, v in self._state.items()}
            if out["state"] == "running" and out["step"]:
                out["step_elapsed_s"] = round(time.monotonic() - self._step_started, 1)
                total = sum(self.durations.values())
                done = sum(self.durations[s] for s in STEPS[:STEPS.index(out["step"])])
                out["remaining_s"] = round(max(0.0, total - done - out["step_elapsed_s"]), 1)
        return out

    # ── the run ───────────────────────────────────────────────────────────────

    def _set(self, **changes_: Any) -> None:
        with self._lock:
            self._state.update(changes_)

    def _note(self, text: str) -> None:
        with self._lock:
            self._state["notes"].append(text)

    def _window(self, step: str, check: Optional[Callable[[], Optional[str]]] = None) -> Tuple[bool, List[Dict]]:
        """Wait out one step. Returns (completed, rows of that window)."""
        seconds = self.durations[step]
        start = time.monotonic()
        with self._lock:
            self._state["step"] = step
            self._step_started = start
        if self._label is not None:
            try:
                self._label("fault scenario %s: %s" % (self.fault, step))
            except Exception:
                pass                                    # a label is never worth failing for
        completed = True
        while time.monotonic() - start < seconds:
            if self._abort.wait(0.2):
                completed = False
                break
            if check is not None:
                problem = check()
                if problem:
                    self._note(problem)
                    completed = False
                    break
        rows = self._rows_since(time.monotonic() - start)
        with self._lock:
            self._state["windows"][step] = summarize(rows, self._field_value)
        return completed, rows

    def _run(self) -> None:
        injected = False
        try:
            self._set(state="running")
            if self._before is not None:
                self._set(prepared=self._before())
            if self.durations["baseline"] > 0:
                ok, _ = self._window("baseline")
                if not ok:
                    return self._finish("aborted")
            if self._abort.is_set():
                return self._finish("aborted")

            with self._lock:                            # the fault step starts when the fault is asked for
                self._state["step"] = "fault"
                self._step_started = time.monotonic()
            self._set(injection=self._inject(self.durations["fault"] + 5.0))
            injected = True

            def still_active() -> Optional[str]:
                return None if self._active_fault() == self.fault else (
                    "the machine ended the fault before the planned time (see last_fault_ended in get_status)")
            # the first rows after the ack may predate the fault: give telemetry a moment before checking
            grace_until = time.monotonic() + 2.0
            ok, _ = self._window("fault", lambda: None if time.monotonic() < grace_until else still_active())

            try:
                self._clear()
            except Exception as exc:
                self._note("clearing the fault failed: %s" % exc)
            injected = False
            if not ok:
                return self._finish("aborted" if self._abort.is_set() else "ended_early")

            if self.durations["recovery"] > 0:
                ok, _ = self._window("recovery")
                if not ok:
                    return self._finish("aborted")
            self._finish("done")
        except Exception as exc:
            code = getattr(exc, "error_code", "") or type(exc).__name__
            self._set(error={"error_code": code, "message": str(exc)})
            self._finish("failed")
        finally:
            if injected:
                try:
                    self._clear()
                except Exception:
                    pass                                # the machine's own watchdog ends it

    def _finish(self, state: str) -> None:
        if self._after is not None:
            try:
                self._after()
            except Exception as exc:
                self._note("could not restore the permission: %s" % exc)
        with self._lock:
            windows = self._state["windows"]
            result: Dict[str, Any] = {}
            if "baseline" in windows and "fault" in windows:
                result["fault_vs_baseline"] = changes(windows["baseline"], windows["fault"])
            if "baseline" in windows and "recovery" in windows:
                result["recovery_vs_baseline"] = changes(windows["baseline"], windows["recovery"])
            self._state.update(state=state, step=None, result=result,
                               finished_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
            self._state.pop("remaining_s", None)
