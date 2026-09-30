"""Quality vector X computed from the true fiber diameter after warm-up. Tolerance delta to be defined."""
import math

from twin.control.loops import SETPOINTS


def quality(df, d_sp=None, delta=0.05, warmup=200.0) -> dict:
    d_sp = SETPOINTS["diameter"] if d_sp is None else d_sp
    s = df[df.t > warmup].fiber_diameter
    mu, sigma = float(s.mean()), float(s.std())
    usl, lsl = d_sp + delta, d_sp - delta
    cpk = min(usl - mu, mu - lsl) / (3.0 * sigma) if sigma > 0 else math.inf
    return {
        "cpk": cpk,
        "yield_pct": 100.0 * float(((s - d_sp).abs() <= delta).mean()),
        "mean_error_mm": mu - d_sp,
        "std_mm": sigma,
        "fail_t": df.attrs.get("fail_t"),
    }
