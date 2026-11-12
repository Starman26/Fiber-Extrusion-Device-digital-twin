"""Shadow twin that follows the real FrED row by row (recorded or live sessions).

ShadowTwin runs two FrEDTwin copies on the run inputs of each device row (data_retrieval.py columns):
  free    inputs only; real - free is the residual
  synced  plus a DiameterObserver on the spinline

Numeric inputs apply after holding for debounce_s, loop modes at once. Twin time is the device clock (row t_s).

    shadow = ShadowTwin()
    for row in rows:
        out = shadow.advance(row)
"""
import math

from twin.pipeline.twin import FrEDTwin

GAINS = ("temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd")
NUMERIC = ("temperature_setpoint", "rpm_setpoint", "diameter_setpoint", "feed_rpm", "fan_pwm", "heater_pwm", "motor_pwm") + GAINS
FIRST_COLUMN = {"temperature_setpoint": ("target_temperature_C", "temperature_setpoint"),
                "rpm_setpoint": ("motor_setpoint_rpm", "rpm_setpoint"),
                "diameter_setpoint": ("target_diameter_mm", "diameter_setpoint"),
                "feed_rpm": ("extrusion_motor_rpm", "feed_rpm"), "fan_pwm": ("fan_duty_pct", "fan_duty")}

# twin signal -> device column name; advance() adds _twin / _sync
OUT = {"measured_temperature": "temperature_filtered_C", "measured_rpm": "spooler_rpm", "heater_pwm": "heater_duty_pct",
       "motor_pwm": "spooler_duty_pct", "fiber_diameter": "fiber_diameter_mm", "flow_rate": "flow_rate_mm3_s",
       "take_up_speed": "take_up_speed_mm_s"}


def num(row, *names):
    for n in names:
        v = row.get(n)
        if v is None or v == "":
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if not math.isnan(v):
            return v
    return None


def row_inputs(row):
    """Run inputs held by the GUI at this row (same rules as compare_json.derive)."""
    h_mode = "closed" if num(row, "device_started") else ("open" if num(row, "heater_open_loop_enabled") else "off")
    m_mode = "closed" if num(row, "dc_motor_close_loop_enabled") else ("open" if num(row, "dc_motor_open_loop_enabled") else "off")
    want = {"heater_mode": h_mode, "motor_mode": m_mode}
    if h_mode == "open":
        v = num(row, "heater_open_loop_pwm_pct", "heater_duty_pct")
        want["heater_pwm"] = 0.0 if v is None else v
    if m_mode == "open":
        v = num(row, "dc_motor_open_loop_pwm_pct")
        want["motor_pwm"] = 0.0 if v is None else v
    for key, cols in FIRST_COLUMN.items():
        v = num(row, *cols)
        if v is not None:
            want[key] = v
    for key in GAINS:
        v = num(row, key)
        if v is not None and v > 0:
            want[key] = v
    return want


class InputTracker:
    """Per-row inputs to FrEDTwin.apply() changes: modes at once, numbers after debounce_s unchanged."""

    def __init__(self, debounce_s=2.0):
        self.debounce_s = debounce_s
        self.applied = {}
        self.pending = {}     # key -> (value, first time seen)

    def changes(self, t, want):
        out = {}
        for key, value in want.items():
            if self.applied.get(key) == value:
                self.pending.pop(key, None)
                continue
            if key not in NUMERIC or not self.applied or self.debounce_s <= 0:   # modes and first row: immediate
                out[key] = value
                continue
            seen = self.pending.get(key)
            if seen is None or seen[0] != value:
                self.pending[key] = (value, t)
            elif t - seen[1] >= self.debounce_s:
                out[key] = value
        for key in out:
            self.pending.pop(key, None)
        self.applied.update(out)
        return out


class DiameterObserver:
    """Pulls a twin's spinline towards the measured diameter.

    With fiber on both sides (measured >= min_ig, twin d >= min_twin):
        e = d_measured - d_twin
        d_twin += dt / tau_fast * e
        k_sync += dt / tau_slow * k_sync * e / d_twin    clamped to [k_min, k_max]
    k_sync learns only settle_s after the last input change and after fiber appears, and not while hold is set.
    """

    def __init__(self, tau_fast=3.0, tau_slow=120.0, k_min=0.5, k_max=2.0, min_ig=0.1, min_twin=0.05, settle_s=120.0):
        self.tau_fast, self.tau_slow, self.k_min, self.k_max = tau_fast, tau_slow, k_min, k_max
        self.min_ig, self.min_twin, self.settle_s = min_ig, min_twin, settle_s
        self.innovation = float("nan")
        self.t_change = None        # last run-input change
        self.t_fiber = None         # start of fiber on both sides
        self.learning = False
        self.hold = False           # freeze k_sync during faults

    def changed(self, t):
        self.t_change = t

    def update(self, twin, measured, dt, t=None):
        spinline = twin.blocks["spinline"]
        d = spinline.state["d"]
        self.innovation = float("nan")
        self.learning = False
        if measured is None or measured < self.min_ig or d < self.min_twin:
            self.t_fiber = None
            return
        if self.t_fiber is None:
            self.t_fiber = t
        e = measured - d
        self.innovation = e
        spinline.state["d"] = d + min(dt / self.tau_fast, 1.0) * e
        settled = t is None or ((self.t_change is None or t - self.t_change >= self.settle_s)
                                and t - self.t_fiber >= self.settle_s)
        if settled and not self.hold:
            self.learning = True
            k = spinline.params["k_sync"]
            k += min(dt / self.tau_slow, 1.0) * k * e / max(d, self.min_twin)
            spinline.params["k_sync"] = min(max(k, self.k_min), self.k_max)


class _Runner:
    """FrEDTwin advanced on demand by pulling rows from iter_rows()."""

    def __init__(self, twin):
        self.twin = twin
        self.rows = twin.iter_rows()
        self.last = None

    def advance_to(self, t):
        while self.last is None or self.last["t"] < t - 1e-9:
            nxt = next(self.rows, None)
            if nxt is None:
                break
            self.last = nxt
        return self.last


# Session CSV column "phase" (fred-device-mod/twin_control.py). Diameter is predicted and synced only in extrusion_ok.
PHASE_OK = "extrusion_ok"

# Column "fault_twin" names the catalog fault to apply to both twins.
from twin.faults.catalog import TwinFaults


class ShadowTwin:
    """Free and synced twins following device rows.

    measured_column: diameter the observer syncs to (camera, diameter_mm). extra_column (IG-028): residual_extra_mm only.
    """

    def __init__(self, machine="mit", seed=1, t_end=6 * 3600.0, debounce_s=2.0, measured_column="diameter_mm",
                 ig_lag_s=0.0, observer=None, model=None, physics="model", extra_column="ig_mm_mean_window"):
        self.kwargs = {"machine": machine, "seed": seed, "t_end": t_end, "fail_hold": float("inf"), "model": model,
                       "physics": physics}
        self.inputs = InputTracker(debounce_s)
        self.measured_column, self.ig_lag_s = measured_column, ig_lag_s
        self.extra_column = extra_column if extra_column != measured_column else None
        self.phase_prev = None
        self.observer = observer or DiameterObserver()
        self.free = self.synced = None
        self.t0 = None
        self.t_prev = None
        self.first_closed = None
        self._lagged = []   # (t, measured) delayed by ig_lag_s

    def _start(self, row, t):
        T0 = num(row, "temperature_filtered_C", "measured_temperature")
        T0 = T0 if T0 is not None and T0 > 5.0 else None
        self.free = _Runner(FrEDTwin(initial_temperature=T0, **self.kwargs))
        self.synced = _Runner(FrEDTwin(initial_temperature=T0, **self.kwargs))
        self.faults = TwinFaults([self.free.twin, self.synced.twin])
        self.t0 = t

    def advance(self, row):
        """Apply row inputs, advance both twins to the row time, correct the synced one.

        Returns twin columns (_twin free, _sync synced), innovation_mm and k_sync."""
        t_abs = num(row, "t_s")
        if t_abs is None:
            return {}
        if self.free is None:
            self._start(row, t_abs)
        t = t_abs - self.t0
        changes = self.inputs.changes(t, row_inputs(row))
        if changes.get("heater_mode") == "closed" and self.first_closed is None:
            self.first_closed = t_abs   # GUI windup: first PID sample spans the time since program start
            first_dt = t_abs if t_abs > 0.1 else None   # avoid dt = 0 in the first derivative
            for runner in (self.free, self.synced):
                runner.twin.temperature_loop.first_dt = first_dt
        if changes:
            for runner in (self.free, self.synced):
                runner.twin.apply(changes)
            if any(k != "label" for k in changes):
                self.observer.changed(t)
        if "fault_twin" in row:
            self.faults.set(str(row.get("fault_twin") or ""))
        # freeze k_sync during any fault, re-settle after it ends
        fault_now = bool(row.get("fault_twin") or row.get("fault"))
        if self.observer.hold and not fault_now:
            self.observer.changed(t)
        self.observer.hold = fault_now
        free_row = self.free.advance_to(t)
        synced_row = self.synced.advance_to(t)
        dt = 0.0 if self.t_prev is None else max(t - self.t_prev, 0.0)
        self.t_prev = t
        # no phase column: not gated
        phase = str(row.get("phase") or "") if "phase" in row else None
        fiber_ok = phase is None or phase == PHASE_OK
        if phase is not None and fiber_ok and self.phase_prev != PHASE_OK:
            self.observer.changed(t)    # re-settle from extrusion_ok
        self.phase_prev = phase
        measured = num(row, self.measured_column)
        if self.ig_lag_s > 0:   # sensor sees this fiber ig_lag_s later
            self._lagged.append((t, measured))
            measured = None
            while self._lagged and self._lagged[0][0] <= t - self.ig_lag_s:
                measured = self._lagged.pop(0)[1]
        self.observer.update(self.synced.twin, measured if fiber_ok else None, dt, t)
        out = {}
        for src, name in OUT.items():
            if free_row is not None and src in free_row:
                out[f"{name}_twin"] = float(free_row[src])
            if synced_row is not None and src in synced_row:
                out[f"{name}_sync"] = float(synced_row[src])
        out["fiber_diameter_mm_sync"] = float(self.synced.twin.blocks["spinline"].state["d"])   # after the correction
        out["k_sync"] = float(self.synced.twin.blocks["spinline"].params["k_sync"])
        out["innovation_mm"] = self.observer.innovation
        out["k_learning"] = int(self.observer.learning)
        if measured is not None and measured >= self.observer.min_ig and "fiber_diameter_mm_twin" in out:
            out["residual_mm"] = measured - out["fiber_diameter_mm_twin"]
        extra = num(row, self.extra_column) if self.extra_column else None
        if extra is not None and extra >= self.observer.min_ig and "fiber_diameter_mm_twin" in out:
            out["residual_extra_mm"] = extra - out["fiber_diameter_mm_twin"]
        out["fiber_ok"] = int(fiber_ok)
        if not fiber_ok:    # no fiber: nothing to predict or compare
            for key in ("fiber_diameter_mm_twin", "fiber_diameter_mm_sync", "residual_mm", "residual_extra_mm"):
                out[key] = None
        if changes:
            out["changes"] = changes
        return out
