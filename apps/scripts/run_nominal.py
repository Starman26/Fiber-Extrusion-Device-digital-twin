"""Nominal run: no faults, MIT FrED profile (93 degC, 30 rpm, 0.2 rpm feed). Prints quality and saves the log to outputs/nominal.csv."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from twin import FrEDTwin, quality


def main():
    twin = FrEDTwin(seed=1, t_end=900.0, temperature_gains={"kp": 1.5, "ki": 0.01, "kd": 0.05}, fail_hold=float("inf"))
    df = twin.run()
    q = quality(df, d_sp=twin.setpoints["diameter"])
    print(f"cpk={q['cpk']:.2f}  yield={q['yield_pct']:.1f}%  mean_err={q['mean_error_mm']:+.4f} mm  "
          f"std={q['std_mm']:.4f} mm  fail_t={q['fail_t']}")
    cols = ["t", "hot_end_temperature", "heater_pwm", "rpm", "motor_pwm", "target_rpm",
            "take_up_speed", "spool_radius", "fiber_diameter", "measured_diameter", "HI"]
    print(df[cols].iloc[::600].round(3).to_string(index=False))
    os.makedirs("outputs", exist_ok=True)
    df.to_csv("outputs/nominal.csv", index=False)


if __name__ == "__main__":
    main()
