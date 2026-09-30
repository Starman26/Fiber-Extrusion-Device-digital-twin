"""Health index: minimum of normalized operational margins (1 nominal, 0 at the limit)."""
from twin.control.loops import SETPOINTS


class HealthIndex:
    def __init__(self, d_sp=None, tol_d=0.10, T_sp=None, T_max=130.0,
                 heater_pwm_nom=8.0, heater_pwm_max=15.0, motor_pwm_nom=120.0, motor_pwm_max=255.0):
        self.d_sp = SETPOINTS["diameter"] if d_sp is None else d_sp
        self.T_sp = SETPOINTS["temperature"] if T_sp is None else T_sp
        self.tol_d, self.T_max = tol_d, T_max
        self.heater_pwm_nom, self.heater_pwm_max = heater_pwm_nom, heater_pwm_max
        self.motor_pwm_nom, self.motor_pwm_max = motor_pwm_nom, motor_pwm_max

    def margins(self, y: dict) -> dict:
        return {
            "m_diameter": 1.0 - abs(y["fiber_diameter"] - self.d_sp) / self.tol_d,
            "m_temperature": (self.T_max - y["hot_end_temperature"]) / (self.T_max - self.T_sp),
            "m_heater": (self.heater_pwm_max - y["heater_pwm"]) / (self.heater_pwm_max - self.heater_pwm_nom),
            "m_motor": (self.motor_pwm_max - y["motor_pwm"]) / (self.motor_pwm_max - self.motor_pwm_nom),
        }

    def value(self, y: dict) -> float:
        return min(self.margins(y).values())
