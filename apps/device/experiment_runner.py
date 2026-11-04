"""Runs one of the identification experiments on the MIT FrED device without touching the GUI by hand.

    python3 experiment_runner.py 1      heater open-loop steps 25 % -> 40 % -> 0 % (thermal identification)
    python3 experiment_runner.py 2      DC motor open-loop PWM steps, then closed loop at 30, 45, 20 rpm (no fiber)
    python3 experiment_runner.py 3      closed-loop extrusion at 93 C, spooler steps 30, 40, 20, 30 rpm (fiber + camera)
    python3 experiment_runner.py 4      extrusion at 0.2 rpm / 39 rpm with the Keyence IG-028: heater steps 97, 90, 105, 97 C
                                        and fan steps 0, 100, 30 % (identifies the thermal draw factor of the twin, phase 1)

Experiment 4 reads the IG-028 through the Teensy (ig_sensor.py next to this file, same as data_retrieval.py): the fiber
condition and the ig_* columns come from the sensor, the stream goes to retrieval/ig_stream_<stamp>.csv. Without the
Teensy the experiment still runs (camera only) and says so.

Needs data_retrieval.py in the same folder: the wide CSV is written as usual and every action of the schedule is an
"event" row in it. The original application runs unchanged; the schedule only writes the same widgets and flags the
operator would (setValue on spin boxes and sliders, the mode flags of UserInterface) from a QTimer in the GUI thread.
At the end, or on over-temperature, everything is set to a safe state and "Download CSV File" is triggered with the
experiment name. The operator still has to: calibrate the camera and engage the fiber (experiment 3), and note the
ambient temperature.
"""
import os
import sys
import threading
import time

from data_retrieval import Recorder, patch_database, start_frame_logger

try:
    import ig_sensor  # Keyence IG-028 through the Teensy, optional (experiment 4)
except Exception as exc:
    ig_sensor = None
    print("[experiment] IG sensor module unavailable: %s" % exc)

T_MAX_C = 150.0
TICK_S = 0.2

# Experiment 3 gains. Kp 1 / Ki 0.001 settle 15 C below the setpoint for ~25 min (P term alone holds ~78 C).
# Simulated with the GUI PID and the thermal parameters fitted on 2026-10-05: Kp 1.5 / Ki 0.005 peaks at 95-98 C and
# holds 91-95 C after 4-12 min; Kp 2 / Ki 0.01 peaks at 99-102 C. Gains are logged, the twin reproduces whichever were used.
EXP3_TEMPERATURE_GAINS = (1.5, 0.005, 0.05)
T_MAX_TICKS = 5  # over-temperature must persist 5 ticks (1 s): the filtered temperature carries sensor spikes
EXP3_MOTOR_GAINS = (0.5, 0.5, 0.05)

# Experiment 4 gains. The GUI defaults (1, 0.001, 0.05) held 97.8 C at setpoint 99 on 2026-10-22 00:23 but stalled at
# 88-92 C for 25 min on the 22:06 run (setpoint 97): too little integral action. EXP3 gains reach the setpoint.
EXP4_TEMPERATURE_GAINS = EXP3_TEMPERATURE_GAINS
EXP4_PRIME_FEED_RPM, EXP4_PRIME_SPOOL_RPM = 0.3, 30.0   # the fiber started on 22:06 only after feed 0.3 / spool 30 by hand
EXP4_FEED_RPM, EXP4_SPOOL_RPM, EXP4_FAN_PCT = 0.2, 39.0, 30
EXP4_HOLD_S = 240          # each heater / fan level is held this long (the diameter settles in ~1 min, the rest is statistics)
IG_FIBER_MIN_MM = 0.10     # the IG sees fiber above this (beam-free reading ~0.04 mm)


def _set(gui, attr, value):
    widget = getattr(gui, attr)
    widget.setValue(value)


class Step:
    def __init__(self, name, do=None, duration=None, until=None, timeout=None):
        self.name, self.do, self.duration, self.until, self.timeout = name, do, duration, until, timeout


def sustained(predicate, seconds):
    """Condition that is true once predicate(ctx) has held for `seconds` of consecutive ticks."""
    state = {"since": None}

    def check(ctx):
        if predicate(ctx):
            state["since"] = state["since"] if state["since"] is not None else ctx.now()
            return ctx.now() - state["since"] >= seconds
        state["since"] = None
        return False
    return check


class Context:
    def __init__(self, gui, database, now=time.time, ig=None):
        self.gui, self.db, self.now, self.ig = gui, database, now, ig

    def last(self, attr, default=None):
        seq = getattr(self.db, attr, [])
        return seq[-1] if len(seq) else default

    def temperature(self):
        return self.last("temperature_filtered", None)

    def diameter(self):
        return self.last("diameter_readings", 0.0)

    def ig_diameter(self):
        """Mean IG diameter [mm] over the last 0.6 s, or None without sensor data (stale after 2 s counts as none)."""
        if self.ig is None:
            return None
        last = self.ig.latest()
        if last is None or time.time() - last[0] > 2.0:
            return None
        mean, n = self.ig.mean_between(time.time() - 0.6, time.time())
        return mean if n else None


# ---------------------------------------------------------------- actions shared by the experiments

def heater_open_loop(gui, pwm):
    _set(gui, "heater_open_loop_pwm", pwm)
    gui.device_started = False
    gui.heater_open_loop_enabled = True


def heater_off(gui):
    heater_open_loop(gui, 0)


def heater_closed_loop(gui, setpoint, gains):
    _set(gui, "target_temperature", int(setpoint))
    for attr, value in zip(("temperature_kp", "temperature_ki", "temperature_kd"), gains):
        _set(gui, attr, value)
    gui.heater_open_loop_enabled = False
    gui.device_started = True


def dc_open_loop(gui, pwm):
    _set(gui, "dc_motor_pwm", pwm)
    gui.dc_motor_close_loop_enabled = False
    gui.dc_motor_open_loop_enabled = True


def dc_closed_loop(gui, rpm, gains=None):
    if gains is not None:
        for attr, value in zip(("motor_kp", "motor_ki", "motor_kd"), gains):
            _set(gui, attr, value)
    _set(gui, "motor_setpoint", rpm)
    gui.dc_motor_open_loop_enabled = False
    gui.dc_motor_close_loop_enabled = True


def dc_off(gui):
    """The last duty cycle stays applied when a loop is disabled, so pass through open loop at 0 %."""
    dc_open_loop(gui, 0)


def all_loops_off(gui):
    gui.heater_open_loop_enabled = False
    gui.device_started = False
    gui.dc_motor_open_loop_enabled = False
    gui.dc_motor_close_loop_enabled = False


def extrusion(gui, rpm):
    _set(gui, "extrusion_motor_speed", rpm)


def fan(gui, pct):
    _set(gui, "fan_duty_cycle", int(pct))


def safe_state(gui):
    extrusion(gui, 0.0)
    heater_off(gui)
    dc_off(gui)


# ---------------------------------------------------------------- the three experiments

def experiment_1():
    return "exp1_heater_openloop_25_40_0", [
        Step("heater 25 %", do=lambda g: (extrusion(g, 0.0), heater_open_loop(g, 25)), duration=300),
        Step("heater 40 %", do=lambda g: heater_open_loop(g, 40), duration=180),
        Step("cooling 0 %", do=lambda g: heater_off(g), duration=600),
    ]


def experiment_2():
    steps = [Step("dc open loop %d %%" % pwm, do=(lambda p: lambda g: dc_open_loop(g, p))(pwm), duration=30)
             for pwm in (20, 35, 50, 65, 80)]
    steps.append(Step("dc open loop 0 %", do=lambda g: dc_open_loop(g, 0), duration=20))
    steps.append(Step("dc closed loop 30 rpm", do=lambda g: dc_closed_loop(g, 30.0, EXP3_MOTOR_GAINS), duration=60))
    steps.append(Step("dc closed loop 45 rpm", do=lambda g: dc_closed_loop(g, 45.0), duration=60))
    steps.append(Step("dc closed loop 20 rpm", do=lambda g: dc_closed_loop(g, 20.0), duration=60))
    return "exp2_dc_motor_steps", steps


def experiment_3():
    stable = sustained(lambda c: c.temperature() is not None and abs(c.temperature() - 93.0) < 2.0, 60)
    fiber = sustained(lambda c: 0.1 < c.diameter() < 1.5, 10)

    def preheat(g):
        extrusion(g, 0.0)
        _set(g, "target_diameter", 0.35)
        g.camera_feedback_enabled = True
        heater_closed_loop(g, 93, EXP3_TEMPERATURE_GAINS)

    def start_extrusion(g):
        extrusion(g, 0.2)
        dc_closed_loop(g, 30.0, EXP3_MOTOR_GAINS)

    return "exp3_extrusion_93C_02rpm", [
        Step("preheat to 93 C, wait until stable", do=preheat, until=stable, timeout=1500),
        Step("extrude at 0.2 rpm, spool 30 rpm, wait for fiber in camera", do=start_extrusion, until=fiber, timeout=900),
        Step("spooler 30 rpm", do=lambda g: dc_closed_loop(g, 30.0), duration=180),
        Step("spooler 40 rpm", do=lambda g: dc_closed_loop(g, 40.0), duration=120),
        Step("spooler 20 rpm", do=lambda g: dc_closed_loop(g, 20.0), duration=120),
        Step("spooler 30 rpm again", do=lambda g: dc_closed_loop(g, 30.0), duration=120),
    ]


def experiment_4():
    """Heater and fan steps at fixed feed and spool, diameter from the IG-028. Each level is held EXP4_HOLD_S so the
    diameter settles and the step's mean is a clean point for the twin's thermal draw factor (a, E_a) and its lag (tau_d).
    Order: reference 97 C / fan 30 -> heater 90 -> 105 -> back to 97 -> fan 0 -> fan 100 -> back to 30."""
    T_ref = 97.0

    def near(T_target, tol=7.0):
        # the GUI default PID settles slowly and 1-2 C under the setpoint: a wide band held 20 s is enough to start
        return sustained(lambda c: c.temperature() is not None and abs(c.temperature() - T_target) < tol, 20)

    def fiber_seen(c):
        d_ig = c.ig_diameter()
        if d_ig is not None:
            return IG_FIBER_MIN_MM < d_ig < 1.5
        return 0.1 < c.diameter() < 1.5   # no sensor: fall back to the camera
    fiber = sustained(fiber_seen, 10)

    def preheat(g):
        extrusion(g, 0.0)
        fan(g, EXP4_FAN_PCT)
        _set(g, "target_diameter", 0.35)
        g.camera_feedback_enabled = True
        heater_closed_loop(g, T_ref, EXP4_TEMPERATURE_GAINS)

    def start_extrusion(g):
        extrusion(g, EXP4_PRIME_FEED_RPM)
        dc_closed_loop(g, EXP4_PRIME_SPOOL_RPM, EXP3_MOTOR_GAINS)

    def run_point(g):
        extrusion(g, EXP4_FEED_RPM)
        dc_closed_loop(g, EXP4_SPOOL_RPM)

    def heater_to(T):
        return lambda g: heater_closed_loop(g, T, EXP4_TEMPERATURE_GAINS)

    return "exp4_ig_heater_fan_steps", [
        Step("preheat to %.0f C, fan %d %%, wait until stable" % (T_ref, EXP4_FAN_PCT), do=preheat, until=near(T_ref), timeout=1500),
        Step("prime: extrude %.1f rpm, spool %.0f rpm, wait for fiber in the IG" % (EXP4_PRIME_FEED_RPM, EXP4_PRIME_SPOOL_RPM),
             do=start_extrusion, until=fiber, timeout=900),
        Step("reference: feed %.1f rpm, spool %.0f rpm, heater %.0f C, fan %d %%" % (EXP4_FEED_RPM, EXP4_SPOOL_RPM, T_ref, EXP4_FAN_PCT),
             do=run_point, duration=EXP4_HOLD_S),
        Step("heater 90 C", do=heater_to(90.0), duration=EXP4_HOLD_S),
        Step("heater 105 C", do=heater_to(105.0), duration=EXP4_HOLD_S),
        Step("heater back to %.0f C" % T_ref, do=heater_to(T_ref), duration=EXP4_HOLD_S),
        Step("fan 0 %", do=lambda g: fan(g, 0), duration=EXP4_HOLD_S),
        Step("fan 100 %", do=lambda g: fan(g, 100), duration=EXP4_HOLD_S),
        Step("fan back to %d %%" % EXP4_FAN_PCT, do=lambda g: fan(g, EXP4_FAN_PCT), duration=120),
    ]


EXPERIMENTS = {"1": experiment_1, "2": experiment_2, "3": experiment_3, "4": experiment_4}


# ---------------------------------------------------------------- scheduler

class ExperimentRunner:
    """Advances through the steps on every tick(); call it from a QTimer in the GUI thread."""

    def __init__(self, gui, database, recorder, name, steps, now=time.time, log=print, ig=None):
        self.ctx = Context(gui, database, now, ig)
        self.gui, self.db, self.recorder = gui, database, recorder
        self.name, self.steps, self.log = name, steps, log
        self.index, self.started_at, self.finished, self.aborted = -1, None, False, False
        self.hot_ticks = 0
        self.t0 = now()

    def event(self, text):
        self.recorder.event(text)
        self.log("[experiment %s] t=%6.1f s  %s" % (self.name, self.ctx.now() - self.t0, text))

    def tick(self):
        if self.finished:
            return
        try:
            T = self.ctx.temperature()
            self.hot_ticks = self.hot_ticks + 1 if (T is not None and T > T_MAX_C) else 0
            if self.hot_ticks >= T_MAX_TICKS:
                self.abort("over-temperature %.1f C" % T)
                return
            if self.index < 0:
                self.event("start")
                self.advance()
                return
            step = self.steps[self.index]
            elapsed = self.ctx.now() - self.started_at
            if step.duration is not None and elapsed >= step.duration:
                self.advance()
            elif step.until is not None:
                if step.until(self.ctx):
                    self.event("condition met: %s" % step.name)
                    self.advance()
                elif step.timeout is not None and elapsed >= step.timeout:
                    self.event("timeout (%.0f s) on: %s, continuing" % (step.timeout, step.name))
                    self.advance()
        except Exception as exc:
            self.abort("error in schedule: %s" % exc)

    def advance(self):
        self.index += 1
        if self.index >= len(self.steps):
            self.finish()
            return
        step = self.steps[self.index]
        self.started_at = self.ctx.now()
        self.recorder.label = "%s/%s" % (self.name, step.name)
        if step.do is not None:
            step.do(self.gui)
        self.event("step %d/%d: %s" % (self.index + 1, len(self.steps), step.name))

    def finish(self):
        self.recorder.label = "%s/done" % self.name
        safe_state(self.gui)
        self.event("done, safe state, downloading %s.csv" % self.name)
        self.finished = True
        threading.Timer(3.0, self._release).start()

    def abort(self, reason):
        self.recorder.label = "%s/aborted" % self.name
        safe_state(self.gui)
        self.event("ABORT: %s" % reason)
        self.finished, self.aborted = True, True
        threading.Timer(3.0, self._release).start()

    def _release(self):
        """Three seconds after the safe state the loops have applied 0 %, so they can be switched off."""
        try:
            all_loops_off(self.gui)
            self.db.generate_csv(self.name)
            self.event("csv written")
        except Exception as exc:
            self.log("[experiment] could not write the CSV: %s" % exc)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    choice = sys.argv[1] if len(sys.argv) > 1 else ""
    if choice not in EXPERIMENTS:
        raise SystemExit("usage: python3 experiment_runner.py 1|2|3|4")
    name, steps = EXPERIMENTS[choice]()

    import main as fred_main
    from database import Database
    from user_interface import UserInterface
    from PyQt5.QtCore import QTimer

    print("Starting FrED Device with experiment %s (%s)..." % (choice, name))
    ui = UserInterface()
    recorder = Recorder(ui, Database)
    patch_database(Database, recorder)
    ig = None
    if ig_sensor is not None and os.environ.get("IG_DISABLE") != "1":
        ig = ig_sensor.IGSensor(stamp=recorder.stamp, out_dir=recorder.out_dir)
        if ig.start() is None:
            ig = None
    recorder.ig = ig
    frames = start_frame_logger(recorder, ig)
    recorder.start()
    try:
        ui.csv_filename.setText(name)
    except Exception:
        pass
    time.sleep(2)
    if ig is not None:
        t_end = time.time() + 6.0
        while time.time() < t_end and ig.samples == 0:
            time.sleep(0.1)
        if ig.latest() is not None:
            print("[experiment] IG-028 streaming: %.3f mm from %s" % (ig.latest()[1], ig.port))
        else:
            print("[experiment] NO DATA from the IG-028 (%s): the fiber condition falls back to the camera" % (ig.last_error or ig.port))
    elif choice == "4":
        print("[experiment] experiment 4 without the IG-028: only the camera diameter will be logged")

    hardware_thread = threading.Thread(target=fred_main.hardware_control, args=(ui,))
    hardware_thread.start()
    time.sleep(3)  # hardware objects created, PWM outputs started

    runner = ExperimentRunner(ui, Database, recorder, name, steps, ig=ig)
    timer = QTimer()
    timer.timeout.connect(runner.tick)
    timer.start(int(TICK_S * 1000))
    try:
        ui.start_gui()
    except KeyboardInterrupt:
        print("GUI stopped.")
    if not runner.finished:
        runner.abort("window closed")
        time.sleep(4)
    recorder.event("gui_closed")
    time.sleep(0.3)
    recorder.stop()
    if frames is not None:
        frames.stop()
    if ig is not None:
        ig.stop()
    print("[data_retrieval] %d rows in %s" % (recorder.rows, recorder.path))
    hardware_thread.join()
    print("FrED Device Closed.")


if __name__ == "__main__":
    main()
