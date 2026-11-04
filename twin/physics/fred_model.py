"""Reference port of modelo_FrED.m (Angeles & Ponce, FrED_modeling.pdf eqs. 68-72): five coupled ODEs in SI units.

States x = (d [m], T_f [K], T [K], i [A], omega [rad/s]); inputs u = (u_m [V], u_f, u_h, u_a) with u_f, u_h, u_a in [0, 1].
The hot-end losses use the delayed temperature T(t - tau), as dde23 does in simulacion_FrED.m.
The equations are the level-1 functions of twin.physics; this module only wires them with the MATLAB parameters.
"""
import bisect
import math

from twin.physics import motor, spinline, thermal

PARAMS = {
    "K_mu": 100.0, "E_a": 5000.0, "R_g": 8.314, "K_p": 0.5, "K_v": 0.000204, "rho": 1200.0, "g": 9.81, "L_f": 0.1,
    "d_n": 0.002, "tau_d": 20.0,
    "T_amb": 296.15, "alpha_f": 0.3, "K_cf": 0.08,
    "h": 15.0, "A": 0.01, "c_f": 1800.0, "C_th": 25.0, "K_1": 1.68e-11, "K_2": 1.33, "K_m": 0.0001, "tau": 5.0,
    "R": 1.8, "L": 0.005, "K_e": 0.02, "K_t": 0.02, "J": 0.0001, "b": 0.0001,
}
"""Values of modelo_FrED.m (2026-10-02). All are placeholders until identified (FrED_Parameter_Identification.pdf)."""

UNITS = {
    "K_mu": "Pa s", "E_a": "J/mol", "R_g": "J/(mol K)", "K_p": "N s/m", "K_v": "m/rad", "rho": "kg/m^3", "g": "m/s^2",
    "L_f": "m", "d_n": "m", "tau_d": "s", "T_amb": "K", "alpha_f": "1/s", "K_cf": "1/s", "h": "W/(m^2 K)", "A": "m^2",
    "c_f": "J/(kg K)", "C_th": "J/K", "K_1": "1/(K^3 s)", "K_2": "K/s", "K_m": "kg/s", "tau": "s", "R": "ohm", "L": "H",
    "K_e": "V s/rad", "K_t": "N m/A", "J": "kg m^2", "b": "N m s/rad",
}

STATES = ("d", "T_f", "T", "i", "omega")
INPUTS = ("u_m", "u_f", "u_h", "u_a")
X0 = (0.002, 296.15, 296.15, 0.0, 0.0)


def matlab_inputs(t: float) -> tuple[float, float, float, float]:
    """The open-loop inputs hard-coded in modelo_FrED.m: u_m = 0.3 + 0.7 sin(0.1 t), u_f = 0.3, u_h = 1, u_a = 0.3."""
    return 0.3 + 0.7 * math.sin(0.1 * t), 0.3, 1.0, 0.3


def constant_inputs(u_m: float, u_f: float, u_h: float, u_a: float):
    return lambda t: (u_m, u_f, u_h, u_a)


def rates(x, u, T_delayed: float, p: dict = PARAMS) -> tuple[float, float, float, float, float]:
    """dx/dt at state x with inputs u and the hot-end temperature tau seconds ago, T_delayed [K]."""
    d, T_f, T, i, omega = x
    u_m, u_f, u_h, u_a = u
    mu = spinline.arrhenius_viscosity(T_f, p["K_mu"], p["E_a"], p["R_g"])
    dd = spinline.diameter_rate(d, omega, mu, p["d_n"], p["tau_d"], p["K_p"] * p["K_v"], p["rho"], p["g"], p["L_f"])
    dT_f = thermal.filament_temperature_rate(T_f, T, u_a, p["T_amb"], p["alpha_f"], p["K_cf"])
    dT = thermal.hot_end_rate(T_delayed - 273.15, u_h, u_f, p["T_amb"] - 273.15,
                              p["K_2"], p["h"] * p["A"] / p["C_th"], p["c_f"] * p["K_m"] / p["C_th"], p["K_1"])
    di, domega = motor.dc_motor_rates(i, omega, u_m, p["R"], p["L"], p["K_e"], p["K_t"], p["J"], p["b"])
    return dd, dT_f, dT, di, domega


class DelayLine:
    """History of one signal. at(t) interpolates linearly; before the first sample it returns the initial value."""

    def __init__(self, t0: float, value: float, keep: float):
        self.t, self.v, self.keep = [t0], [value], keep

    def push(self, t: float, value: float) -> None:
        self.t.append(t)
        self.v.append(value)
        if len(self.t) > 4096 and self.t[-1] - self.t[2048] > self.keep:
            del self.t[:2048]
            del self.v[:2048]

    def at(self, t: float) -> float:
        if t <= self.t[0]:
            return self.v[0]
        k = bisect.bisect_right(self.t, t) - 1
        if k >= len(self.t) - 1:
            return self.v[-1]
        w = (t - self.t[k]) / (self.t[k + 1] - self.t[k])
        return self.v[k] + w * (self.v[k + 1] - self.v[k])


def simulate(inputs=matlab_inputs, t_end: float = 300.0, dt: float = 1e-3, x0=X0, params: dict = PARAMS,
             log_every: int = 100) -> dict:
    """RK4 integration with constant history x0 for t < 0. Returns columns t, the states and the inputs as lists."""
    p = params
    x = list(x0)
    history = DelayLine(0.0, x0[2], keep=2.0 * p["tau"] + 1.0)
    out = {"t": [], **{k: [] for k in STATES}, **{k: [] for k in INPUTS}}
    n = int(round(t_end / dt))
    for k in range(n + 1):
        t = k * dt
        u = inputs(t)
        if k % log_every == 0:
            out["t"].append(t)
            for name, value in zip(STATES, x):
                out[name].append(value)
            for name, value in zip(INPUTS, u):
                out[name].append(value)
        if k == n:
            break
        k1 = rates(x, u, history.at(t - p["tau"]), p)
        u_mid = inputs(t + dt / 2.0)
        T_mid = history.at(t + dt / 2.0 - p["tau"])
        k2 = rates([xi + dt / 2.0 * ki for xi, ki in zip(x, k1)], u_mid, T_mid, p)
        k3 = rates([xi + dt / 2.0 * ki for xi, ki in zip(x, k2)], u_mid, T_mid, p)
        k4 = rates([xi + dt * ki for xi, ki in zip(x, k3)], inputs(t + dt), history.at(t + dt - p["tau"]), p)
        x = [xi + dt / 6.0 * (a + 2.0 * b_ + 2.0 * c + e) for xi, a, b_, c, e in zip(x, k1, k2, k3, k4)]
        history.push(t + dt, x[2])
    return out


def motor_steady_state(u_m: float, p: dict = PARAMS) -> tuple[float, float]:
    """(i, omega) with di/dt = domega/dt = 0 for a constant voltage u_m."""
    omega = p["K_t"] * u_m / (p["R"] * p["b"] + p["K_e"] * p["K_t"])
    return p["b"] * omega / p["K_t"], omega
