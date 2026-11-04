"""Camera vs Keyence IG-028 diameter, aligned in time, and the camera coefficient that would make them agree.

    python apps/scripts/compare_camera_ig.py apps/device/retrieval/session_<stamp>.csv [options]

Inputs: the wide CSV of data_retrieval.py (camera samples: diameter_mm, diameter_px, n_diameter, spooler_rpm) and the
100 Hz stream ig_stream_<stamp>.csv written next to it by ig_sensor.py (same Pi clock). Both are found automatically through
session_<stamp>.meta.json unless --stream is given.

Time alignment: the camera and the IG see the same piece of fiber at different moments. With the sensors DISTANCE_MM apart
and the fiber moving at v, the delay is DISTANCE_MM / v, with v estimated as the take-up speed 2*pi*r*rpm/60 (spool radius
r, growing as fiber is wound: pass the current one). Which instrument sees the fiber first is --order:
    ig_first      IG upstream of the camera: camera(t) ~ IG(t - delay)
    camera_first  camera upstream of the IG: camera(t) ~ IG(t + delay)
    auto          try both and keep the one that correlates better (needs the diameter to vary during the run)

Output: a paired CSV (one row per camera sample) and a summary with the camera coefficient fit against the IG.
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd


def load_session(path):
    df = pd.read_csv(path)
    need = ["t_epoch", "diameter_mm", "n_diameter"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        sys.exit("session CSV without columns %s" % missing)
    return df


def find_stream(session_path, given):
    if given:
        return given
    meta_path = session_path[:-4] + ".meta.json"
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as fh:
            name = json.load(fh).get("ig_sensor", {}).get("stream_csv")
        if name:
            return os.path.join(os.path.dirname(session_path), name)
    sys.exit("no IG stream found: pass --stream ig_stream_<stamp>.csv")


def camera_samples(df):
    """One row per NEW camera measurement (n_diameter grew), valid values only."""
    n = pd.to_numeric(df["n_diameter"], errors="coerce")
    new = n.diff().fillna(0) > 0
    out = df[new].copy()
    out["diameter_mm"] = pd.to_numeric(out["diameter_mm"], errors="coerce")
    if "diameter_px" in out.columns:
        out["diameter_px"] = pd.to_numeric(out["diameter_px"], errors="coerce")
    else:
        out["diameter_px"] = np.nan
    return out[(out["diameter_mm"] > 0) & np.isfinite(out["diameter_mm"])]


def take_up_speed_mm_s(df, radius_mm):
    """Spool surface speed per row from the closed-loop rpm (open-loop rpm if that is empty), median over ~5 s."""
    nan = pd.Series(np.nan, index=df.index)
    rpm = pd.to_numeric(df["spooler_rpm"], errors="coerce") if "spooler_rpm" in df.columns else nan
    if rpm.isna().all() and "spooler_rpm_open_loop" in df.columns:
        rpm = pd.to_numeric(df["spooler_rpm_open_loop"], errors="coerce")
    if rpm.isna().all():
        sys.exit("no spooler rpm in the session: pass --delay-s")
    rpm = rpm.abs().ffill().bfill().rolling(51, center=True, min_periods=1).median()
    return 2 * math.pi * radius_mm * rpm / 60.0


def window_means(t_ig, mm_ig, centers, half_width):
    """Mean of mm_ig in [c - hw, c + hw] for each center, and the sample count (needs t_ig sorted)."""
    csum = np.concatenate([[0.0], np.cumsum(mm_ig)])
    lo = np.searchsorted(t_ig, centers - half_width, side="left")
    hi = np.searchsorted(t_ig, centers + half_width, side="right")
    n = hi - lo
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(n > 0, (csum[hi] - csum[lo]) / np.maximum(n, 1), np.nan)
    return mean, n


def pair(cam, delay_s, stream_t, stream_mm, order, half_width):
    shift = -delay_s if order == "ig_first" else delay_s
    t_ig = cam["t_epoch"].to_numpy() + shift
    mean, n = window_means(stream_t, stream_mm, t_ig, half_width)
    return t_ig, mean, n


def correlation(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 5 or np.std(a[ok]) == 0 or np.std(b[ok]) == 0:
        return float("nan")
    return float(np.corrcoef(a[ok], b[ok])[0, 1])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session", help="session_<stamp>.csv written by data_retrieval.py")
    ap.add_argument("--stream", help="ig_stream_<stamp>.csv (default: read from the .meta.json)")
    ap.add_argument("--distance-mm", type=float, default=53.0, help="fiber path between the camera and the IG (default 53)")
    ap.add_argument("--spool-radius-mm", type=float, default=7.6, help="spool radius while taking up (empty spool 7.6)")
    ap.add_argument("--order", choices=["auto", "ig_first", "camera_first"], default="auto")
    ap.add_argument("--delay-s", type=float, help="fixed delay instead of distance / take-up speed")
    ap.add_argument("--window-s", type=float, default=0.3, help="half width of the IG averaging window around each camera sample")
    ap.add_argument("--out", help="paired CSV (default: <session>_paired.csv)")
    args = ap.parse_args()

    df = load_session(args.session)
    stream = pd.read_csv(find_stream(args.session, args.stream))
    stream = stream[np.isfinite(pd.to_numeric(stream["mm"], errors="coerce"))].sort_values("t_epoch")
    t_ig = stream["t_epoch"].to_numpy(float)
    mm_ig = stream["mm"].to_numpy(float)
    if len(t_ig) < 10:
        sys.exit("IG stream has %d usable samples" % len(t_ig))

    speed = take_up_speed_mm_s(df, args.spool_radius_mm)
    cam = camera_samples(df)
    if cam.empty:
        sys.exit("no valid camera samples (diameter_mm > 0 with n_diameter growing)")
    if args.delay_s is not None:
        delay = pd.Series(args.delay_s, index=cam.index)
    else:
        delay = (args.distance_mm / speed.loc[cam.index].clip(lower=1.0)).clip(0.2, 20.0)

    cam_mm = cam["diameter_mm"].to_numpy(float)
    results = {}
    for order in ("ig_first", "camera_first"):
        t_used, ig_mm, n = pair(cam.assign(), delay.to_numpy(float), t_ig, mm_ig, order, args.window_s)
        results[order] = (t_used, ig_mm, n, correlation(cam_mm, ig_mm))
    t_none, ig_none, _ = pair(cam, np.zeros(len(cam)), t_ig, mm_ig, "ig_first", args.window_s)

    print("camera samples: %d   IG samples: %d   median delay: %.2f s   (take-up speed %.1f mm/s)"
          % (len(cam), len(t_ig), float(np.median(delay)), float(np.median(speed.loc[cam.index]))))
    print("correlation camera vs IG:   ig_first %.3f   camera_first %.3f   no delay %.3f"
          % (results["ig_first"][3], results["camera_first"][3], correlation(cam_mm, ig_none)))
    order = args.order
    if order == "auto":
        a, b = results["ig_first"][3], results["camera_first"][3]
        if not (np.isfinite(a) or np.isfinite(b)):
            order = "ig_first"
            print("WARNING: the diameter hardly varies, the order cannot be inferred; assuming ig_first (pass --order)")
        else:
            order = "ig_first" if (b != b or a >= b) else "camera_first"
            if np.isfinite(a) and np.isfinite(b) and abs(a - b) < 0.1:
                print("WARNING: both orders correlate alike (diff %.3f); pass --order if you know it" % abs(a - b))
    print("order used: %s" % order)

    t_used, ig_mm, n, corr = results[order]
    ok = np.isfinite(ig_mm) & (n > 0)
    paired = pd.DataFrame({"t_epoch": cam["t_epoch"].to_numpy(), "camera_mm": cam_mm, "camera_px": cam["diameter_px"].to_numpy(),
                           "delay_s": delay.to_numpy(float), "t_ig_used": t_used, "ig_mm": ig_mm, "n_ig": n})
    paired["ratio_ig_over_camera"] = paired["ig_mm"] / paired["camera_mm"]
    out = args.out or args.session[:-4] + "_paired.csv"
    paired.to_csv(out, index=False)
    p = paired[ok]
    if len(p) < 3:
        sys.exit("fewer than 3 camera samples fall inside the IG record")

    ratio = p["ratio_ig_over_camera"].to_numpy(float)
    med = float(np.median(ratio))
    mad = float(np.median(np.abs(ratio - med)))
    keep = np.abs(ratio - med) <= max(5 * 1.4826 * mad, 1e-9)
    p = p[keep]
    err_before = p["camera_mm"] - p["ig_mm"]
    print("\npaired samples: %d of %d camera samples (outliers removed: %d)" % (len(p), len(paired), int((~keep).sum())))
    print("IG mean %.3f mm   camera mean %.3f mm   ratio IG/camera (median) %.3f" % (p["ig_mm"].mean(), p["camera_mm"].mean(), med))
    print("camera error vs IG as logged:   bias %+.3f mm   RMSE %.3f mm   corr %.3f"
          % (err_before.mean(), float(np.sqrt((err_before ** 2).mean())), corr))

    coef_now = pd.to_numeric(df.get("diameter_coefficient_mm_per_px"), errors="coerce").dropna()
    if len(coef_now):
        c0 = float(coef_now.median())
        print("\ncamera coefficient now: %.6f mm/px" % c0)
        print("  scaled by the median ratio:   %.6f mm/px" % (c0 * med))
    px = p["camera_px"].to_numpy(float)
    if np.isfinite(px).all() and (px > 0).all():
        c_ls = float((p["ig_mm"].to_numpy(float) * px).sum() / (px ** 2).sum())
        pred = c_ls * px
        err_after = pred - p["ig_mm"].to_numpy(float)
        print("  least squares on pixels:      %.6f mm/px   (RMSE after %.3f mm)" % (c_ls, float(np.sqrt((err_after ** 2).mean()))))
        print("  (a straight scale cannot fix an offset: if the RMSE stays high the camera width itself is noisy)")
    print("\npaired CSV: %s" % out)


if __name__ == "__main__":
    main()
