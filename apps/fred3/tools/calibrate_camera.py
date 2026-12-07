"""Calibrates the camera width (px) to mm and writes it to calibration.yaml (width_mm_per_px, width_offset_mm).

Two ways:

  python3 calibrate_camera.py from-run results/session_<stamp>.csv [--lag-s 0|auto] [--linear] [--dry-run]
      Uses a run recorded with the IG-028: every saved frame is measured again with fiber_width.measure and paired with
      the IG mean around the capture time (+ lag: the IG and the camera see the fiber at different points). Frames that
      are not valid or out of focus (sharpness below --min-sharpness, default half the median) are left out.
      Default fit: proportional (mm = k * px), because one run covers a narrow diameter range (~0.2-0.4 mm) where an
      offset cannot be told apart from noise. --linear fits mm = a * px + b.
      Writes results/calibration_<stamp>.csv with every frame's measurement, to look at.

  python3 calibrate_camera.py gauges [--frames 50]
      With the GUI CLOSED (it holds the camera): put wires / pin gauges of known diameter where the fiber passes, type
      each diameter, 50 frames are measured per gauge. Two or more gauges -> mm = a * px + b; one -> proportional.
      This is the reference method: it does not depend on the IG or on fiber motion.
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))   # apps/fred3: python/twin holds the camera model and the result paths
from python.twin import fiber_width as fw  # noqa: E402
from python.twin import paths  # noqa: E402
IG_HALF_WINDOW_S = 0.3


# ---- fits ---------------------------------------------------------------------------------------------------------
def robust_fit(px, mm, linear, rounds=3):
    """Least squares with 3-MAD outlier rejection. Returns (a, b, mask of kept points)."""
    keep = np.ones(len(px), bool)
    a, b = 0.0, 0.0
    for _ in range(rounds):
        if linear:
            a, b = np.polyfit(px[keep], mm[keep], 1)
        else:
            a, b = float(np.sum(px[keep] * mm[keep]) / np.sum(px[keep] ** 2)), 0.0
        res = mm - (a * px + b)
        mad = np.median(np.abs(res[keep] - np.median(res[keep]))) * 1.4826
        if mad <= 0:
            break
        keep = np.abs(res) <= 3 * mad
    return float(a), float(b), keep


def report(name, px, mm, a, b):
    pred = a * px + b
    err = mm - pred
    r = np.corrcoef(px, mm)[0, 1] if len(px) > 2 else float("nan")
    print("  %-13s mm = %.6f * px %+.4f   r=%.3f   median |error| %.4f mm   bias %+.4f mm"
          % (name, a, b, r, np.median(np.abs(err)), np.mean(err)))


# ---- from a recorded run ------------------------------------------------------------------------------------------
def ig_between(stream_t, stream_cum, t0, t1):
    i0, i1 = np.searchsorted(stream_t, t0), np.searchsorted(stream_t, t1)
    n = i1 - i0
    out = np.full(len(t0), np.nan)
    ok = n > 0
    out[ok] = (stream_cum[i1[ok]] - stream_cum[i0[ok]]) / n[ok]
    return out


def from_run(args):
    import pandas as pd
    session = os.path.abspath(args.session)
    folder = os.path.dirname(session)
    stamp = os.path.basename(session)[len("session_"):-len(".csv")]
    meta_path = session[:-4] + ".meta.json"
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
    index_csv = os.path.join(folder, meta.get("frames", {}).get("index_csv", "frames_%s.csv" % stamp))
    frames_dir = os.path.join(folder, meta.get("frames", {}).get("dir", "frames_%s" % stamp))
    stream_csv = os.path.join(folder, meta.get("ig_sensor", {}).get("stream_csv", "ig_stream_%s.csv" % stamp))
    for p in (index_csv, frames_dir, stream_csv):
        if not os.path.exists(p):
            sys.exit("missing %s" % p)

    idx = pd.read_csv(index_csv)
    print("measuring %d frames from %s ..." % (len(idx), frames_dir))
    rows = []
    t_start = time.time()
    for i, r in enumerate(idx.itertuples()):
        binary = cv2.imread(os.path.join(frames_dir, r.binary_png), cv2.IMREAD_GRAYSCALE)
        raw = cv2.imread(os.path.join(frames_dir, r.raw_png))
        if binary is None or raw is None:
            continue
        gray = cv2.cvtColor(fw.crop_rows(raw), cv2.COLOR_BGR2GRAY)
        m = fw.measure(binary, gray)
        m.update({"frame_id": r.frame_id, "t_epoch": r.t_epoch, "legacy_px": r.diameter_px})
        rows.append(m)
        if (i + 1) % 500 == 0:
            print("  %d frames, %.0f s" % (i + 1, time.time() - t_start))
    df = pd.DataFrame(rows)

    st = pd.read_csv(stream_csv)
    st = st[np.isfinite(pd.to_numeric(st["mm"], errors="coerce"))].sort_values("t_epoch")
    stream_t = st["t_epoch"].to_numpy(float)
    stream_cum = np.r_[0.0, np.cumsum(st["mm"].to_numpy(float))]

    sharp = df.loc[df.valid, "sharpness"]
    min_sharp = args.min_sharpness if args.min_sharpness is not None else 0.5 * float(np.nanmedian(sharp))
    print("\nframes: %d   valid band: %d   sharpness of valid frames p10/p50/p90: %.3f / %.3f / %.3f   min used: %.3f"
          % (len(df), int(df.valid.sum()), *np.nanpercentile(sharp, [10, 50, 90]), min_sharp))

    def paired(lag):
        ig = ig_between(stream_t, stream_cum, df.t_epoch.to_numpy() + lag - IG_HALF_WINDOW_S,
                        df.t_epoch.to_numpy() + lag + IG_HALF_WINDOW_S)
        use = (df.valid & (df.sharpness >= min_sharp) & np.isfinite(ig) & (ig >= args.min_ig) & (ig <= args.max_ig)).to_numpy()
        return ig, use

    lag = 0.0
    if args.lag_s == "auto":
        best = None
        for cand in np.arange(-20, 20.01, 0.5):
            ig, use = paired(cand)
            if use.sum() < 50:
                continue
            a = pd.Series(df.width_px.to_numpy()[use]).rolling(5, center=True).median()
            b = pd.Series(ig[use]).rolling(5, center=True).median()
            c = a.corr(b)
            if best is None or c > best[1]:
                best = (cand, c)
        lag = best[0] if best else 0.0
        print("lag search: best %+.1f s (corr of 5-frame medians %.3f)" % (lag, best[1] if best else float("nan")))
    else:
        lag = float(args.lag_s)
    ig, use = paired(lag)
    df["ig_mm"] = ig
    df["used"] = use
    px, mm = df.width_px.to_numpy()[use], ig[use]
    if len(px) < 30:
        sys.exit("only %d usable frames (valid, sharp, IG in range): nothing written" % len(px))
    print("frames used: %d   IG range p5-p95: %.3f - %.3f mm   width p5-p95: %.1f - %.1f px"
          % (len(px), *np.percentile(mm, [5, 95]), *np.percentile(px, [5, 95])))

    print("\nfits (lag %+.1f s):" % lag)
    a1, b1, k1 = robust_fit(px, mm, linear=False)
    report("proportional", px[k1], mm[k1], a1, b1)
    a2, b2, k2 = robust_fit(px, mm, linear=True)
    report("linear", px[k2], mm[k2], a2, b2)
    legacy = df.legacy_px.to_numpy()[use]
    ok = legacy > 0
    if ok.sum() > 30:
        print("  (old method, same frames: r=%.3f between its px and the IG)" % np.corrcoef(legacy[ok], mm[ok])[0, 1])
    sm_px = pd.Series(px).rolling(5, center=True).median()
    sm_mm = pd.Series(mm).rolling(5, center=True).median()
    print("  5-frame medians: r=%.3f" % sm_px.corr(sm_mm))

    out_csv = os.path.join(folder, "calibration_%s.csv" % stamp)
    df.to_csv(out_csv, index=False)
    print("\nper-frame measurements: %s" % out_csv)

    if args.linear:
        span = np.percentile(mm, 95) - np.percentile(mm, 5)
        if span < 0.15:
            print("WARNING: the IG covers only %.3f mm in this run; the linear offset is poorly determined" % span)
        cal = fw.Calibration(a2, b2, "from-run %s, lag %+.1f s, %d frames, linear" % (stamp, lag, int(k2.sum())), min_sharp)
    else:
        cal = fw.Calibration(a1, 0.0, "from-run %s, lag %+.1f s, %d frames, proportional" % (stamp, lag, int(k1.sum())),
                             min_sharp)
    finish(cal, args.dry_run)


# ---- gauges ---------------------------------------------------------------------------------------------------------
def gauges(args):
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        sys.exit("cannot open camera %s (close the FrED GUI first)" % args.camera)
    out_dir = os.path.join(paths.results_dir(), "gauges_%s" % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(out_dir, exist_ok=True)
    points = []
    sharp_all = []
    print("Put a gauge where the fiber passes (same place and focus). Empty line to finish.")
    while True:
        text = input("gauge diameter in mm: ").strip()
        if not text:
            break
        try:
            d = float(text)
        except ValueError:
            print("  not a number")
            continue
        widths, sharp = [], []
        last = None
        for _ in range(args.frames):
            ok, bgr = cap.read()
            if not ok:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            gray, binary = fw.preprocess(fw.crop_rows(rgb))
            m = fw.measure(binary, gray)
            last = (bgr, binary)
            if m["valid"]:
                widths.append(m["width_px"])
                sharp.append(m["sharpness"])
        if last is not None:
            cv2.imwrite(os.path.join(out_dir, "gauge_%.3fmm_raw.png" % d), last[0])
            cv2.imwrite(os.path.join(out_dir, "gauge_%.3fmm_binary.png" % d), last[1])
        if len(widths) < args.frames // 2:
            print("  only %d of %d frames valid: check the image in %s and repeat" % (len(widths), args.frames, out_dir))
            continue
        w = float(np.median(widths))
        print("  %.3f mm -> %.2f px (frame-to-frame std %.2f px, sharpness %.3f)" % (d, w, np.std(widths), np.median(sharp)))
        points.append((d, w))
        sharp_all.extend(x for x in sharp if np.isfinite(x))
    cap.release()
    if not points:
        sys.exit("no gauges measured: nothing written")
    mm = np.array([p[0] for p in points])
    px = np.array([p[1] for p in points])
    with open(os.path.join(out_dir, "points.csv"), "w", encoding="utf-8") as fh:
        fh.write("diameter_mm,width_px\n" + "".join("%.4f,%.3f\n" % p for p in points))
    min_sharp = 0.5 * float(np.median(sharp_all)) if sharp_all else 0.0
    if len(points) == 1:
        cal = fw.Calibration(mm[0] / px[0], 0.0, "gauges %s, 1 point" % os.path.basename(out_dir), min_sharp)
    else:
        a, b = np.polyfit(px, mm, 1)
        for d, w in points:
            print("  %.3f mm: fit gives %.4f mm (error %+.4f)" % (d, a * w + b, a * w + b - d))
        cal = fw.Calibration(a, b, "gauges %s, %d points" % (os.path.basename(out_dir), len(points)), min_sharp)
    finish(cal, args.dry_run)


def finish(cal, dry_run):
    old = fw.load_calibration()
    print("\nnew calibration: %r" % cal)
    print("previous:        %r" % old if old else "previous:        none")
    if dry_run:
        print("--dry-run: calibration.yaml not changed")
        return
    fw.save_calibration(cal)
    print("written to %s" % fw.CALIBRATION_PATH)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("from-run", help="calibrate against the IG-028 of a recorded run")
    r.add_argument("session", help="results/session_<stamp>.csv")
    r.add_argument("--lag-s", default="0", help="IG time shift in s, or 'auto' to search -20..20 s")
    r.add_argument("--min-ig", type=float, default=0.1)
    r.add_argument("--max-ig", type=float, default=1.0)
    r.add_argument("--min-sharpness", type=float, default=None, help="default: half the median of the run")
    r.add_argument("--linear", action="store_true", help="write mm = a*px + b instead of mm = k*px")
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(func=from_run)
    g = sub.add_parser("gauges", help="calibrate with gauges of known diameter (GUI closed)")
    g.add_argument("--frames", type=int, default=50)
    g.add_argument("--camera", type=int, default=0)
    g.add_argument("--dry-run", action="store_true")
    g.set_defaults(func=gauges)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
