"""Fit the FrED 3.0 heater and spool motor from a FrED 3.0 session (apps/fred3), for the twin's "fred3" machine.

    python apps/scripts/identify_fred3.py results/session_<stamp>.csv [--tau 20] [--out validation/data/fred3_plant.json]

Same method as validation/matlab/identify_thermal.m / identify_motor.m (least squares, no ML):
  heater  dT/dt = K2 * u/100 - K_conv * (T(t - tau) - T_amb), K1 = 0 (not separable from K_conv below ~120 C).
          u = heater_duty_applied_pct (% of 255, needs the firmware fix in closed loop), T = temperature_filtered_C,
          0.2 s grid, 5 s moving average before the derivative, T_amb = median of the first 20 samples when the run
          starts cold (< 40 C), else --t-amb (default 22 C).
  motor   rpm = K * u + rpm0 on the 5 s averages of spooler_duty_applied_pct / spooler_rpm_true with the spool turning
          (rpm > 5) and the average steady (rpm sd < 2 within the window).
Writes {"plant": {"heater": {...}, "motor": {...}}, "fit": {...}} read by twin/pipeline/twin.py (FRED3_PLANT_FILE).
Fields with too little data are left out (the profile placeholder stays). Fault rows are excluded.
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "..", "..", "validation", "data", "fred3_plant.json")


def grid(df, cols, dt=0.2):
    t = df["t_s"].to_numpy(float)
    tg = np.arange(t[0], t[-1], dt)
    out = {"t": tg}
    for c in cols:
        v = pd.to_numeric(df[c], errors="coerce").to_numpy(float)
        ok = np.isfinite(v)
        out[c] = np.interp(tg, t[ok], v[ok]) if ok.sum() > 2 else np.full_like(tg, np.nan)
    return out


def smooth(v, n):
    return pd.Series(v).rolling(n, center=True, min_periods=1).mean().to_numpy()


def fit_heater(df, tau, t_amb=None):
    g = grid(df, ["temperature_filtered_C", "heater_duty_applied_pct"])
    T, u, dt = smooth(g["temperature_filtered_C"], 25), g["heater_duty_applied_pct"], 0.2
    if np.isnan(T).all() or np.nanmax(u) <= 0:
        return None, "no heater duty: flash the firmware fix or run the heater in open loop"
    first = float(np.nanmedian(g["temperature_filtered_C"][:20]))
    T_amb = t_amb if t_amb is not None else (first if first < 40.0 else 22.0)
    lag = int(round(tau / dt))
    dTdt = np.gradient(T, dt)
    T_tau = np.concatenate([np.full(lag, T[0]), T[:-lag]]) if lag else T
    A = np.column_stack([u / 100.0, -(T_tau - T_amb)])
    keep = np.isfinite(A).all(1) & np.isfinite(dTdt)
    keep[:lag + 25] = False
    if keep.sum() < 300:
        return None, "too few heater samples"
    (K2, Kc), *_ = np.linalg.lstsq(A[keep], dTdt[keep], rcond=None)
    start = lag + 26
    sim = T.copy()
    for k in range(start, len(T)):
        sim[k] = sim[k - 1] + dt * (K2 * u[k - 1] / 100.0 - Kc * (sim[k - 1 - lag] - T_amb))
    rmse = float(np.sqrt(np.nanmean((sim[start:] - T[start:]) ** 2)))
    return {"K2": float(K2), "K_conv": float(Kc), "K1": 0.0, "tau": float(tau), "T_amb": T_amb}, \
        "open-loop replay RMSE %.2f C over %.0f s" % (rmse, (len(T) - start) * dt)


def fit_motor(df):
    g = grid(df, ["spooler_duty_applied_pct", "spooler_rpm_true"])
    u, rpm = smooth(g["spooler_duty_applied_pct"], 25), smooth(g["spooler_rpm_true"], 25)
    sd = pd.Series(g["spooler_rpm_true"]).rolling(25, center=True, min_periods=5).std().to_numpy()
    keep = np.isfinite(u) & np.isfinite(rpm) & (rpm > 5) & (u > 0) & (sd < 2.0)
    if keep.sum() < 100 or np.ptp(u[keep]) < 3:
        return None, "too few steady spool samples or a single duty (need several rpm setpoints)"
    K, rpm0 = np.polyfit(u[keep], rpm[keep], 1)
    rmse = float(np.sqrt(np.mean((K * u[keep] + rpm0 - rpm[keep]) ** 2)))
    return {"K": float(K), "rpm0": float(rpm0)}, "RMSE %.2f rpm on %d samples, duty %.0f-%.0f %%" % (
        rmse, keep.sum() // 5, u[keep].min(), u[keep].max())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session")
    ap.add_argument("--tau", type=float, default=20.0, help="heater loss delay, s (Work Station 8: 20)")
    ap.add_argument("--t-amb", type=float, default=None, help="room temperature, C (needed when the run starts hot)")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    df = pd.read_csv(args.session, low_memory=False)
    if "heater_duty_applied_pct" not in df.columns:
        sys.exit("not a FrED 3.0 session of apps/fred3 (no heater_duty_applied_pct column)")
    df = df[df["event"].isna() & df["fault"].isna()].reset_index(drop=True)
    plant, fit = {}, {"session": os.path.basename(args.session)}
    heater, note = fit_heater(df, args.tau, args.t_amb)
    fit["heater"] = note
    if heater:
        plant["heater"] = heater
    motor, note = fit_motor(df)
    fit["motor"] = note
    if motor:
        plant["motor"] = motor
    print(json.dumps({"plant": plant, "fit": fit}, indent=2))
    if args.dry_run or not plant:
        print("nothing written" if not plant else "--dry-run: nothing written")
        return
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"plant": plant, "fit": fit}, fh, indent=2)
    print("written to %s" % os.path.abspath(args.out))


if __name__ == "__main__":
    main()
