"""Verification checks: hand calculations, conservation laws, determinism and physical direction of each effect."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from twin import FrEDTwin, Fault

RESULTS = []


def check(name, expected, obtained, tol):
    ok = abs(expected - obtained) <= tol
    RESULTS.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:<58} expected {expected:>9.4f}   got {obtained:>9.4f}")


def check_true(name, condition, detail):
    RESULTS.append(bool(condition))
    print(f"  [{'PASS' if condition else 'FAIL'}] {name:<58} {detail}")


def run(t_end=150.0, faults=(), seed=1, noise=0.0, **overrides):
    twin = FrEDTwin(faults=faults, seed=seed, t_end=t_end, fail_hold=float("inf"))
    twin.blocks["camera"].params["sigma_px"] = noise
    for key, value in overrides.items():
        block, param = key.split("__")
        blk = twin.blocks[block]
        (blk.params if param in blk.params else blk.health)[param] = value
        blk.reset()
    return twin.run()


def main():
    base = run()
    row = base[base.t > 100].iloc[-1]

    print("\n1. Hand calculations against the simulator (last logged step)")
    v_f = 0.35 / 60.0 * 75.0
    check("feed speed = rpm/60 * advance [mm/s]", v_f, row.feed_speed, 1e-9)
    check("flow rate = pi/4 * D_r^2 * v_f * eta [mm^3/s]", math.pi / 4 * 36.0 * v_f * row.melt_efficiency, row.flow_rate, 1e-9)
    check("take-up speed = 2 pi r rpm / 60 [mm/s]", 2 * math.pi * row.spool_radius * row.rpm / 60.0, row.take_up_speed, 0.05)
    check("diameter = sqrt(4Q / (pi v_t)) [mm]", math.sqrt(4 * row.flow_rate / (math.pi * row.take_up_speed)), row.fiber_diameter, 1e-9)

    print("\n2. Conservation laws")
    check("mass balance: pi/4 d^2 v_t = Q [mm^3/s]", row.flow_rate, math.pi / 4 * row.fiber_diameter ** 2 * row.take_up_speed, 1e-9)
    steady = base[base.t > 100]
    check("heater steady state: T = T_amb + K * mean(u_h) [C]", 25.0 + 12.0 * steady.heater_pwm.mean(), steady.hot_end_temperature.mean(), 0.5)
    check("motor steady state: rpm = K * mean(u_m)", 0.25 * steady.motor_pwm.mean(), steady.rpm.mean(), 0.3)

    print("\n3. Determinism")
    a, b = run(seed=7, noise=0.5), run(seed=7, noise=0.5)
    c = run(seed=8, noise=0.5)
    check_true("same seed gives identical runs", a.fiber_diameter.equals(b.fiber_diameter), "")
    check_true("different seed changes only the noise", not a.measured_diameter.equals(c.measured_diameter)
               and abs(a.fiber_diameter.iloc[-1] - c.fiber_diameter.iloc[-1]) < 0.02, "")

    print("\n4. Physical direction of each effect (diameter at t = 150 s, open comparison)")
    d0 = base.fiber_diameter.iloc[-1]

    def effect(name, expected_sign, **kw):
        d = run(**kw).fiber_diameter.iloc[-1]
        sign = "thicker" if d > d0 else "thinner"
        check_true(name, (d - d0) * expected_sign > 0, f"{d0:.3f} -> {d:.3f} mm ({sign})")

    effect("more feed (stepper advance +20 %) -> thicker", +1, stepper__advance_per_rev=90.0)
    effect("thicker rod (6 -> 7 mm) -> thicker", +1, nozzle__rod_diameter=7.0)
    effect("bigger spool core (5 -> 8 mm) -> thinner", -1, spool__r0=8.0)
    effect("nozzle clog 40 % -> thinner", -1, faults=[Fault("nozzle", "clog", 60.0, 0.4)])
    effect("stepper step loss 30 % -> thinner", -1, faults=[Fault("stepper", "step_loss", 60.0, 0.3)])
    effect("belt slip 30 % -> thicker", +1, faults=[Fault("spool", "belt_slip", 60.0, 0.3)])
    effect("camera bias +0.1 mm -> real fiber thinner", -1, faults=[Fault("camera", "bias", 60.0, 0.1)])

    print("\n5. Limits")
    cold = run(t_end=60.0, faults=[Fault("heater", "efficiency", 0.0, 0.0)])
    check("heater off -> no flow [mm^3/s]", 0.0, cold.flow_rate.iloc[-1], 1e-12)
    check("heater off -> temperature stays at ambient [C]", 25.0, cold.hot_end_temperature.iloc[-1], 1e-6)
    open_c = run(t_end=200.0, faults=[Fault("thermistor", "open_circuit", 60.0, 1.0)])
    check_true("thermistor open circuit -> heater saturates and overheats", open_c.heater_pwm.iloc[-1] == 15
               and open_c.hot_end_temperature.iloc[-1] > 140.0, f"u_h = {open_c.heater_pwm.iloc[-1]:.0f}, T = {open_c.hot_end_temperature.iloc[-1]:.1f} C")

    print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed\n")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
