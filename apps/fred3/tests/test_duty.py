"""Closed-loop heater duty replay (python/twin/duty.py) against a simulated ESP32 with the firmware loops, in simulated time.

    python tests/test_duty.py            (from the GUI folder; no Qt, no hardware, a few seconds)

The simulated ESP32 runs the firmware PIDs (temperature 0.2 s on its own noisy ADC read, spooler 10 ms on a quantized
encoder) on a toy plant and sends a STATUS dict every 100 ms. With the stock firmware its duty bytes stay at 0 in closed
loop; with the twin firmware they carry the PID outputs. Exit code 0 only when every check passed.
"""
import importlib
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, ROOT)
os.environ.pop("FRED3_DUTY", None)

from python.twin import duty, hooks  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print("%s  %s%s" % ("ok  " if ok else "FAIL", name, "" if ok else "   <- %s" % (detail,)))
    if not ok:
        FAILED.append(name)


class Esp32:
    """Firmware loops of EduFrED_V3.0_ESP32 on a toy plant, 10 ms steps."""
    COUNTS_PER_REV = 4704.0

    def __init__(self, stock, seed=1):
        self.rng = random.Random(seed)
        self.stock = stock
        self.T, self.rpm, self.angle_counts = 22.0, 0.0, 0.0
        self.temp_on = self.motor_on = False
        self.target_T, self.kt = 0.0, (1.0, 0.05, 0.3)
        self.target_rpm, self.km = 0.0, (1.5, 0.8, 0.0)
        self.T_f, self.prev_T, self.i_t, self.heat_out = 0.0, 0.0, 0.0, 0
        self.prev_count, self.rpm_meas, self.prev_rpm, self.i_m, self.motor_out = 0, 0.0, 0.0, 0.0, 0.0
        self.heat_byte = self.motor_byte = 0
        self.k = 0

    def adc(self):
        return self.T + self.rng.gauss(0.0, 0.3)

    def step(self):
        self.k += 1
        self.T += 0.01 * (40.0 * self.heat_out / 255.0 * 20.0 - 0.02 * (self.T - 22.0))
        rpm_ss = max(0.0, 0.47 * self.motor_out * 100.0 / 255.0 + (13.2 if self.motor_out > 20 else 0.0))
        self.rpm += 0.01 / 0.4 * (rpm_ss - self.rpm)
        self.angle_counts += self.rpm / 60.0 * 0.01 * self.COUNTS_PER_REV

        count = int(self.angle_counts)
        self.rpm_meas = abs((count - self.prev_count) / self.COUNTS_PER_REV / 0.01 * 60.0)
        self.prev_count = count
        if not self.motor_on:
            self.i_m, self.prev_rpm, self.motor_out = 0.0, self.rpm_meas, 0.0
        else:
            e = self.target_rpm - self.rpm_meas
            self.i_m += e * 0.01
            d = (self.rpm_meas - self.prev_rpm) / 0.01
            self.prev_rpm = self.rpm_meas
            kp, ki, kd = self.km
            self.motor_out = min(255.0, max(0.0, kp * e + ki * self.i_m - kd * d))
            if not self.stock:
                self.motor_byte = int(self.motor_out)

        if self.k % 20 == 0:
            self.T_f += 0.3 * (self.adc() - self.T_f)
            if not self.temp_on:
                self.i_t, self.prev_T = 0.0, self.T_f
            else:
                if self.T_f >= self.target_T + 10.0:
                    out = 0.0
                else:
                    e = self.target_T - self.T_f
                    self.i_t = min(50.0, max(-50.0, self.i_t + e * 0.2))
                    d = (self.T_f - self.prev_T) / 0.2
                    self.prev_T = self.T_f
                    kp, ki, kd = self.kt
                    out = min(15.0, max(0.0, kp * e + ki * self.i_t - kd * d))
                self.heat_out = int(out)
                if not self.stock:
                    self.heat_byte = self.heat_out

    def status(self):
        return {"target_rpm": self.target_rpm, "rpm": round(self.rpm_meas, 3), "diameter": 0.0, "target_diameter": 0.0,
                "temperature": round(self.adc(), 2), "target_temperature": self.target_T,
                "heat_duty": self.heat_byte, "motor_duty": self.motor_byte, "fan_duty": 0, "extruder_active": False,
                "temperature_control_active": self.temp_on, "motor_control_active": self.motor_on,
                "diameter_control_active": False, "communication_fault": False}


def run(stock, mode="auto", seconds=900.0):
    os.environ["FRED3_DUTY"] = mode
    importlib.reload(duty)
    hooks.STATE.applied.clear()
    events = []
    duty.notify = events.append
    dev = Esp32(stock)
    rows = []
    for k in range(int(seconds * 100)):
        t = k * 0.01
        if k == 500:
            dev.temp_on, dev.target_T, dev.kt = True, 95.0, (0.4, 0.05, 0.3)
            hooks.STATE.command("set_temperature_pid", {}, {"active": True, "target_temp": 95.0, "kp": 0.4, "ki": 0.05, "kd": 0.3})
        if k == 1000:
            dev.motor_on, dev.target_rpm, dev.km = True, 30.0, (0.4, 0.4, 0.0)
            hooks.STATE.command("set_motor_pid", {}, {"active": True, "target_rpm": 30.0, "kp": 0.4, "ki": 0.4, "kd": 0.0})
        if k == 60000:
            dev.target_rpm = 20.0
        if k == 80000:
            dev.temp_on = dev.motor_on = False
            dev.heat_out = 0
        dev.step()
        if k % 10 == 0:
            st = duty.fix(dev.status(), 1000.0 + t)
            rows.append((t, dev.heat_out, st["heat_duty"], dev.motor_out, st["motor_duty"], dev.temp_on, dev.T))
    return rows, events, dev


def mean(v):
    return sum(v) / len(v)


def main():
    rows, events, dev = run(stock=True)
    closed = [r for r in rows if 10.0 < r[0] < 800.0]
    heat_err = [r[2] - r[1] for r in closed]
    check("stock: heater estimated in closed loop", any(r[2] > 0 for r in closed) and "duty_source heater estimate" in events, events)
    check("stock: heater estimate within one PWM count on average (bias, mean |error|)",
          abs(mean(heat_err)) < 0.3 and mean([abs(e) for e in heat_err]) < 1.0,
          (round(mean(heat_err), 3), round(mean([abs(e) for e in heat_err]), 3)))
    settled = [r for r in closed if r[0] > 400.0]
    check("stock: plant reached the setpoint with a non-saturated duty (the test exercises the PID)",
          abs(settled[-1][6] - 95.0) < 3.0 and 0 < mean([r[1] for r in settled]) < 15, (settled[-1][6], mean([r[1] for r in settled])))
    check("stock: spooler duty left as STATUS (not replayed)", all(r[4] == 0 for r in rows)
          and not any("spooler" in e for e in events), events)
    off = [r for r in rows if r[0] > 805.0]
    check("stock: heater duty back to STATUS when the loop stops", all(r[2] == 0 for r in off)
          and "duty_source heater status" in events, events)

    rows, events, dev = run(stock=False)
    late = [r for r in rows if 400.0 < r[0] < 790.0]
    check("twin firmware: STATUS duty kept once it is seen changing", all(r[2] == r[1] and r[4] == int(r[3]) for r in late)
          and "duty_source heater status" in events, events)

    rows, events, dev = run(stock=True, mode="status", seconds=120.0)
    check("FRED3_DUTY=status: STATUS untouched", all(r[2] == 0 and r[4] == 0 for r in rows) and not events, events)

    print("\n%s" % ("ALL OK" if not FAILED else "%d FAILED: %s" % (len(FAILED), FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
