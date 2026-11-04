"""The MATLAB port reproduces modelo_FrED.m. The oracle test needs validation/data/matlab_reference.csv, exported once
from MATLAB with the snippet in apps/scripts/run_reference_model.py; it is skipped while the file is absent.
"""
import csv
import math
import os

import pytest

from twin.physics import fred_model

ORACLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "matlab_reference.csv")


def matlab_rates(x, u, T_tau, p=fred_model.PARAMS):
    """Line-by-line transcription of modelo_FrED.m, kept independent of twin.physics."""
    d, Tf, T, i, w = x
    um, uf, uh, ua = u
    mu = p["K_mu"] * math.exp(p["E_a"] / (p["R_g"] * Tf))
    stretch = (1.0 / mu) * (p["K_p"] * p["K_v"] * w + p["rho"] * (math.pi / 4.0) * d ** 2 * p["g"] * p["L_f"])
    return (
        (p["d_n"] - d) / p["tau_d"] - stretch,
        p["alpha_f"] * (T - Tf) - p["K_cf"] * ua * (Tf - p["T_amb"]),
        -((p["h"] * p["A"] + p["c_f"] * p["K_m"] * uf) / p["C_th"]) * (T_tau - p["T_amb"])
        - p["K_1"] * (T_tau ** 4 - p["T_amb"] ** 4) + p["K_2"] * uh,
        -(p["R"] / p["L"]) * i - (p["K_e"] / p["L"]) * w + (1.0 / p["L"]) * um,
        (p["K_t"] / p["J"]) * i - (p["b"] / p["J"]) * w,
    )


def test_rates_match_the_matlab_expressions():
    x = (0.0017, 340.0, 380.0, 0.15, 25.0)
    u = (0.8, 0.3, 0.9, 0.4)
    got = fred_model.rates(x, u, T_delayed=372.0)
    expected = matlab_rates(x, u, T_tau=372.0)
    for g, e, name in zip(got, expected, fred_model.STATES):
        assert g == pytest.approx(e, rel=1e-9, abs=1e-15), name


def test_motor_reaches_its_analytic_steady_state():
    out = fred_model.simulate(fred_model.constant_inputs(1.0, 0.3, 1.0, 0.3), t_end=8.0)
    i_ss, omega_ss = fred_model.motor_steady_state(1.0)
    assert out["omega"][-1] == pytest.approx(omega_ss, rel=1e-4)
    assert out["i"][-1] == pytest.approx(i_ss, rel=1e-4)


def test_heating_starts_at_K2_times_duty():
    rate = fred_model.rates(fred_model.X0, (0.0, 0.0, 0.8, 0.0), T_delayed=fred_model.X0[2])
    assert rate[2] == pytest.approx(fred_model.PARAMS["K_2"] * 0.8)


def test_losses_use_the_delayed_temperature():
    x = (0.002, 296.15, 350.0, 0.0, 0.0)
    hot_now = fred_model.rates(x, (0.0, 0.0, 0.0, 0.0), T_delayed=296.15)[2]
    hot_before = fred_model.rates(x, (0.0, 0.0, 0.0, 0.0), T_delayed=350.0)[2]
    assert hot_now == pytest.approx(0.0)
    assert hot_before < 0.0


def test_delay_line_interpolates_and_holds_history():
    line = fred_model.DelayLine(0.0, 10.0, keep=5.0)
    line.push(1.0, 20.0)
    assert line.at(-3.0) == 10.0
    assert line.at(0.5) == pytest.approx(15.0)
    assert line.at(7.0) == 20.0


@pytest.mark.skipif(not os.path.exists(ORACLE), reason="export validation/data/matlab_reference.csv from MATLAB first")
def test_matches_the_matlab_export():
    with open(ORACLE, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    t_end = float(rows[-1]["t"])
    out = fred_model.simulate(fred_model.matlab_inputs, t_end=t_end, dt=1e-3, log_every=100)
    by_t = {round(t, 3): k for k, t in enumerate(out["t"])}
    tolerance = {"d": 2e-6, "T_f": 0.05, "T": 0.05, "i": 2e-3, "omega": 0.05}
    for row in rows:
        k = by_t.get(round(float(row["t"]), 3))
        if k is None:
            continue
        for name, tol in tolerance.items():
            assert abs(out[name][k] - float(row[name])) < tol, f"{name} at t={row['t']}"
