"""Command-line simulator: live signals in the terminal and quality metrics at the end.

Examples
    python apps/scripts/simulate.py
    python apps/scripts/simulate.py --t-end 600 --every 30
    python apps/scripts/simulate.py --set spool.width=80 --set heater.K=16
    python apps/scripts/simulate.py --fault nozzle.clog=0.5@120:ramp:200
    python apps/scripts/simulate.py --fault thermistor.open_circuit=1@100
    python apps/scripts/simulate.py --firmware-sign --csv outputs/firmware_sign.csv
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin import FrEDTwin, Fault, quality

COLUMNS = [
    ("t", "t[s]", 7, 0), ("hot_end_temperature", "T[C]", 7, 1), ("heater_pwm", "u_h", 5, 0),
    ("target_rpm", "rpm_sp", 7, 1), ("rpm", "rpm", 7, 1), ("motor_pwm", "u_m", 6, 0),
    ("flow_rate", "Q[mm3/s]", 9, 2), ("take_up_speed", "v_t[mm/s]", 10, 2), ("spool_radius", "r[mm]", 7, 2),
    ("fiber_diameter", "d[mm]", 7, 3), ("measured_diameter", "d_meas", 7, 3), ("HI", "HI", 5, 2),
]


def parse_override(text):
    target, value = text.split("=")
    block, param = target.split(".")
    return block, param, float(value)


def parse_fault(text):
    target, rest = text.split("=")
    block, param = target.split(".")
    value, schedule = rest.split("@")
    parts = schedule.split(":")
    mode = parts[1] if len(parts) > 1 else "step"
    duration = float(parts[2]) if len(parts) > 2 else 60.0
    return Fault(block, param, t_start=float(parts[0]), value=float(value), mode=mode, duration=duration)


def build_parser():
    p = argparse.ArgumentParser(description="FrED digital twin simulator")
    p.add_argument("--t-end", type=float, default=300.0, help="simulated time [s]")
    p.add_argument("--every", type=float, default=20.0, help="print interval [s]")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--warmup", type=float, default=60.0, help="time excluded from metrics and failure detection [s]")
    p.add_argument("--machine", choices=("mit", "v3"), default="mit", help="control loops and sensor timing: MIT GUI (default) or V3.0 firmware")
    p.add_argument("--d-sp", type=float, default=None, help="diameter setpoint [mm], default 0.35 (mit)")
    p.add_argument("--t-sp", type=float, default=None, help="temperature setpoint [C], default 93 (mit)")
    p.add_argument("--rpm-sp", type=float, default=None, help="spooler setpoint [rpm], default 30")
    p.add_argument("--feed", type=float, default=None, help="extrusion stepper speed [rpm], default 0.2 (mit)")
    p.add_argument("--kp", type=float, default=None, help="temperature PID Kp (mit)")
    p.add_argument("--ki", type=float, default=None, help="temperature PID Ki (mit)")
    p.add_argument("--kd", type=float, default=None, help="temperature PID Kd (mit)")
    p.add_argument("--first-dt", type=float, default=None, help="replicate the GUI windup: seconds before the loop was started (mit)")
    p.add_argument("--delta", type=float, default=0.05, help="diameter tolerance [mm]")
    p.add_argument("--set", action="append", default=[], metavar="block.param=value", help="override a param or health value")
    p.add_argument("--fault", action="append", default=[], metavar="block.param=value@t[:mode[:duration]]",
                   help="inject a fault; mode is step, ramp or saxena")
    p.add_argument("--firmware-sign", action="store_true", help="close the diameter loop with the firmware sign")
    p.add_argument("--no-stop", action="store_true", help="keep running after the failure criterion is met")
    p.add_argument("--csv", default=None, help="save the full log to this path")
    p.add_argument("--handcoded", action="store_true", help="use the reference physics in twin/components instead of twin/model_definition.py")
    return p


def main():
    args = build_parser().parse_args()
    gains = {k: v for k, v in (("kp", args.kp), ("ki", args.ki), ("kd", args.kd)) if v is not None}
    twin = FrEDTwin(faults=[parse_fault(f) for f in args.fault], seed=args.seed, t_end=args.t_end,
                    warmup=args.warmup, diameter_sign=1.0 if args.firmware_sign else -1.0,
                    fail_hold=float("inf") if args.no_stop else 10.0, machine=args.machine,
                    diameter_setpoint=args.d_sp, temperature_setpoint=args.t_sp, rpm_setpoint=args.rpm_sp, feed_rpm=args.feed,
                    temperature_gains=gains, first_dt=args.first_dt,
                    physics="handcoded" if args.handcoded else "model")
    print(f"machine: {args.machine}  physics: {'twin/components (hand-coded reference)' if args.handcoded else 'twin/model_definition.py'}")
    for block, param, value in map(parse_override, args.set):
        blk = twin.blocks[block]
        target = blk.params if param in blk.params else blk.health
        if param not in target:
            raise SystemExit(f"{block} has no param or health '{param}'")
        target[param] = value
        blk.reset()

    print("  ".join(f"{title:>{width}}" for _, title, width, _ in COLUMNS))
    state = {"next": 0.0}

    def on_row(row):
        if row["t"] + 1e-9 >= state["next"]:
            print("  ".join(f"{row[key]:>{width}.{decimals}f}" for key, _, width, decimals in COLUMNS))
            state["next"] += args.every

    df = twin.run(on_row=on_row)
    d_sp = twin.setpoints["diameter"]
    q = quality(df, d_sp=d_sp, delta=args.delta, warmup=args.warmup)

    print()
    print(f"Quality after {args.warmup:.0f} s warm-up (setpoint {d_sp:.2f} mm, tolerance +-{args.delta} mm)")
    print(f"  Cpk          {q['cpk']:8.2f}")
    print(f"  Yield        {q['yield_pct']:8.1f} %")
    print(f"  Mean error   {q['mean_error_mm']:+8.4f} mm")
    print(f"  Std          {q['std_mm']:8.4f} mm")
    print(f"  Failure at   {'none' if q['fail_t'] is None else format(q['fail_t'], '.1f') + ' s'}")
    margins = df[[c for c in df.columns if c.startswith("m_")]].iloc[-1]
    print(f"  Limiting margin at end: {margins.idxmin()} = {margins.min():.2f}")

    if args.csv:
        os.makedirs(os.path.dirname(args.csv) or ".", exist_ok=True)
        df.to_csv(args.csv, index=False)
        print(f"  Log saved to {args.csv}")


if __name__ == "__main__":
    main()
