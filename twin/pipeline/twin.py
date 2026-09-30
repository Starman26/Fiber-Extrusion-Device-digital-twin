"""FrEDTwin: fixed wiring of components, V3.0 control loops and fault injection over time."""
import random

import pandas as pd

from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)
from twin.control import SETPOINTS, TemperatureLoop, MotorLoop, DiameterLoop
from twin.health import HealthIndex


class FrEDTwin:
    """diameter_sign=-1 closes the diameter loop in the physically consistent direction; +1 reproduces the firmware."""

    def __init__(self, faults=(), seed=0, t_end=1800.0, dt=0.01, log_every=10, warmup=200.0,
                 control_enable_t=2.0, diameter_sign=-1.0, fail_hold=10.0,
                 diameter_setpoint=None, temperature_setpoint=None):
        random.seed(seed)
        self.faults, self.t_end, self.dt, self.log_every = list(faults), t_end, dt, log_every
        self.warmup, self.control_enable_t, self.fail_hold = warmup, control_enable_t, fail_hold
        self.blocks = {
            "stepper": FeedStepper(), "nozzle": Nozzle(), "heater": Heater(), "thermistor": Thermistor(),
            "motor": DCMotor(), "encoder": Encoder(), "spool": Spool(), "fans": Fans(),
            "filament": FilamentTemperature(), "spinline": Spinline(), "camera": Camera(),
        }
        d_sp = SETPOINTS["diameter"] if diameter_setpoint is None else diameter_setpoint
        T_sp = SETPOINTS["temperature"] if temperature_setpoint is None else temperature_setpoint
        self.setpoints = {"diameter": d_sp, "temperature": T_sp}
        self.temperature_loop = TemperatureLoop(setpoint=T_sp)
        self.motor_loop = MotorLoop()
        self.diameter_loop = DiameterLoop(setpoint=d_sp, sign=diameter_sign)
        self.health_index = HealthIndex(d_sp=d_sp, T_sp=T_sp, T_max=T_sp + 10.0)
        self.inputs = {"feed_rpm": SETPOINTS["feed_rpm"], "fan_pwm": SETPOINTS["fan_pwm"]}

    def _step(self, t, y):
        b, dt = self.blocks, self.dt
        for fault in self.faults:
            fault.apply(b, t)
        if not self.diameter_loop.enabled and t >= self.control_enable_t:
            self.diameter_loop.enable(y["measured_diameter"])
        heater_pwm = self.temperature_loop.update(t, y["measured_temperature"])
        target_rpm = self.diameter_loop.update(t, y["measured_diameter"])
        motor_pwm = self.motor_loop.update(t, target_rpm, y["measured_rpm"])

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
                                   "filament_temperature": out["filament_temperature"]}, dt)
        out |= b["camera"].step({"fiber_diameter": out["fiber_diameter"], "t": t}, dt)
        return out

    def run(self, on_row=None) -> pd.DataFrame:
        y = {"measured_temperature": 25.0, "measured_rpm": 0.0, "measured_diameter": 0.0, "fiber_diameter": 0.0}
        rows, fail_t, fail_streak = [], None, 0
        t = 0.0
        for k in range(int(round(self.t_end / self.dt))):
            y = self._step(t, y)
            margins = self.health_index.margins(y)
            hi = min(margins.values())
            if t > self.warmup:
                fail_streak = fail_streak + 1 if hi <= 0.0 else 0
                if fail_streak * self.dt >= self.fail_hold:
                    fail_t = t
            if k % self.log_every == 0:
                rows.append({**y, **margins, "HI": min(max(hi, 0.0), 1.0),
                             **{f"h_{name}_{p}": v for name, blk in self.blocks.items() for p, v in blk.health.items()}})
                if on_row is not None:
                    on_row(rows[-1])
            if fail_t is not None:
                break
            t += self.dt
        df = pd.DataFrame(rows)
        df.attrs["fail_t"] = fail_t
        return df
