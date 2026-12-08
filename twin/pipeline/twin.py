"""FrEDTwin: runs the FrED twin graph (twin/graph.py) over time with run inputs, a schedule, faults and health."""
import itertools
import math
import random

import pandas as pd

from twin.control.machines import MACHINES, FRED3_PLANT_FILE, fred3_plant as _fred3_plant, profile as machine_profile
from twin.control.controllers import MODES
from twin.graph import build_graph
from twin.health import HealthIndex

BLOCKS = ("stepper", "nozzle", "heater", "thermistor", "motor", "encoder", "spool", "fans", "filament", "spinline", "camera")


def fred3_plant():
    return _fred3_plant(FRED3_PLANT_FILE)


# Run inputs settable by a schedule entry (the MIT GUI knobs).
SETTABLE = ("temperature_setpoint", "temperature_kp", "temperature_ki", "temperature_kd", "heater_mode", "heater_pwm",
            "rpm_setpoint", "motor_kp", "motor_ki", "motor_kd", "motor_mode", "motor_pwm",
            "feed_rpm", "fan_pwm", "diameter_setpoint", "label",
            "diameter_mode", "diameter_kp", "diameter_ki", "diameter_kd")


class FrEDTwin:
    """FrED digital twin: the graph of twin/graph.py (self.graph) plus run inputs, schedule, faults and health.

    machine: "mit" (default), "v3" or "fred3" (FrED 3.0: ESP32 loops in %, diameter loop on with diameter_mode
    "closed", diameter_gains). physics: "model" (twin/model_definition.py) or "handcoded" (twin/components).
    model: dict or JSON path overriding the definition file.
    Run inputs: setpoints, feed_rpm, fan_pwm, gains, first_dt (MIT windup, s), heater/motor mode ("closed", "open", "off")
    and pwm [%]. schedule: [{"t": s, "set": {...}}] with keys from SETTABLE.
    drive: recorded {"t", "heater_pwm", "motor_pwm"} [%] replayed with zero-order hold, bypassing the controllers.
    initial_temperature: warm start [degC]. diameter_sign, control_enable_t: V3.0 only.
    observers: names from twin.graph.OBSERVERS attached to the graph; they act when graph.correct() is called with
    real measurements (twin/sync.py does it for the synced twin).
    """

    def __init__(self, faults=(), seed=0, t_end=1800.0, dt=0.01, log_every=10, warmup=200.0,
                 control_enable_t=2.0, diameter_sign=-1.0, fail_hold=10.0,
                 diameter_setpoint=None, temperature_setpoint=None, rpm_setpoint=None, feed_rpm=None, fan_pwm=None,
                 temperature_gains=None, motor_gains=None, first_dt=None,
                 heater_mode="closed", heater_pwm=0.0, motor_mode="closed", motor_pwm=0.0, schedule=(),
                 drive=None, initial_temperature=None, machine="mit", physics="model", model=None,
                 diameter_mode="off", diameter_gains=None, observers=()):
        random.seed(seed)
        profile = machine_profile(machine)
        self.machine = machine
        self.faults, self.t_end, self.dt, self.log_every = list(faults), t_end, dt, log_every
        self.warmup, self.control_enable_t, self.fail_hold = warmup, control_enable_t, fail_hold
        sp = profile["setpoints"]
        d_sp = sp["diameter"] if diameter_setpoint is None else diameter_setpoint
        T_sp = sp["temperature"] if temperature_setpoint is None else temperature_setpoint
        rpm_sp = sp["rpm"] if rpm_setpoint is None else rpm_setpoint
        self.setpoints = {"diameter": d_sp, "temperature": T_sp, "rpm": rpm_sp}
        self.inputs = {"feed_rpm": sp["feed_rpm"] if feed_rpm is None else feed_rpm,
                       "fan_pwm": sp["fan_pwm"] if fan_pwm is None else fan_pwm}
        self.modes = {"heater_mode": heater_mode, "heater_pwm": heater_pwm, "motor_mode": motor_mode, "motor_pwm": motor_pwm,
                      "diameter_mode": diameter_mode}
        self.label = ""
        self.schedule = sorted((dict(entry) for entry in schedule), key=lambda e: e["t"])
        self._next_entry = 0
        self.drive = None
        if drive is not None:
            self.drive = {"t": [float(v) for v in drive["t"]],
                          "heater_pwm": [float(v) for v in drive.get("heater_pwm", [])],
                          "motor_pwm": [float(v) for v in drive.get("motor_pwm", [])]}
        self.graph = build_graph(machine=machine, physics=physics, model=model,
                                 plant=fred3_plant() if machine == "fred3" else {}, observers=observers,
                                 setpoints=self.setpoints, modes=self.modes, drive=self.drive,
                                 temperature_gains=temperature_gains, motor_gains=motor_gains, diameter_gains=diameter_gains,
                                 first_dt=first_dt, diameter_sign=diameter_sign, control_enable_t=control_enable_t)
        self.controller = self.graph.nodes["controller"]
        self.blocks = {name: self.graph.nodes[name] for name in BLOCKS}
        self.temperature_loop = self.controller.temperature_loop
        self.motor_loop = self.controller.motor_loop
        self.diameter_loop = self.controller.diameter_loop
        self.health_index = HealthIndex(d_sp=d_sp, T_sp=T_sp, T_max=T_sp + 10.0, **profile["health"])
        self.initial_temperature = initial_temperature
        if initial_temperature is not None:
            self._warm_start(float(initial_temperature))

    def _warm_start(self, T0):
        heater, thermistor, filament = self.blocks["heater"], self.blocks["thermistor"], self.blocks["filament"]
        for key in ("T", "T_tau"):
            if key in heater.state:
                heater.state[key] = T0
        if "filtered" in thermistor.state:
            thermistor.state["filtered"] = T0
        if "T_f" in filament.state:
            filament.state["T_f"] = T0
    # ------------------------------------------------------------------ run inputs
    def apply(self, changes: dict) -> None:
        """Set run inputs immediately."""
        ctl = self.controller
        for key, value in changes.items():
            if key not in SETTABLE:
                raise KeyError(f"'{key}' is not a run input; expected one of {SETTABLE}")
            if key == "label":
                self.label = str(value)
            elif key in ("heater_mode", "motor_mode", "diameter_mode"):
                if value not in MODES:
                    raise ValueError(f"{key} must be one of {MODES}")
                self.modes[key] = value
            elif key in ("heater_pwm", "motor_pwm"):
                self.modes[key] = float(value)
            elif key in ("feed_rpm", "fan_pwm"):
                self.inputs[key] = float(value)
            elif key == "temperature_setpoint":
                self.setpoints["temperature"] = float(value)
                self.temperature_loop.setpoint = float(value)
                self.health_index.T_sp, self.health_index.T_max = float(value), float(value) + 10.0
            elif key == "rpm_setpoint":
                self.setpoints["rpm"] = float(value)
                ctl.set_rpm_setpoint(float(value))
            elif key == "diameter_setpoint":
                self.setpoints["diameter"] = float(value)
                self.health_index.d_sp = float(value)
                if self.diameter_loop is not None:
                    self.diameter_loop.setpoint = float(value)
            elif key.startswith("temperature_"):
                ctl.set_gain(self.temperature_loop, key[len("temperature_"):], float(value))
            elif key.startswith("motor_"):
                ctl.set_gain(self.motor_loop, key[len("motor_"):], float(value))
            elif key.startswith("diameter_"):
                if ctl.DIAMETER_GAINS:
                    ctl.set_gain(self.diameter_loop, key[len("diameter_"):], float(value))

    def _apply_schedule(self, t):
        while self._next_entry < len(self.schedule) and self.schedule[self._next_entry]["t"] <= t + 1e-9:
            self.apply(self.schedule[self._next_entry].get("set", {}))
            self._next_entry += 1

    # ------------------------------------------------------------------ run
    def _step(self, t):
        self._apply_schedule(t)
        for fault in self.faults:
            fault.apply(self.blocks, t)
        s = self.graph.step({"t": t, **self.inputs}, self.dt)
        return {"t": t, "heater_pwm": s["heater_pwm"], "target_rpm": s["target_rpm"], "motor_pwm": s["motor_pwm"], **s}

    def _log_inputs(self):
        m = self.modes
        return {"temperature_setpoint": self.setpoints["temperature"], "rpm_setpoint": self.setpoints["rpm"],
                "diameter_setpoint": self.setpoints["diameter"], "heater_mode": m["heater_mode"], "heater_pwm_open": m["heater_pwm"],
                "motor_mode": m["motor_mode"], "motor_pwm_open": m["motor_pwm"], "label": self.label,
                **self.controller.logged_gains()}

    def iter_rows(self):
        """Yield one logged row every log_every steps; stop at t_end (never when it is infinite) or when the health
        hold trips (self.fail_t)."""
        T0 = self.blocks["heater"].params["T_amb"] if self.initial_temperature is None else float(self.initial_temperature)
        self.graph.set_feedback(measured_temperature=T0, measured_rpm=0.0, measured_diameter=0.0, fiber_diameter=0.0)
        self.fail_t, fail_streak = None, 0
        t = 0.0
        steps = itertools.count() if math.isinf(self.t_end) else range(int(round(self.t_end / self.dt)))
        for k in steps:
            y = self._step(t)
            margins = self.health_index.margins(y)
            hi = min(margins.values())
            if t > self.warmup:
                fail_streak = fail_streak + 1 if hi <= 0.0 else 0
                if fail_streak * self.dt >= self.fail_hold:
                    self.fail_t = t
            if k % self.log_every == 0:
                yield {**y, **self._log_inputs(), **margins, "HI": min(max(hi, 0.0), 1.0),
                       **{f"h_{name}_{p}": v for name, blk in self.blocks.items() for p, v in blk.health.items()}}
            if self.fail_t is not None:
                break
            t += self.dt

    def run(self, on_row=None) -> pd.DataFrame:
        rows = []
        for row in self.iter_rows():
            rows.append(row)
            if on_row is not None:
                on_row(row)
        df = pd.DataFrame(rows)
        df.attrs["fail_t"] = self.fail_t
        return df
