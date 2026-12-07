"""Observers of the FrED twin: feedback from the real machine into twin states and parameters."""
from twin.observers.diameter import DiameterObserver
from twin.observers.plant import HEATER, HEATER_MIN_DUTY, MOTOR, heater_observer, motor_observer

__all__ = ["DiameterObserver", "HEATER", "HEATER_MIN_DUTY", "MOTOR", "heater_observer", "motor_observer"]
