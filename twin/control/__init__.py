"""FrED controllers: the V3.0 ESP32 loops (loops.py) and the MIT GUI loops of the Work Station 8 machine (mit_loops.py)."""
from twin.control.pid import PID
from twin.control.loops import SETPOINTS, TemperatureLoop, MotorLoop, DiameterLoop
from twin.control.mit_loops import SETPOINTS as SETPOINTS_MIT, TemperaturePID, SpoolerPID, TEMPERATURE_GAINS, MOTOR_GAINS

__all__ = ["PID", "SETPOINTS", "TemperatureLoop", "MotorLoop", "DiameterLoop",
           "SETPOINTS_MIT", "TemperaturePID", "SpoolerPID", "TEMPERATURE_GAINS", "MOTOR_GAINS"]
