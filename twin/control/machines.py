"""Machine profiles: default setpoints, sensor timing, health scaling and plant overrides of each FrED."""
import json
import os

from twin.control.loops import SETPOINTS
from twin.control.mit_loops import SETPOINTS as SETPOINTS_MIT
from twin.control.fred3_loops import SETPOINTS as SETPOINTS_FRED3, pct

MACHINES = {
    # MIT FrED, Work Station 8 (fred-device GUI): duty %, temperature and spooler PIDs, no diameter loop.
    "mit": {"setpoints": SETPOINTS_MIT, "sensors": {"thermistor": {"Ts": 0.1, "alpha": 0.1667}, "encoder": {"Ts": 0.1, "rpm_discard": 65.0}},
            "health": {"heater_pwm_nom": 12.0, "heater_pwm_max": 100.0, "motor_pwm_nom": 35.0, "motor_pwm_max": 100.0}},
    # Edu FrED V3.0 ESP32 firmware: PWM counts, diameter/rpm cascade. Heater range 2-15/255 is too low for the identified heater.
    "v3": {"setpoints": {**SETPOINTS, "rpm": 30.0}, "sensors": {"thermistor": {"Ts": 0.2, "alpha": 0.3}, "encoder": {"Ts": 0.01}},
           "health": {"heater_pwm_nom": 8.0, "heater_pwm_max": 15.0, "motor_pwm_nom": 120.0, "motor_pwm_max": 255.0}},
    # FrED 3.0: PySide6 GUI + EduFrED_V3.0_ESP32 firmware loops, PWM as % of 255 (fred3_loops.py), gains from the GUI.
    # Plant: the Work Station 8 identification except the heater gain (the ESP32 heater holds ~100-120 C with 15/255
    # at most). Every "plant" value is a placeholder until apps/scripts/identify_fred3.py fits FRED3_PLANT_FILE.
    "fred3": {"setpoints": SETPOINTS_FRED3, "sensors": {"thermistor": {"Ts": 0.2, "alpha": 0.3}, "encoder": {"Ts": 0.01}},
              "health": {"heater_pwm_nom": pct(8), "heater_pwm_max": pct(15), "motor_pwm_nom": pct(120), "motor_pwm_max": 100.0},
              "plant": {"heater": {"K2": 4.85}}},
}

# FrED 3.0 plant fitted on the machine (identify_fred3.py); overrides MACHINES["fred3"]["plant"] when present.
FRED3_PLANT_FILE = os.environ.get("FRED3_PLANT_FILE", os.path.join(os.path.dirname(__file__), "..", "..", "validation",
                                                                   "data", "fred3_plant.json"))


def profile(machine: str) -> dict:
    if machine not in MACHINES:
        raise ValueError(f"unknown machine '{machine}', expected one of {sorted(MACHINES)}")
    return MACHINES[machine]


def fred3_plant(path: str | None = None) -> dict:
    plant = {k: dict(v) for k, v in MACHINES["fred3"]["plant"].items()}
    try:
        with open(path or FRED3_PLANT_FILE, encoding="utf-8") as fh:
            fitted = json.load(fh).get("plant", {})
        for block, params in fitted.items():
            plant.setdefault(block, {}).update({k: float(v) for k, v in params.items()})
    except FileNotFoundError:
        pass
    return plant


def plant_overrides(machine: str) -> dict:
    """{block: {param: value}} applied on top of the model definition for this machine."""
    return fred3_plant() if machine == "fred3" else {}
