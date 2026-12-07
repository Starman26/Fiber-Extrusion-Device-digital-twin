"""FrED twin graph: the architecture of the digital twin, declared in one place.

    inputs      t, feed_rpm, fan_pwm
    controller  heater_pwm, target_rpm, motor_pwm      <- measured_temperature, measured_rpm, measured_diameter (previous step)
    stepper     feed_speed
    heater      hot_end_temperature
    thermistor  measured_temperature
    nozzle      flow_rate, melt_efficiency
    motor       rpm
    encoder     measured_rpm
    spool       take_up_speed, spool_radius                <- fiber_diameter (previous step)
    fans        fan_level
    filament    filament_temperature
    spinline    fiber_diameter
    camera      measured_diameter

    observers   heater    measured_temperature corrects heater.T, learns heater.K2   needs heater_pwm on the real duty
                motor     measured_rpm corrects motor.rpm, learns motor.K           needs motor_pwm on the real duty
                diameter  camera or IG-028 corrects spinline.d, learns k_sync      (DiameterObserver, twin/observers)

Physics lives in twin/components (hand-coded) and twin/model_definition.py (editable), loops in twin/control,
observer settings in twin/observers. build_graph() only wires them; the same observers can be declared or replaced in
twin.json under "observers".
"""
import json

from digital_twin_modeler import CompiledGraph, ExpressionBlock, TwinGraph

from twin.components import (FeedStepper, Nozzle, Heater, Thermistor, DCMotor, Encoder,
                             Spool, Fans, FilamentTemperature, Spinline, Camera)
from twin.control import make_controller
from twin.control.machines import plant_overrides, profile
from twin.model_io import load_model
from twin.observers import HEATER, MOTOR, DiameterObserver

INPUTS = ("t", "feed_rpm", "fan_pwm")
FEEDBACK = ("measured_temperature", "measured_rpm", "measured_diameter", "fiber_diameter")
PLANT = ("stepper", "heater", "thermistor", "nozzle", "motor", "encoder", "spool", "fans", "filament", "spinline", "camera")
OBSERVERS = ("heater", "motor", "diameter")


def plant_blocks(machine="mit", physics="model", model=None, plant=None) -> dict:
    """Plant blocks by name. physics "model": twin/model_definition.py; "handcoded": twin/components.
    model: dict or JSON path overriding the definition file. plant: {block: {param: value}} applied last."""
    sensors = profile(machine)["sensors"]
    blocks = {
        "stepper": FeedStepper(), "nozzle": Nozzle(), "heater": Heater(),
        "thermistor": Thermistor(**sensors["thermistor"]),
        "motor": DCMotor(), "encoder": Encoder(**sensors["encoder"]), "spool": Spool(), "fans": Fans(),
        "filament": FilamentTemperature(), "spinline": Spinline(), "camera": Camera(),
    }
    if isinstance(model, str):
        with open(model, encoding="utf-8") as fh:
            model = json.load(fh)
    if model is None and physics == "model":
        model = load_model()
    if model is not None:
        for definition in model["blocks"]:
            blocks[definition["id"]] = ExpressionBlock(definition)
    for block, params in (plant_overrides(machine) if plant is None else plant).items():
        blocks[block].params.update(params)
    return blocks


def build_graph(machine="mit", physics="model", model=None, plant=None, controller=None, observers=OBSERVERS,
                **controller_options) -> CompiledGraph:
    """Compiled FrED twin graph of a machine ("mit", "v3", "fred3").

    controller: a ready controller node (default: make_controller(machine, **controller_options)).
    observers: names from OBSERVERS to attach; they act only when CompiledGraph.correct() is called.
    """
    graph = TwinGraph(f"FrED ({machine})")
    graph.add_input(*INPUTS)

    graph.add_node("controller", controller or make_controller(machine, **controller_options))
    blocks = plant_blocks(machine, physics, model, plant)
    for name in PLANT:
        graph.add_node(name, blocks[name])

    for signal in FEEDBACK:
        graph.add_feedback(signal, initial=0.0)

    if "heater" in observers:   # K2 learns only above a sixth of the machine's nominal duty (sensitivity = duty / 100)
        graph.observe("measured_temperature", corrects="heater.T", learns="K2", name="heater",
                      min_sensitivity=profile(machine)["health"]["heater_pwm_nom"] / 6.0 / 100.0, **HEATER)
    if "motor" in observers:
        graph.observe("measured_rpm", corrects="motor.rpm", learns="K", name="motor", **MOTOR)
    if "diameter" in observers:
        graph.add_observer("diameter", DiameterObserver())

    return graph.compile()
