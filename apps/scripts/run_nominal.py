"""Nominal run: no faults, V3.0 setpoints. Prints quality and saves the log to outputs/nominal.csv."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from twin import FrEDTwin, quality


def main():
    df = FrEDTwin(seed=1).run()
    q = quality(df)
    print(f"cpk={q['cpk']:.2f}  yield={q['yield_pct']:.1f}%  mean_err={q['mean_error_mm']:+.4f} mm  "
          f"std={q['std_mm']:.4f} mm  fail_t={q['fail_t']}")
    cols = ["t", "hot_end_temperature", "heater_pwm", "rpm", "motor_pwm", "target_rpm",
            "take_up_speed", "spool_radius", "fiber_diameter", "measured_diameter", "HI"]
    print(df[cols].iloc[::600].round(3).to_string(index=False))
    os.makedirs("outputs", exist_ok=True)
    df.to_csv("outputs/nominal.csv", index=False)


if __name__ == "__main__":
    main()
