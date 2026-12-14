"""Fault audit on recorded sessions: does the real FrED react to each injected fault in what the operator sees?

    python validation/fault_audit_real.py <shadow_*.csv> [...]  [--out outputs/fault_audit/real.md]

For every fault interval of the session's "fault" column and every operator-visible signal (SIGNALS: measured values
and commands the GUI shows, no twin internals), the change against the BASE_S seconds before the onset:

    d20     mean over 10-20 s after onset minus baseline (what is there when an alarm at +20 s fires)
    d120    mean over 90-120 s after onset minus baseline (end of a 120 s decision window)
    z20, z120  the same over the standard deviation of the baseline's 10 s means (how far out of the usual wander;
            with a baseline under 30 s, the raw standard deviation: a cautious stand-in)
    sd x    raw standard deviation during the fault over the baseline's (noisier or not)

"reacts" when at +20 s or at +120 s the change is at least 3 wanders and at least the signal's threshold, or the
spread at least doubles. The free twin's change over
the same windows (<column>_twin) is printed next to it. Windows that overlap a fiber break (phase fiber_broke) or a
baseline that still contains the previous fault are flagged.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

BASE_S = 120.0
# column: (label, threshold in the column's unit, twin column or None)
SIGNALS = {
    "temperature_filtered_C": ("temperature", 1.0, "temperature_filtered_C_twin"),
    "heater_duty_pct": ("heater duty", 1.0, "heater_duty_pct_twin"),
    "spooler_rpm": ("spool rpm", 1.0, "spooler_rpm_twin"),
    "spooler_duty_pct": ("spool duty", 2.0, "spooler_duty_pct_twin"),
    "diameter_mm": ("diameter (camera)", 0.01, "fiber_diameter_mm_twin"),
}
WITNESS = {"ig_mm_mean_window": ("IG-028 (not shown to the operator)", 0.01, None)}


def intervals(df):
    fault = df["fault"].fillna("").astype(str)
    out, start, kind = [], None, ""
    for t, f in zip(df["t_s"], fault):
        if f != kind:
            if kind:
                out.append((kind, start, t))
            kind, start = f, t
    if kind:
        out.append((kind, start, float(df["t_s"].iloc[-1])))
    return out


def mean(df, col, a, b):
    w = df.loc[(df.t_s >= a) & (df.t_s < b), col].astype(float)
    return float(w.mean()) if w.notna().any() else float("nan")


def measure(df, col, t0, t1, base_from):
    base = df.loc[(df.t_s >= base_from) & (df.t_s < t0), ["t_s", col]].astype(float).dropna()
    if len(base) < 20:
        return None
    blocks = base.groupby(((base.t_s - base_from) // 10.0).astype(int))[col].mean()
    wander = float(blocks.std()) if len(blocks) > 2 else float(base[col].std())
    b0 = float(base[col].mean())
    during = df.loc[(df.t_s >= t0 + 10.0) & (df.t_s < t1), col].astype(float).dropna()
    return {"base": b0, "d20": mean(df, col, t0 + 10.0, t0 + 20.0) - b0, "d120": mean(df, col, t0 + 90.0, min(t0 + 120.0, t1)) - b0,
            "wander": wander, "sd_ratio": float(during.std() / base[col].std()) if base[col].std() > 0 and len(during) > 5 else float("nan")}


def audit(path):
    df = pd.read_csv(path, low_memory=False)
    spans = intervals(df)
    phase = df["phase"].fillna("").astype(str) if "phase" in df else pd.Series("", index=df.index)
    rows, previous_end = [], -1e9
    for kind, t0, t1 in spans:
        base_from = max(t0 - BASE_S, previous_end + 5.0)
        flags = []
        if t0 - base_from < 60.0:
            flags.append("baseline only %.0f s after the previous fault" % (t0 - base_from))
        if (phase[(df.t_s >= base_from) & (df.t_s < t1)] == "fiber_broke").any():
            flags.append("fiber break inside the window")
        for col, (label, threshold, twin_col) in {**SIGNALS, **WITNESS}.items():
            if col not in df:
                continue
            m = measure(df, col, t0, t1, base_from)
            if m is None:
                continue
            ok = m["wander"] == m["wander"] and m["wander"] > 0
            z20, z = (m["d20"] / m["wander"], m["d120"] / m["wander"]) if ok else (float("nan"), float("nan"))
            reacts = ((abs(z20) >= 3.0 and abs(m["d20"]) >= threshold) or (abs(z) >= 3.0 and abs(m["d120"]) >= threshold)
                      or m["sd_ratio"] >= 2.0)
            twin = measure(df, twin_col, t0, t1, base_from) if twin_col and twin_col in df else None
            rows.append({"run": os.path.basename(path)[7:20], "fault": kind, "t0": t0, "len": t1 - t0, "signal": label,
                         "operator": col in SIGNALS, **m, "z20": z20, "z": z, "reacts": bool(reacts),
                         "twin_d20": twin["d20"] if twin else float("nan"), "twin_d120": twin["d120"] if twin else float("nan"),
                         "note": "; ".join(flags)})
        previous_end = t1
    return rows


def fmt(v, digits=2):
    return "-" if v != v else ("%+." + str(digits) + "f") % v


def report(rows):
    out = ["# Fault audit on recorded sessions (real machine)", "",
           "d20 / d120: change 10-20 s and 90-120 s after onset against the %.0f s before it; z: d120 over the baseline's "
           "10 s-mean wander; twin: the free twin's d120 over the same windows." % BASE_S, ""]
    frame = pd.DataFrame(rows)
    for kind in frame.fault.unique():
        out += ["## %s" % kind, "", "| run | signal | baseline | d20 | d120 | z20 | z120 | sd x | reacts | twin d20 | twin d120 | note |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for _, r in frame[frame.fault == kind].iterrows():
            digits = 3 if "diameter" in r["signal"] or "IG" in r["signal"] else 1
            out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r["run"], r["signal"], ("%." + str(digits) + "f") % r["base"], fmt(r["d20"], digits), fmt(r["d120"], digits),
                fmt(r["z20"], 1), fmt(r["z"], 1), "-" if r["sd_ratio"] != r["sd_ratio"] else "%.1f" % r["sd_ratio"],
                "YES" if r["reacts"] else "no", fmt(r["twin_d20"], digits), fmt(r["twin_d120"], digits), r["note"]))
        out.append("")
    seen = frame[frame.operator].groupby(["fault", "signal"]).reacts.agg(["sum", "count"]).reset_index()
    out += ["## Summary: runs in which the operator-visible signal reacts", "", "| fault | " + " | ".join(l for l, _, _ in SIGNALS.values()) + " |",
            "|---|" + "---|" * len(SIGNALS)]
    for kind in frame.fault.unique():
        cells = []
        for label, _, _ in SIGNALS.values():
            s = seen[(seen.fault == kind) & (seen.signal == label)]
            cells.append("%d of %d" % (s["sum"].iloc[0], s["count"].iloc[0]) if len(s) else "-")
        out.append("| %s | %s |" % (kind, " | ".join(cells)))
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    rows = [row for path in args.files for row in audit(path)]
    text = report(rows)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
