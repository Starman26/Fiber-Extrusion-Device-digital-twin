"""FrEDTwin: fixed wiring of components, control loops of the chosen machine, timed run inputs and fault injection."""
import bisect
import json
import random

import pandas as pd

from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)
from twin.components.expression_block import ExpressionBlock
from twin.model_io import load_model
from twin.control import SETPOINTS, TemperatureLoop, MotorLoop, DiameterLoop
from twin.control import SETPOINTS_MIT, TemperaturePID, SpoolerPID
from twin.health import HealthIndex

MACHINES = {
    # The MIT FrED of Work Station 8 (fred-device GUI on the Raspberry Pi): commands are duty cycles in %,
    # temperature and spooler PIDs with run-input gains, no diameter loop. Physics identified on this machine.
    "mit": {"setpoints": SETPOINTS_MIT, "sensors": {"thermistor": {"Ts": 0.1, "alpha": 0.1667}, "encoder": {"Ts": 0.1}},
            "health": {"heater_pwm_nom": 12.0, "heater_pwm_max": 100.0, "motor_pwm_nom": 35.0, "motor_pwm_max": 100.0}},
    # The Edu FrED V3.0 ESP32 firmware: PWM counts, cascade diameter -> rpm loop. Kept for comparison; its heater PWM
    # range (2-15 of 255) cannot drive the identified heater, so expect a cold hot-end with this profile.
    "v3": {"setpoints": {**SETPOINTS, "rpm": 30.0}, "sensors": {"thermistor": {"Ts": 0.2, "alpha": 0.3}, "encoder": {"Ts": 0.01}},
           "health": {"heater_pwm_nom": 8.0, "heater_pwm_max": 15.0, "motor_pwm_nom": 120.0, "motor_pwm_max": 255.0}},
}

# Run inputs that a schedule entry may set at a given time; the same knobs the MIT GUI exposes.
SETTABLE = ("temperature_setpoint", "temperature_kp", "temperature_ki", "temperature_kd", "heater_mode", "heater_pwm",
            "rpm_setpoint", "motor_kp", "motor_ki", "motor_kd", "motor_mode", "motor_pwm",
            "feed_rpm", "fan_pwm", "diameter_setpoint", "label")
MODES = ("closed", "open", "off")


class FrEDTwin:
    """machine: "mit" (default) or "v3" selects the control loops, sensor timing and health limits.

    physics: "model" (default) runs the equations of twin/model_definition.py as ExpressionBlocks;
    "handcoded" runs the reference implementation in twin/components. model: optional dict or JSON path
    overriding the definition file.

    Run inputs (constants): temperature_setpoint, diameter_setpoint, rpm_setpoint, feed_rpm, fan_pwm,
    temperature_gains, motor_gains, first_dt (MIT windup replica, seconds), heater_mode / heater_pwm and
    motor_mode / motor_pwm ("closed" PID, "open" fixed duty %, "off"). schedule: list of {"t": s, "set": {...}}
    applying any of SETTABLE at time t, like changing the GUI during a run; "label" names the step for the log.
    drive: {"t": [...], "heater_pwm": [...], "motor_pwm": [...]} recorded commands (duty %) replayed into the plant
    with zero-order hold, bypassing the controllers (plant-only validation). initial_temperature: starts the hot-end,
    its sensor and the filament at that temperature instead of ambient. diameter_sign and control_enable_t apply to
    the V3.0 cascade only.
    """

    def __init__(self, faults=(), seed=0, t_end=1800.0, dt=0.01, log_every=10, warmup=200.0,
                 control_enable_t=2.0, diameter_sign=-1.0, fail_hold=10.0,
                 diameter_setpoint=None, temperature_setpoint=None, rpm_setpoint=None, feed_rpm=None, fan_pwm=None,
                 temperature_gains=None, motor_gains=None, first_dt=None,
                 heater_mode="closed", heater_pwm=0.0, motor_mode="closed", motor_pwm=0.0, schedule=(),
                 drive=None, initial_temperature=None, machine="mit", physics="model", model=None):
        random.seed(seed)
        if machine not in MACHINES:
            raise ValueError(f"unknown machine '{machine}', expected one of {sorted(MACHINES)}")
        profile = MACHINES[machine]
        self.machine = machine
        self.faults, self.t_end, self.dt, self.log_every = list(faults), t_end, dt, log_every
        self.warmup, self.control_enable_t, self.fail_hold = warmup, control_enable_t, fail_hold
        self.blocks = {
            "stepper": FeedStepper(), "nozzle": Nozzle(), "heater": Heater(),
            "thermistor": Thermistor(**profile["sensors"]["thermistor"]),
            "motor": DCMotor(), "encoder": Encoder(**profile["sensors"]["encoder"]), "spool": Spool(), "fans": Fans(),
            "filament": FilamentTemperature(), "spinline": Spinline(), "camera": Camera(),
        }
        if isinstance(model, str):
            with open(model, encoding="utf-8") as fh:
                model = json.load(fh)
        if model is None and physics == "model":
            model = load_model()
        if model is not None:
            for definition in model["blocks"]:
                self.blocks[definition["id"]] = ExpressionBlock(definition)
        sp = profile["setpoints"]
        d_sp = sp["diameter"] if diameter_setpoint is None else diameter_setpoint
        T_sp = sp["temperature"] if temperature_setpoint is None else temperature_setpoint
        rpm_sp = sp["rpm"] if rpm_setpoint is None else rpm_setpoint
        self.setpoints = {"diameter": d_sp, "temperature": T_sp, "rpm": rpm_sp}
        self.inputs = {"feed_rpm": sp["feed_rpm"] if feed_rpm is None else feed_rpm,
                       "fan_pwm": sp["fan_pwm"] if fan_pwm is None else fan_pwm}
        self.modes = {"heater_mode": heater_mode, "heater_pwm": heater_pwm, "motor_mode": motor_mode, "motor_pwm": motor_pwm}
        self.label = ""
        self.schedule = sorted((dict(entry) for entry in schedule), key=lambda e: e["t"])
        self._next_entry = 0
        if machine == "mit":
            self.temperature_loop = TemperaturePID(setpoint=T_sp, first_dt=first_dt, **(temperature_gains or {}))
            self.motor_loop = SpoolerPID(setpoint=rpm_sp, **(motor_gains or {}))
            self.diameter_loop = None
        else:
            self.temperature_loop = TemperatureLoop(setpoint=T_sp)
            self.motor_loop = MotorLoop()
            self.diameter_loop = DiameterLoop(setpoint=d_sp, base_rpm=rpm_sp, sign=diameter_sign)
        self.health_index = HealthIndex(d_sp=d_sp, T_sp=T_sp, T_max=T_sp + 10.0, **profile["health"])
        self.drive = None
        if drive is not None:
            self.drive = {"t": [float(v) for v in drive["t"]],
                          "heater_pwm": [float(v) for v in drive.get("heater_pwm", [])],
                          "motor_pwm": [float(v) for v in drive.get("motor_pwm", [])]}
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

    def _driven(self, name, t):
        d = self.drive
        series = d[name]
        if not series:
            return 0.0
        k = bisect.bisect_right(d["t"], t) - 1
        return series[max(0, min(k, len(series) - 1))]

    # ------------------------------------------------------------------ run inputs
    def apply(self, changes: dict) -> None:
        """Sets run inputs now, as the operator would in the GUI."""
        for key, value in changes.items():
            if key not in SETTABLE:
                raise KeyError(f"'{key}' is not a run input; expected one of {SETTABLE}")
            if key == "label":
                self.label = str(value)
            elif key in ("heater_mode", "motor_mode"):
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
                if self.machine == "mit":
                    self.motor_loop.setpoint = float(value)
                else:
                    self.diameter_loop.pid.bias = float(value)
            elif key == "diameter_setpoint":
                self.setpoints["diameter"] = float(value)
                self.health_index.d_sp = float(value)
                if self.diameter_loop is not None:
                    self.diameter_loop.setpoint = float(value)
            elif key.startswith("temperature_"):
                self._set_gain(self.temperature_loop, key[len("temperature_"):], float(value))
            elif key.startswith("motor_"):
                self._set_gain(self.motor_loop, key[len("motor_"):], float(value))

    @staticmethod
    def _set_gain(loop, name, value):
        target = loop if hasattr(loop, name) else getattr(loop, "pid", None)
        if target is None or not hasattr(target, name):
            raise KeyError(f"loop has no gain '{name}'")
        setattr(target, name, value)

    def _apply_schedule(self, t):
        while self._next_entry < len(self.schedule) and self.schedule[self._next_entry]["t"] <= t + 1e-9:
            self.apply(self.schedule[self._next_entry].get("set", {}))
            self._next_entry += 1

    # ------------------------------------------------------------------ control
    def _control(self, t, y):
        m = self.modes
        if self.drive is not None:
            if hasattr(self.temperature_loop, "touch"):
                self.temperature_loop.touch(t)
                self.motor_loop.touch(t)
            return self._driven("heater_pwm", t), self.setpoints["rpm"], self._driven("motor_pwm", t)
        if self.machine == "mit":
            if m["heater_mode"] == "closed":
                heater = self.temperature_loop.update(t, y["measured_temperature"])
            else:
                self.temperature_loop.touch(t)
                heater = m["heater_pwm"] if m["heater_mode"] == "open" else 0.0
            target_rpm = self.setpoints["rpm"]
            if m["motor_mode"] == "closed":
                motor = self.motor_loop.update(t, target_rpm, y["measured_rpm"])
            else:
                self.motor_loop.touch(t)
                motor = m["motor_pwm"] if m["motor_mode"] == "open" else 0.0
            return heater, target_rpm, motor
        if not self.diameter_loop.enabled and t >= self.control_enable_t:
            self.diameter_loop.enable(y["measured_diameter"])
        heater = self.temperature_loop.update(t, y["measured_temperature"]) if m["heater_mode"] == "closed" else (m["heater_pwm"] if m["heater_mode"] == "open" else 0.0)
        target_rpm = self.diameter_loop.update(t, y["measured_diameter"])
        motor = self.motor_loop.update(t, target_rpm, y["measured_rpm"]) if m["motor_mode"] == "closed" else (m["motor_pwm"] if m["motor_mode"] == "open" else 0.0)
        return heater, target_rpm, motor

    def _step(self, t, y):
        b, dt = self.blocks, self.dt
        self._apply_schedule(t)
        for fault in self.faults:
            fault.apply(b, t)
        heater_pwm, target_rpm, motor_pwm = self._control(t, y)

        out = {"t": t, "heater_pwm": heater_pwm, "target_rpm": target_rpm, "motor_pwm": motor_pwm, **self.inputs}
        out |= b["stepper"].step({"feed_rpm": out["feed_rpm"]}, dt)
        out |= b["heater"].step({"heater_pwm": heater_pwm, "feed_speed": out["feed_speed"]}, dt)
        out |= b["thermistor"].step({"hot_end_temperature": out["hot_end_temperature"], "t": t}, dt)
        out |= b["nozzle"].step({"feed_speed": out["feed_speed"], "hot_end_temperature": out["hot_end_temperature"]}, dt)
        out |= b["motor"].step({"motor_pwm": motor_pwm}, dt)
        out |= b["encoder"].step({"rpm": out["rpm"], "t": t}, dt)
        out |= b["spool"].step({"rpm": out["rpm"], "fiber_diameter": y["fiber_diameter"]}, dt)
        out |= b["fans"].step({"fan_pwm": out["fan_pwm"]}, dt)
        out |= b["filament"].step({"hot_end_temperature": out["hot_end_temperature"], "fan_level": out["fan_level"]}, dt)
        out |= b["spinline"].step({"flow_rate": out["flow_rate"], "take_up_speed": out["take_up_speed"],
                                   "hot_end_temperature": out["hot_end_temperature"], "fan_level": out["fan_level"],
                                   "filament_temperature": out["filament_temperature"]}, dt)
        out |= b["camera"].step({"fiber_diameter": out["fiber_diameter"], "t": t}, dt)
        return out

    def _log_inputs(self):
        tl, ml = self.temperature_loop, self.motor_loop
        gains = {}
        if self.machine == "mit":
            gains = {"temperature_kp": tl.kp, "temperature_ki": tl.ki, "temperature_kd": tl.kd,
                     "motor_kp": ml.kp, "motor_ki": ml.ki, "motor_kd": ml.kd}
        m = self.modes
        return {"temperature_setpoint": self.setpoints["temperature"], "rpm_setpoint": self.setpoints["rpm"],
                "diameter_setpoint": self.setpoints["diameter"], "heater_mode": m["heater_mode"], "heater_pwm_open": m["heater_pwm"],
                "motor_mode": m["motor_mode"], "motor_pwm_open": m["motor_pwm"], "label": self.label, **gains}

    def iter_rows(self):
        """Simulates step by step and yields one logged row every log_every steps (the rows of run()).
        self.fail_t is set when the health hold trips; the generator stops there. Between rows the caller may call apply()
        (a live run reacting to the operator), exactly as a schedule entry would."""
        T0 = self.blocks["heater"].params["T_amb"] if self.initial_temperature is None else float(self.initial_temperature)
        y = {"measured_temperature": T0, "measured_rpm": 0.0, "measured_diameter": 0.0, "fiber_diameter": 0.0}
        self.fail_t, fail_streak = None, 0
        t = 0.0
        for k in range(int(round(self.t_end / self.dt))):
            y = self._step(t, y)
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
