"""FrED controllers: the V3.0 ESP32 loops (loops.py), the MIT GUI loops of the Work Station 8 machine (mit_loops.py),
the FrED 3.0 loops (fred3_loops.py), the machine profiles (machines.py) and the controller graph nodes (controllers.py)."""
from twin.control.pid import PID
from twin.control.loops import SETPOINTS, TemperatureLoop, MotorLoop, DiameterLoop
from twin.control.mit_loops import SETPOINTS as SETPOINTS_MIT, TemperaturePID, SpoolerPID, TEMPERATURE_GAINS, MOTOR_GAINS
from twin.control.machines import MACHINES
from twin.control.controllers import Controller, MitController, V3Controller, Fred3Controller, make_controller, MODES

__all__ = ["PID", "SETPOINTS", "TemperatureLoop", "MotorLoop", "DiameterLoop",
           "SETPOINTS_MIT", "TemperaturePID", "SpoolerPID", "TEMPERATURE_GAINS", "MOTOR_GAINS",
           "MACHINES", "Controller", "MitController", "V3Controller", "Fred3Controller", "make_controller", "MODES"]
