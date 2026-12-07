"""Luenberger observers of the FrED plant: the real sensors correct a twin state and one parameter of its block.

    heater   thermistor temperature -> hot-end state T and heater gain K2     needs heater_pwm on the real duty
    motor    encoder rpm            -> motor state rpm and duty-to-rpm slope K  needs motor_pwm on the real duty

HEATER and MOTOR are the settings twin/graph.py passes to graph.observe(); heater_observer() and motor_observer()
build the same observers by hand. A parameter only learns while the twin actuator it needs runs on the real duty
(twin/sync.py follow). Poles, settle times and sensitivity floors are assumed, not tuned on a dedicated experiment.
"""
from digital_twin_modeler import ParameterObserver

# State pole 5 s, K2 pole 200 s. K2 frozen below min_duty [% of u_max 100] (d(T')/d(K2) = duty / u_max): 2 % suits the
# MIT heater (holds 90 C at ~14 %); twin/graph.py scales it to the machine's nominal duty.
HEATER = dict(poles=(-0.2, -0.005), settle_s=60.0, bounds=(0.5, 2.0), filter_s=10.0, valid=(5.0, 400.0), needs="heater_pwm")
HEATER_MIN_DUTY = 2.0
# State pole 0.25 s (motor lag is 0.4 s), K pole 20 s. K frozen in the dead zone (d(rpm')/d(K) = duty / tau < 10).
MOTOR = dict(poles=(-4.0, -0.05), settle_s=5.0, bounds=(0.5, 2.0), filter_s=2.0, valid=(0.0, 1000.0), min_sensitivity=10.0,
             needs="motor_pwm")


def heater_observer(poles=HEATER["poles"], settle_s=HEATER["settle_s"], bounds=HEATER["bounds"], filter_s=HEATER["filter_s"],
                    min_duty=HEATER_MIN_DUTY) -> ParameterObserver:
    """The heater observer of graph.observe("measured_temperature", corrects="heater.T", learns="K2", **HEATER)."""
    return ParameterObserver(block="heater", state="T", param="K2", output="measured_temperature",
                             **{**HEATER, "poles": poles, "settle_s": settle_s, "bounds": bounds, "filter_s": filter_s},
                             min_sensitivity=min_duty / 100.0)


def motor_observer(poles=MOTOR["poles"], settle_s=MOTOR["settle_s"], bounds=MOTOR["bounds"], filter_s=MOTOR["filter_s"]) -> ParameterObserver:
    """The motor observer of graph.observe("measured_rpm", corrects="motor.rpm", learns="K", **MOTOR)."""
    return ParameterObserver(block="motor", state="rpm", param="K", output="measured_rpm",
                             **{**MOTOR, "poles": poles, "settle_s": settle_s, "bounds": bounds, "filter_s": filter_s})
