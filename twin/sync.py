"""Keeps the twin synchronized with the real FrED, row by row: the same code for a recorded session and a live one.

ShadowTwin runs two copies of FrEDTwin on the run inputs read from the device rows (data_retrieval.py columns):
  free    driven only by the inputs (setpoints, gains, loop modes, feed, fan). real - free is the residual: it grows
          when the machine stops behaving like the model (a fault, a drift)
  synced  the same, plus a DiameterObserver that pulls its spinline towards the IG-028 measurement, so it follows the
          machine at every timestamp and can predict ahead from the current state

Run inputs are taken from each row as compare_json.derive does for a session (row_inputs). Numeric settings are applied
once they have held for `debounce_s` (the GUI spinboxes apply every intermediate value while typing); loop modes at once.
The twin clock is the device clock: the twins advance to each row's t_s, never to the PC's wall clock.

    shadow = ShadowTwin()
    for row in rows:                      # dicts with data_retrieval.py columns
        out = shadow.advance(row)         # twin columns at row["t_s"]
"""
import math

from twin.pipeline.twin import FrEDTwin

GAINS = ("temperature_kp", "temperature_ki", "temperature_kd", "motor_kp", "motor_ki", "motor_kd")
NUMERIC = ("temperature_setpoint", "rpm_setpoint", "diameter_setpoint", "feed_rpm", "fan_pwm", "heater_pwm", "motor_pwm") + GAINS
FIRST_COLUMN = {"temperature_setpoint": ("target_temperature_C", "temperature_setpoint"),
                "rpm_setpoint": ("motor_setpoint_rpm", "rpm_setpoint"),
                "diameter_setpoint": ("target_diameter_mm", "diameter_setpoint"),
                "feed_rpm": ("extrusion_motor_rpm", "feed_rpm"), "fan_pwm": ("fan_duty_pct", "fan_duty")}

# twin row -> output column (device names; the caller adds the _twin / _sync suffix)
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
    """Run inputs the GUI held at this row (same rules as compare_json.derive for a data_retrieval session)."""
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
    """Turns the per-row inputs into changes for FrEDTwin.apply(): modes at once, numbers after debounce_s unchanged."""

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
            if key not in NUMERIC or not self.applied or self.debounce_s <= 0:   # modes, and the initial state, at once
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
    """Pulls the spinline of a twin towards the measured diameter.

    Every update with fiber on both sides (IG above min_ig, twin drawing):
        e = d_measured - d_twin
        d_twin  += dt / tau_fast * e                     fast: the twin follows the fluctuations within seconds
        k_sync  += dt / tau_slow * k_sync * e / d_twin    slow: learns the level offset (multiplies the spinline target)
    k_sync is kept in [k_min, k_max]. With no fiber on either side nothing is corrected (k_sync is kept for the next fiber).
    """

    def __init__(self, tau_fast=3.0, tau_slow=120.0, k_min=0.5, k_max=2.0, min_ig=0.1, min_twin=0.05):
        self.tau_fast, self.tau_slow, self.k_min, self.k_max = tau_fast, tau_slow, k_min, k_max
        self.min_ig, self.min_twin = min_ig, min_twin
        self.innovation = float("nan")

    def update(self, twin, measured, dt):
        spinline = twin.blocks["spinline"]
        d = spinline.state["d"]
        self.innovation = float("nan")
        if measured is None or measured < self.min_ig or d < self.min_twin:
            return
        e = measured - d
        self.innovation = e
        spinline.state["d"] = d + min(dt / self.tau_fast, 1.0) * e
        k = spinline.params["k_sync"]
        k += min(dt / self.tau_slow, 1.0) * k * e / max(d, self.min_twin)
        spinline.params["k_sync"] = min(max(k, self.k_min), self.k_max)


class _Runner:
    """One FrEDTwin advanced on demand: rows are pulled from iter_rows() until the twin reaches a given time."""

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


class ShadowTwin:
    """Free + synced twins following device rows. measured_column is the diameter the observer trusts (the IG-028)."""

    def __init__(self, machine="mit", seed=1, t_end=6 * 3600.0, debounce_s=2.0, measured_column="ig_mm_mean_window",
                 ig_lag_s=0.0, observer=None, model=None, physics="model"):
        self.kwargs = {"machine": machine, "seed": seed, "t_end": t_end, "fail_hold": float("inf"), "model": model,
                       "physics": physics}
        self.inputs = InputTracker(debounce_s)
        self.measured_column, self.ig_lag_s = measured_column, ig_lag_s
        self.observer = observer or DiameterObserver()
        self.free = self.synced = None
        self.t0 = None
        self.t_prev = None
        self.first_closed = None
        self._lagged = []   # (t, measured) waiting ig_lag_s before reaching the observer

    def _start(self, row, t):
        T0 = num(row, "temperature_filtered_C", "measured_temperature")
        T0 = T0 if T0 is not None and T0 > 5.0 else None
        self.free = _Runner(FrEDTwin(initial_temperature=T0, **self.kwargs))
        self.synced = _Runner(FrEDTwin(initial_temperature=T0, **self.kwargs))
        self.t0 = t

    def advance(self, row):
        """Applies the row's inputs, advances both twins to the row time and corrects the synced one. Returns the
        twin columns (suffix _twin for the free twin, _sync for the synced one) plus innovation and k_sync."""
        t_abs = num(row, "t_s")
        if t_abs is None:
            return {}
        if self.free is None:
            self._start(row, t_abs)
        t = t_abs - self.t0
        changes = self.inputs.changes(t, row_inputs(row))
        if changes.get("heater_mode") == "closed" and self.first_closed is None:
            self.first_closed = t_abs   # the GUI's first PID sample spans the time since program start (windup)
            for runner in (self.free, self.synced):
                runner.twin.temperature_loop.first_dt = t_abs
        for runner in (self.free, self.synced):
            if changes:
                runner.twin.apply(changes)
        free_row = self.free.advance_to(t)
        synced_row = self.synced.advance_to(t)
        dt = 0.0 if self.t_prev is None else max(t - self.t_prev, 0.0)
        self.t_prev = t
        measured = num(row, self.measured_column)
        if self.ig_lag_s > 0:   # the IG sees this fiber later: use the measurement that arrives ig_lag_s after
            self._lagged.append((t, measured))
            measured = None
            while self._lagged and self._lagged[0][0] <= t - self.ig_lag_s:
                measured = self._lagged.pop(0)[1]
        self.observer.update(self.synced.twin, measured, dt)
        out = {}
        for src, name in OUT.items():
            if free_row is not None and src in free_row:
                out[f"{name}_twin"] = float(free_row[src])
            if synced_row is not None and src in synced_row:
                out[f"{name}_sync"] = float(synced_row[src])
        out["fiber_diameter_mm_sync"] = float(self.synced.twin.blocks["spinline"].state["d"])   # after the correction
        out["k_sync"] = float(self.synced.twin.blocks["spinline"].params["k_sync"])
        out["innovation_mm"] = self.observer.innovation
        if measured is not None and measured >= self.observer.min_ig and "fiber_diameter_mm_twin" in out:
            out["residual_mm"] = measured - out["fiber_diameter_mm_twin"]
        if changes:
            out["changes"] = changes
        return out
