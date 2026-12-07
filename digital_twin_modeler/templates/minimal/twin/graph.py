"""{{name}} twin graph: the architecture of the twin, declared in one place.

    inputs       setpoint
    controller   duty                    <- measured_temperature (previous step)
    heater       temperature
    thermometer  measured_temperature

    observers    heater: measured_temperature corrects heater.T and learns heater.K (while duty is on)

Blocks live in twin/blocks.py. build_graph() only wires them: nodes run in the order they are added and each output
feeds every later node that lists it as an input. graph.observe() declares how a real measurement corrects the twin:
call graph.correct({"measured_temperature": value}, dt, t) with every real sample; without it the twin runs alone.
"""
from digital_twin_modeler import CompiledGraph, TwinGraph

from twin.blocks import Controller, Heater, Thermometer


def build_graph() -> CompiledGraph:
    graph = TwinGraph("{{name}}")
    graph.add_input("setpoint")

    graph.add_node("controller", Controller())
    graph.add_node("heater", Heater())
    graph.add_node("thermometer", Thermometer())

    graph.add_feedback("measured_temperature", initial=22.0)

    # state pole 2 s, parameter pole 20 s (example values); K stays within 0.5-2 x its nominal value and only learns
    # while the heater is on (duty above 2 %) and the twin heater runs on the real duty (needs)
    graph.observe("measured_temperature", corrects="heater.T", learns="K", poles=(-0.5, -0.05), needs="duty",
                  bounds=(0.5, 2.0), min_sensitivity=0.02 / 40.0)

    return graph.compile()
