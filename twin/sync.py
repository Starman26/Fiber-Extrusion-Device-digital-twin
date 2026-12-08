"""Shadow twin that follows the real FrED row by row (recorded or live sessions).

ShadowTwin runs two FrEDTwin copies on the run inputs of each device row (columns named in twin/contract.json):
  free    inputs only; real - free is the residual
  synced  plus the observers of twin/graph.py: the real thermistor, encoder and diameter correct the heater (T, K2),
          the motor (rpm, K) and the spinline (d, k_sync); followed actuators run on the real duty

Numeric inputs apply after holding for debounce_s, loop modes at once. Twin time is the device clock (row t_s).

    shadow = ShadowTwin()
    for row in rows:
        out = shadow.advance(row)
"""
from twin.contract import CONTRACT, num
from twin.faults.catalog import TwinFaults
from twin.graph import OBSERVERS
from twin.observers import DiameterObserver
from twin.pipeline.twin import FrEDTwin

# Column names come from twin/contract.json (twin/contract.py); these names are kept for the code that reads them.
GAINS = CONTRACT.gains
NUMERIC = CONTRACT.numeric
FIRST_COLUMN = {key: columns for key, columns in CONTRACT.inputs.items()}
# twin signal -> device column name; advance() adds _twin / _sync
OUT = {signal: column for signal, column in CONTRACT.outputs.items()}


def row_inputs(row):
    """Run inputs held by the GUI at this row (same rules as compare_json.derive): twin/contract.json."""
    want = {name: CONTRACT.mode(row, name) for name in CONTRACT.modes}
    for key, cols in CONTRACT.open_loop.items():
        if want.get(key.replace("_pwm", "_mode")) == "open":
            v = num(row, *cols)
            want[key] = 0.0 if v is None else v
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


# Session CSV column "phase" (apps/fred3/python/twin/control.py, fred-device-mod/twin_control.py). Diameter is predicted and synced only in extrusion_ok.
PHASE_OK = CONTRACT.phase_ok

# real sensor columns by the twin signal they measure (fiber_diameter: ShadowTwin.measured_column)
MEASURED = CONTRACT.measured
# real duty columns the synced twin follows; each observer says which actuator it needs on the real duty (Observer.needs)
FOLLOW = CONTRACT.follow
# Followed by default, per machine (twin/contract.json "machines"). MIT: heater only; with the real spooler duty the
# motor model drops out in its dead zone (u_min 15 %, identified from rest) while the real motor keeps turning
# (run 2026-11-11: rpm RMSE 8.9 vs 4.7 free). v3, fred3: none (the stock ESP32 STATUS duty is not valid in closed loop).
DEFAULT_FOLLOW = {machine: CONTRACT.default_follow(machine) for machine in CONTRACT.machines}
INNOVATION = CONTRACT.innovation


class ShadowTwin:
    """Free and synced twins following device rows.

    measured_column: diameter the observer syncs to (camera, diameter_mm). extra_column (IG-028): residual_extra_mm only.
    observers: names from twin.graph.OBSERVERS active on the synced twin. observer: the diameter one, if customized.
    follow: actuators of the synced plant that run on the measured duty (FOLLOW columns) instead of the twin's own
    loop output; a parameter (K2, K) learns only while the actuator its observer needs (Observer.needs) is followed,
    otherwise the observer corrects the state alone. True: all, False: none, or names from FOLLOW. Default: DEFAULT_FOLLOW of the machine.
    """

    def __init__(self, machine="mit", seed=1, t_end=float("inf"), debounce_s=2.0, measured_column=CONTRACT.diameter_column(),
                 ig_lag_s=0.0, observer=None, model=None, physics="model", extra_column=CONTRACT.diameter_column("ig"),
                 observers=OBSERVERS, follow=None):
        self.kwargs = {"machine": machine, "seed": seed, "t_end": t_end, "fail_hold": float("inf"), "model": model,
                       "physics": physics}
        self.inputs = InputTracker(debounce_s)
        self.measured_column, self.ig_lag_s = measured_column, ig_lag_s
        self.extra_column = extra_column if extra_column != measured_column else None
        self.phase_prev = None
        self.observer = observer or DiameterObserver()
        self.observers = tuple(observers)
        self.follow = (DEFAULT_FOLLOW.get(machine, ()) if follow is None else tuple(FOLLOW) if follow is True
                       else () if follow is False else tuple(follow))
        self.fault_prev = False
        self.free = self.synced = None
        self.t0 = None
        self.t_prev = None
        self.first_closed = None
        self._lagged = []   # (t, measured) delayed by ig_lag_s

    def _start(self, row, t):
        T0 = num(row, *CONTRACT.initial_temperature)
        T0 = T0 if T0 is not None and T0 > 5.0 else None
        self.free = _Runner(FrEDTwin(initial_temperature=T0, **self.kwargs))
        self.synced = _Runner(FrEDTwin(initial_temperature=T0, observers=self.observers, **self.kwargs))
        if "diameter" in self.observers:
            self.synced.twin.graph.set_observer("diameter", self.observer)
        self.faults = TwinFaults([self.free.twin, self.synced.twin])
        self.t0 = t

    def _changed(self, t):
        for observer in self.synced.twin.graph.observers.values():
            observer.changed(t)
        self.observer.changed(t)

    def advance(self, row):
        """Apply row inputs, advance both twins to the row time, correct the synced one.

        Returns twin columns (_twin free, _sync synced), innovation_mm and k_sync."""
        t_abs = num(row, CONTRACT.time)
        if t_abs is None:
            return {}
        if self.free is None:
            self._start(row, t_abs)
        t = t_abs - self.t0
        changes = self.inputs.changes(t, row_inputs(row))
        if changes.get("heater_mode") == "closed" and self.first_closed is None and self.kwargs["machine"] == "mit":
            self.first_closed = t_abs   # GUI windup: first PID sample spans the time since program start
            first_dt = t_abs if t_abs > 0.1 else None   # avoid dt = 0 in the first derivative
            for runner in (self.free, self.synced):
                runner.twin.temperature_loop.first_dt = first_dt
        if changes:
            for runner in (self.free, self.synced):
                runner.twin.apply(changes)
            if any(k != "label" for k in changes):
                self._changed(t)
        if CONTRACT.fault_twin in row:
            self.faults.set(str(row.get(CONTRACT.fault_twin) or ""))
        # freeze the learned parameters during any fault, re-settle after it ends
        fault_now = bool(row.get(CONTRACT.fault_twin) or row.get(CONTRACT.fault_column))
        if self.fault_prev and not fault_now:
            self._changed(t)
        self.fault_prev = fault_now
        graph = self.synced.twin.graph
        followed = CONTRACT.followed(row, self.follow)
        self.synced.twin.controller.follow = followed
        self.observer.hold = fault_now
        for observer in graph.observers.values():
            needs = getattr(observer, "needs", None)
            observer.hold = fault_now or (needs is not None and followed.get(needs) is None)
        free_row = self.free.advance_to(t)
        synced_row = self.synced.advance_to(t)
        dt = 0.0 if self.t_prev is None else max(t - self.t_prev, 0.0)
        self.t_prev = t
        # no phase column: not gated
        phase = str(row.get(CONTRACT.phase_column) or "") if CONTRACT.phase_column in row else None
        fiber_ok = phase is None or phase == PHASE_OK
        if phase is not None and fiber_ok and self.phase_prev != PHASE_OK:
            self._changed(t)    # re-settle from extrusion_ok
        self.phase_prev = phase
        measured = num(row, self.measured_column)
        if self.ig_lag_s > 0:   # sensor sees this fiber ig_lag_s later
            self._lagged.append((t, measured))
            measured = None
            while self._lagged and self._lagged[0][0] <= t - self.ig_lag_s:
                measured = self._lagged.pop(0)[1]
        measurements = CONTRACT.measurements(row)
        measurements["fiber_diameter"] = measured if fiber_ok else None
        graph.correct(measurements, dt, t)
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
        for name, observer in graph.observers.items():
            if name in INNOVATION:
                column = f"{name}_{observer.param}"
                out[f"{column}_sync"] = float(graph.blocks[observer.block].params[observer.param])
                out[INNOVATION[name]] = observer.innovation
                out[f"{column}_learning"] = int(observer.learning)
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
