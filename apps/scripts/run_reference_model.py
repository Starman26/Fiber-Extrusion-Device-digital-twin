"""Runs the reference model (port of simulacion_FrED.m) and reproduces its figure(1).

Examples
    python apps/scripts/run_reference_model.py                      MATLAB inputs: u_m = 0.3 + 0.7 sin(0.1 t), u_h = 1, u_f = 0.3, u_a = 0.3
    python apps/scripts/run_reference_model.py --um 1 --uh 0.8      constant inputs
    python apps/scripts/run_reference_model.py --matlab validation/data/matlab_reference.csv

To export the oracle from MATLAB, append to simulacion_FrED.m (after dde23) and run it once:
    opts = ddeset('RelTol', 1e-6, 'AbsTol', 1e-9);
    sol = dde23(@modelo_FrED, tau, history, tspan, opts);
    tq = (0:0.1:tfinal)'; xq = deval(sol, tq)';
    T = array2table([tq xq], 'VariableNames', {'t', 'd', 'T_f', 'T', 'i', 'omega'});
    writetable(T, 'matlab_reference.csv');
"""
import argparse
import csv
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin.physics import fred_model


def build_parser():
    p = argparse.ArgumentParser(description="FrED reference model (MATLAB port)")
    p.add_argument("--t-end", type=float, default=300.0)
    p.add_argument("--dt", type=float, default=1e-3)
    p.add_argument("--um", type=float, default=None, help="constant motor voltage [V]; default is the MATLAB sine")
    p.add_argument("--uh", type=float, default=1.0)
    p.add_argument("--uf", type=float, default=0.3)
    p.add_argument("--ua", type=float, default=0.3)
    p.add_argument("--every", type=float, default=30.0, help="print interval [s]")
    p.add_argument("--csv", default="outputs/reference_model.csv")
    p.add_argument("--png", default="outputs/reference_model.png")
    p.add_argument("--matlab", default=None, help="CSV exported from MATLAB (t, d, T_f, T, i, omega) to compare against")
    return p


def interpolate(t_src, y_src, t_query):
    out, k = [], 0
    for t in t_query:
        while k < len(t_src) - 2 and t_src[k + 1] < t:
            k += 1
        w = (t - t_src[k]) / (t_src[k + 1] - t_src[k])
        out.append(y_src[k] + w * (y_src[k + 1] - y_src[k]))
    return out


def compare_with_matlab(path, out):
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    t_m = [float(r["t"]) for r in rows]
    print(f"\nComparison with {path} ({len(rows)} samples)")
    print(f"  {'state':6s} {'max |err|':>12s} {'at t [s]':>9s} {'MATLAB range':>24s}")
    for name in fred_model.STATES:
        y_m = [float(r[name]) for r in rows]
        y_p = interpolate(out["t"], out[name], t_m)
        err = [abs(a - b) for a, b in zip(y_p, y_m)]
        k = max(range(len(err)), key=err.__getitem__)
        print(f"  {name:6s} {err[k]:12.3e} {t_m[k]:9.1f} {min(y_m):11.4g} .. {max(y_m):10.4g}")


def main():
    args = build_parser().parse_args()
    if args.um is None:
        inputs = lambda t: (fred_model.matlab_inputs(t)[0], args.uf, args.uh, args.ua)
    else:
        inputs = fred_model.constant_inputs(args.um, args.uf, args.uh, args.ua)
    out = fred_model.simulate(inputs, t_end=args.t_end, dt=args.dt, log_every=max(1, int(round(0.1 / args.dt))))

    print(f"{'t[s]':>6s} {'d[mm]':>7s} {'Tf[C]':>7s} {'T[C]':>7s} {'i[A]':>7s} {'w[rad/s]':>9s} {'w[rpm]':>8s} {'u_m[V]':>7s}")
    next_print = 0.0
    for k, t in enumerate(out["t"]):
        if t + 1e-9 >= next_print:
            print(f"{t:6.0f} {out['d'][k] * 1e3:7.3f} {out['T_f'][k] - 273.15:7.1f} {out['T'][k] - 273.15:7.1f} "
                  f"{out['i'][k]:7.3f} {out['omega'][k]:9.2f} {out['omega'][k] * 60 / (2 * math.pi):8.1f} {out['u_m'][k]:7.3f}")
            next_print += args.every

    if args.csv:
        os.makedirs(os.path.dirname(args.csv) or ".", exist_ok=True)
        columns = ["t", *fred_model.STATES, *fred_model.INPUTS]
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            writer.writerows(zip(*(out[c] for c in columns)))
        print(f"\nSaved {args.csv}")

    if args.matlab:
        compare_with_matlab(args.matlab, out)

    if args.png:
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except ImportError:
            print("matplotlib not installed: PNG skipped")
            return
        t = out["t"]
        fig, ax = plt.subplots(4, 1, figsize=(9, 11), sharex=True)
        ax[0].plot(t, [v * 1e3 for v in out["d"]], "g", lw=2, label="Diameter")
        ax[0].set_ylabel("Diameter (mm)")
        ax[1].plot(t, [v - 273.15 for v in out["T_f"]], "m", lw=2, label="Fiber temp")
        ax[1].plot(t, [v - 273.15 for v in out["T"]], "r", lw=2, label="Heater temp")
        ax[1].set_ylabel("Temperature (°C)")
        ax[2].plot(t, out["omega"], "m", lw=2, label="Motor speed")
        ax[2].set_ylabel("Speed (rad/s)")
        ax[3].plot(t, out["i"], "b", lw=2, label="Motor current")
        ax[3].set_ylabel("Current (A)")
        ax[3].set_xlabel("Time (s)")
        for a in ax:
            a.grid(True)
            a.legend(loc="upper right")
        fig.suptitle("FrED reference model (port of simulacion_FrED.m)")
        fig.tight_layout()
        os.makedirs(os.path.dirname(args.png) or ".", exist_ok=True)
        fig.savefig(args.png, dpi=120)
        print(f"Saved {args.png}")


if __name__ == "__main__":
    main()
