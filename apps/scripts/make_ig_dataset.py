"""Twin-ready dataset: the session CSV of data_retrieval.py with the diameter coming from the Keyence IG-028 instead of the camera.

    python apps/scripts/make_ig_dataset.py validation/data/retrieval/session_<stamp>.csv [options]

The output session_<stamp>_ig.csv has every column of the input plus:
    diameter_mm            IG diameter [mm], mean of the 100 Hz stream over each 0.1 s row, zero-corrected (this REPLACES the
                           camera value, so replay/compare tools that read diameter_mm use the sensor without changes)
    diameter_camera_mm     the original camera value
    diameter_ig_raw_mm     IG mean before the zero/gain correction
    diameter_ig_n          IG samples inside the row (about 10 at 100 Hz; 0 = no data, diameter_mm is empty)
    ig_fiber_present       1 when the IG sees the fiber (raw above the beam-free level + --present-mm), else 0

Correction: diameter = (raw - zero) * gain.
  zero  the beam-free reading. 'auto' takes the median of the IG samples below --free-below-mm (the run's no-fiber stretches),
        'none' disables it, or give a number. With no object the sensor should read 0; the chain adds an offset (~0.04 mm).
  gain  1.0 until the sensor is calibrated against a thin gauge near the fiber diameter (calibration.json was made at 4-7 mm).
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd


def find_stream(session_path, given):
    if given:
        return given
    meta = session_path[:-4] + ".meta.json"
    if os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            name = json.load(fh).get("ig_sensor", {}).get("stream_csv")
        if name:
            return os.path.join(os.path.dirname(session_path), name)
    sys.exit("no IG stream found: pass --stream ig_stream_<stamp>.csv")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session")
    ap.add_argument("--stream")
    ap.add_argument("--zero", default="auto", help="'auto', 'none' or a value in mm (default auto)")
    ap.add_argument("--gain", type=float, default=1.0, help="multiplies (raw - zero); from a thin-gauge calibration")
    ap.add_argument("--free-below-mm", type=float, default=0.06, help="raw readings below this count as beam free (auto zero)")
    ap.add_argument("--present-mm", type=float, default=0.10, help="fiber present when raw > zero + this")
    ap.add_argument("--start-s", type=float, help="drop rows before this t_s")
    ap.add_argument("--end-s", type=float, help="drop rows after this t_s")
    ap.add_argument("--out")
    args = ap.parse_args()

    df = pd.read_csv(args.session, low_memory=False)
    if "t_epoch" not in df.columns:
        sys.exit("session CSV without t_epoch")
    g = pd.read_csv(find_stream(args.session, args.stream))
    g = g[np.isfinite(pd.to_numeric(g["mm"], errors="coerce"))].sort_values("t_epoch")
    t_ig = g["t_epoch"].to_numpy(float)
    mm_ig = g["mm"].to_numpy(float)

    # mean of the IG samples in (previous row, this row]
    t_row = df["t_epoch"].to_numpy(float)
    edges = np.concatenate([[t_row[0] - np.median(np.diff(t_row))], t_row])
    csum = np.concatenate([[0.0], np.cumsum(mm_ig)])
    hi = np.searchsorted(t_ig, edges[1:], side="right")
    lo = np.searchsorted(t_ig, edges[:-1], side="right")
    n = hi - lo
    with np.errstate(invalid="ignore", divide="ignore"):
        raw = np.where(n > 0, (csum[hi] - csum[lo]) / np.maximum(n, 1), np.nan)

    if args.zero == "auto":
        free = mm_ig[mm_ig < args.free_below_mm]
        if len(free) >= 500:   # at least ~5 s of beam-free data
            zero = float(np.median(free))
            print("zero (beam free): %.4f mm from %d samples (%.0f s)" % (zero, len(free), len(free) / 100.0))
        else:
            zero = 0.0
            print("WARNING: no beam-free stretch long enough in this run: zero = 0 (pass --zero)")
    elif args.zero == "none":
        zero = 0.0
    else:
        zero = float(args.zero)
    diameter = (raw - zero) * args.gain

    out = df.copy()
    out["diameter_camera_mm"] = pd.to_numeric(df.get("diameter_mm"), errors="coerce")
    out["diameter_ig_raw_mm"] = np.round(raw, 4)
    out["diameter_ig_n"] = n
    out["ig_fiber_present"] = (raw > zero + args.present_mm).astype(int)
    out["diameter_mm"] = np.round(np.where(n > 0, diameter, np.nan), 4)
    if args.start_s is not None:
        out = out[out["t_s"] >= args.start_s]
    if args.end_s is not None:
        out = out[out["t_s"] <= args.end_s]

    path = args.out or args.session[:-4] + "_ig.csv"
    out.to_csv(path, index=False)

    d = out["diameter_mm"]
    present = out["ig_fiber_present"] == 1
    print("rows: %d (%.0f s)   with IG data: %d   fiber present: %d rows (%.0f s)"
          % (len(out), out["t_s"].iloc[-1] - out["t_s"].iloc[0], int((out["diameter_ig_n"] > 0).sum()), int(present.sum()), present.sum() * 0.1))
    if present.any():
        dp = d[present]
        print("diameter with fiber: median %.3f mm   p5 %.3f   p95 %.3f   sd %.3f" % (dp.median(), dp.quantile(.05), dp.quantile(.95), dp.std()))
    print("written: %s" % path)


if __name__ == "__main__":
    main()
