"""Variable map of the digital twin (like a tMap): device column -> twin input -> expression -> output column.

    python apps/scripts/twin_map.py [--open]        writes outputs/twin_map.html (self-contained)
    python apps/scripts/twin_map.py --stdout        prints the page (the app Modelation view, /api/twin/map)

Block equations and parameter values are read from twin/model_definition.py and from a FrEDTwin instance of each
machine. The wiring that only exists as Python code (sync.py rules, control loops, sensors, observer, health) is
transcribed below: update it when that code changes. The FrED 3.0 device origins come from
apps/fred3/python/twin/recorder.py (Recorder.row).
"""
import argparse
import ast
import contextlib
import io
import json
import os
import sys
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401

with contextlib.redirect_stdout(io.StringIO()):    # the logger warns about Pi-only modules
    from apps.device import data_retrieval as mit_logger
from apps.scripts import twin_map_docs
from digital_twin_modeler import cli as dtm

try:
    from twin import model_definition
    from twin.faults.catalog import FAULTS
    from twin.pipeline.twin import FrEDTwin
    from twin.observers import DiameterObserver
    from twin.sync import FIRST_COLUMN, GAINS, OUT
    FRED = True
except ImportError:    # a project of another template: only the block diagram, from its twin.json graph
    FRED = False

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "twin_map_template.html")
DEFAULT_OUT = os.path.join(ROOT, "outputs", "twin_map.html")
STAGES = ["1 · Physical FrED (CSV columns)", "2 · Twin inputs (sync.py)", "3 · Observer (sync.py)",
          "4 · Digital twin model", "5 · Outputs"]


def where(path, needle):
    """"file:line" of the first line containing needle."""
    with open(os.path.join(PROJECT if path.startswith("twin/") else ROOT, path), encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if needle in line:
                return "%s:%d" % (path, n)
    return path


class Graph:
    def __init__(self):
        self.tables, self.nodes, self.edges = [], {}, []

    def table(self, tid, stage, title, subtitle="", closed=False):
        self.tables.append({"id": tid, "stage": stage, "title": title, "subtitle": subtitle, "closed": closed, "rows": []})

    def node(self, table, nid, name, expr="", sources=(), feedback=(), origin="", code="", note="", params=()):
        if nid in self.nodes:
            raise ValueError("duplicate node " + nid)
        self.nodes[nid] = {"id": nid, "name": name, "expr": expr, "origin": origin, "code": code, "note": note,
                           "params": list(params)}
        next(t for t in self.tables if t["id"] == table)["rows"].append(nid)
        for s in sources:
            self.edge(s, nid, "data")
        for s in feedback:
            self.edge(s, nid, "feedback")

    def edge(self, a, b, kind):
        e = {"from": a, "to": b, "kind": kind}
        if a != b and e not in self.edges:
            self.edges.append(e)

    def loop(self, a, b, role):
        """Mark an existing link as part of the observer loop (always drawn): meas, est or fix."""
        for e in self.edges:
            if e["from"] == a and e["to"] == b:
                e["loop"] = role

    def dump(self):
        missing = sorted({e[k] for e in self.edges for k in ("from", "to")} - set(self.nodes))
        if missing:
            raise ValueError("edges to unknown nodes: %s" % missing)
        return {"tables": self.tables, "nodes": self.nodes, "edges": self.edges}


# ------------------------------------------------------------------ physical device
def device_origins(machine):
    """column -> (origin on the device, code reference)."""
    if machine == "mit":
        code = where("apps/device/data_retrieval.py", "def row(self")
        out = {c: ("Raspberry Pi GUI: flag gui.%s" % c, code) for c in mit_logger.MODE_FLAGS}
        out.update({c: ("Raspberry Pi GUI: widget gui.%s.value()" % a, code) for c, a in mit_logger.GUI_VALUES})
        out.update({c: ("Raspberry Pi GUI: checkbox gui.%s" % a, code) for c, a in mit_logger.GUI_CHECKS})
        out.update({c: ("Raspberry Pi GUI: slider gui.%s" % a, code) for c, a in mit_logger.GUI_SLIDERS})
        out.update({c: ("Database.%s[-1] (last value saved by the FrED program)" % a, code)
                    for c, a in mit_logger.DB_LATEST})
        out.update({c: ("Database: number of samples in %s" % a, code) for c, a in mit_logger.DB_COUNTS})
        out.update({c: ("Keyence IG-028 -> Teensy 4.1 USB (ig_sensor.py), mV to mm with ig_calibration.json",
                        "apps/device/ig_sensor.py") for c in mit_logger.IG_COLUMNS})
        out["t_s"] = ("Raspberry Pi clock: now - session start", code)
        out["t_epoch"] = ("Raspberry Pi clock (epoch)", code)
        out["label"] = ("Session label", code)
        out["event"] = ("Logger events", code)
        out["frame_id"] = ("frame_logger.py: last saved camera frame", code)
        out["diameter_coefficient_mm_per_px"] = ("gui.fiber_camera.diameter_coefficient (camera calibration)", code)
        out["diameter_px"] = ("diameter_mm / diameter_coefficient_mm_per_px", code)
        return out, list(mit_logger.COLUMNS)

    code = "apps/fred3/python/twin/recorder.py (Recorder.row)"
    gui = lambda key: ("GUI FrED 3.0 (PySide6): gui_snapshot['%s']" % key, code)
    st = lambda key: ("ESP32, STATUS packet over USB serial every 100 ms: '%s'" % key, code)
    ig = ("Keyence IG-028 -> Teensy 4.1 USB (ig_sensor.py)", code)
    cam = ("Raspberry Pi camera: camera_measure.py", code)
    out = {
        "t_s": ("Raspberry Pi clock: now - session start", code),
        "phase": ("Fiber phase (marked from the app or automatic)", code),
        "fault": ("Fault injected or marked on the machine", code),
        "device_started": gui("temperature_play_active"),
        "heater_open_loop_enabled": gui("temperature_pwm_active"),
        "dc_motor_open_loop_enabled": gui("spooler_pwm_active"),
        "dc_motor_close_loop_enabled": ("GUI FrED 3.0: gui_snapshot['spooler_play_active'] or ['diameter_control_active']", code),
        "camera_feedback_enabled": gui("diameter_control_active"),
        "target_temperature_C": gui("temperature_target"),
        "temperature_kp": gui("temperature_kp"), "temperature_ki": gui("temperature_ki"),
        "temperature_kd": gui("temperature_kd"), "motor_kp": gui("spooler_kp"), "motor_ki": gui("spooler_ki"),
        "motor_kd": gui("spooler_kd"), "diameter_kp": gui("diameter_kp"), "diameter_ki": gui("diameter_ki"),
        "diameter_kd": gui("diameter_kd"),
        "heater_open_loop_pwm_pct": gui("temperature_pwm_percent"),
        "dc_motor_open_loop_pwm_pct": gui("spooler_pwm_percent"),
        "extrusion_motor_rpm": ("GUI FrED 3.0: gui_snapshot['extruder_target_rpm'] (0 if 'extruder_active' is false)", code),
        "fan_duty_pct": ("GUI FrED 3.0: gui_snapshot['fan_duty_percent'] (0 if 'fans_active' is false)", code),
        "target_diameter_mm": gui("diameter_target"),
        "motor_setpoint_rpm": ("GUI: 'spooler_target_rpm'; with the diameter loop, ESP32 STATUS 'target_rpm'", code),
        "temperature_raw_C": st("temperature"),
        "temperature_filtered_C": ("ESP32 STATUS 'temperature', low-pass filtered on the Pi (alpha 0.3 per 0.2 s)",
                                   code),
        "heater_duty_pct": ("ESP32, STATUS packet: 'heat_duty' (0-255, converted to %)", code),
        "spooler_duty_pct": ("ESP32, STATUS packet: 'motor_duty' (0-255, converted to %)", code),
        "spooler_rpm": st("rpm"),
        "diameter_mm": cam,
        "ig_mm_mean_window": (ig[0] + ", 0.6 s average", code),
        "ig_mm_latest": (ig[0] + ", latest sample", code),
    }
    others = ["temperature_setpoint_logged_C", "fan_duty_logged_pct", "diameter_setpoint_logged_mm",
              "spooler_setpoint_rpm", "heater_duty_applied_pct", "spooler_duty_applied_pct", "temperature_true_C",
              "spooler_rpm_true", "fan_duty_applied_pct", "extruder_rpm_applied", "esp32_connected",
              "esp32_comm_fault", "diameter_px", "diameter_coefficient_mm_per_px", "t_epoch", "event", "label",
              "cam_erode", "cam_dilate", "cam_gaussian", "cam_binary", "cam_canny_lower", "cam_canny_upper",
              "cam_hough_threshold", "hw_time_s", "temperature_loop_dt_s", "temperature_loop_time_s",
              "extruder_rpm_logged", "diameter_time_s", "spooler_rpm_open_loop", "spooler_loop_dt_s",
              "spooler_loop_time_s", "n_temperature", "n_diameter", "n_spooler", "n_spooler_open_loop", "n_fan",
              "ig_mm_latest", "ig_n_window", "ig_age_s", "ig_connected", "frame_id", "cam_method", "diameter_raw_mm",
              "filter_tau_s", "diameter_legacy_mm", "legacy_px", "width_px", "width_valid", "width_reject_reason",
              "fiber_angle_deg", "fiber_center_x_px", "width_spread", "edge_sharpness", "esp32_status_age_s",
              "esp32_extruder_active", "esp32_temperature_control_active", "esp32_motor_control_active",
              "esp32_diameter_control_active", "esp32_diameter_mm", "extruder_active", "fans_active",
              "extruder_spin_rpm", "fans_spin_pct", "temperature_mode", "spooler_mode", "diameter_mode",
              "gui_experiment_id"]
    for c in others:
        out.setdefault(c, ("Recorded by the FrED 3.0 logger", code))
    return out, list(out)


# ------------------------------------------------------------------ build
def build(machine):
    g = Graph()
    twin = FrEDTwin(machine=machine, observers=("heater", "motor", "diameter"))
    origins, columns = device_origins(machine)
    fred3 = machine == "fred3"
    gains = [k for k in GAINS if fred3 or not k.startswith("diameter_")]

    g.table("d_mode", 0, "FrED · GUI modes")
    g.table("d_set", 0, "FrED · setpoints and actuators")
    g.table("d_gain", 0, "FrED · PID gains", closed=True)
    g.table("d_meas", 0, "FrED · measurements")
    g.table("d_run", 0, "FrED · log")
    g.table("d_app", 0, "App (shadow_twin.py), not from the FrED")
    used = {
        "d_mode": ["device_started", "heater_open_loop_enabled", "dc_motor_close_loop_enabled",
                   "dc_motor_open_loop_enabled", "camera_feedback_enabled"],
        "d_set": ["target_temperature_C", "motor_setpoint_rpm", "target_diameter_mm", "extrusion_motor_rpm",
                  "fan_duty_pct", "heater_open_loop_pwm_pct", "dc_motor_open_loop_pwm_pct"],
        "d_gain": gains,
        "d_meas": ["temperature_filtered_C", "spooler_rpm", "heater_duty_pct", "spooler_duty_pct", "diameter_mm",
                   "ig_mm_mean_window"],
        "d_run": ["t_s", "phase"],
    }
    for table, cols in used.items():
        for c in cols:
            origin, code = origins.get(c, ("CSV column (not written by the MIT logger: added by the app or the Pi)", ""))
            g.node(table, "d:" + c, c, origin=origin, code=code)
    g.node("d_app", "a:fault_twin", "fault_twin", "active fault from the fault queue",
           origin="Generated by the app (fault queue), not a sensor", code=where("apps/scripts/shadow_twin.py", "def fault_tick"))
    taken = {c for cols in used.values() for c in cols}
    g.table("d_unused", 0, "FrED · recorded but not read by the twin", closed=True)
    for c in columns:
        if c not in taken:
            origin, code = origins.get(c, ("Recorded by the logger", ""))
            g.node("d_unused", "d:" + c, c, origin=origin, code=code)

    # -------------------------------------------------------------- twin run inputs
    sync = "twin/sync.py"
    g.table("i_mode", 1, "Loop modes", "applied immediately")
    g.table("i_set", 1, "Setpoints and inputs", "applied after 2 s without changes")
    g.table("i_gain", 1, "Gains", "only if the value is > 0", closed=True)
    g.table("i_time", 1, "Time, start-up and fiber")
    code = where(sync, "def row_inputs")
    g.node("i_mode", "i:heater_mode", "heater_mode",
           '"closed" if device_started; else "open" if heater_open_loop_enabled; else "off"',
           ["d:device_started", "d:heater_open_loop_enabled"], code=code)
    g.node("i_mode", "i:motor_mode", "motor_mode",
           '"closed" if dc_motor_close_loop_enabled; else "open" if dc_motor_open_loop_enabled; else "off"',
           ["d:dc_motor_close_loop_enabled", "d:dc_motor_open_loop_enabled"], code=code)
    if fred3:
        g.node("i_mode", "i:diameter_mode", "diameter_mode", '"closed" if camera_feedback_enabled; else "off"',
               ["d:camera_feedback_enabled"], code=code)
    g.node("i_set", "i:heater_pwm", "heater_pwm (open loop)", "heater_open_loop_pwm_pct, or heater_duty_pct if missing",
           ["d:heater_open_loop_pwm_pct", "d:heater_duty_pct", "i:heater_mode"], code=code)
    g.node("i_set", "i:motor_pwm", "motor_pwm (open loop)", "dc_motor_open_loop_pwm_pct",
           ["d:dc_motor_open_loop_pwm_pct", "i:motor_mode"], code=code)
    names = ["temperature_setpoint", "rpm_setpoint", "feed_rpm", "fan_pwm"] + (["diameter_setpoint"] if fred3 else [])
    for key in names:
        col = FIRST_COLUMN[key][0]
        g.node("i_set", "i:" + key, key, col, ["d:" + col], code=where(sync, "FIRST_COLUMN = {"))
    for key in gains:
        g.node("i_gain", "i:" + key, key, key, ["d:" + key], code=where(sync, "for key in GAINS:"))
    g.node("i_time", "i:t", "t", "t_s - t_s of the first row", ["d:t_s"], code=where(sync, "t = t_abs - self.t0"))
    g.node("i_time", "i:T0", "initial_temperature",
           "temperature_filtered_C of the first row, if > 5 °C",
           ["d:temperature_filtered_C"], code=where(sync, "def _start"),
           note="Only time the real temperature enters the model: warm start of T, T_f and the thermistor filter.")
    g.node("i_time", "i:fiber_ok", "fiber_ok", 'phase missing or phase == "extrusion_ok"', ["d:phase"],
           code=where(sync, "fiber_ok = phase is None"),
           note="shadow_twin.py can change phase on its own, depending on whether the camera or the IG sees fiber (fiber_watch).")
    g.node("i_time", "i:measured", "measured", "diameter_mm (--measure camera, default)", ["d:diameter_mm", "i:fiber_ok"],
           code=where(sync, "measured = num(row, self.measured_column)"),
           note="With --measure ig, ig_mm_mean_window is used and the camera becomes extra. --ig-lag-s delays it.")
    g.node("i_time", "i:extra", "extra", "ig_mm_mean_window (the other sensor)", ["d:ig_mm_mean_window"],
           code=where(sync, "extra = num(row, self.extra_column)"))

    # -------------------------------------------------------------- model: signal name -> node
    sig = {"heater_pwm": "m:heater_pwm", "motor_pwm": "m:motor_pwm", "target_rpm": "m:target_rpm",
           "feed_rpm": "i:feed_rpm", "fan_pwm": "i:fan_pwm", "measured_temperature": "m:measured_temperature",
           "measured_rpm": "m:measured_rpm", "measured_diameter": "m:measured_diameter"}
    for block in model_definition.BLOCKS:
        for e in block["equations"]:
            if e["target"] in block["outputs"]:
                sig[e["target"]] = "m:%s.%s" % (block["id"], e["target"])

    g.table("c_temp", 3, "Control · temperature")
    if fred3:
        g.table("c_dia", 3, "Control · diameter")
    g.table("c_motor", 3, "Control · spooler")

    def loop_params(loop, names_):
        return [{"name": n, "value": getattr(loop, n), "unit": "",
                 "source": "default; the device CSV value replaces it" if n in ("kp", "ki", "kd") else "firmware"}
                for n in names_]

    tl = twin.temperature_loop
    t_gains = ["i:" + k for k in gains if k.startswith("temperature_")]
    if fred3:
        lf = "twin/control/fred3_loops.py"
        g.node("c_temp", "m:heater_pwm", "heater_pwm [%]",
               "closed: every 0.2 s  e = T_sp - T_meas;  I = clip(I + e·0.2, ±50);\n"
               "u = Kp·e + Ki·I - Kd·ΔT_meas/0.2;  counts = int(clip(u, 0, 15));  heater_pwm = counts·100/255\n"
               "(counts = 0 if T_meas >= T_sp + 10)\nopen: input heater_pwm;  off: 0",
               ["i:heater_mode", "i:temperature_setpoint", "i:heater_pwm", "i:t"] + t_gains, ["m:measured_temperature"],
               code=where(lf, "class Fred3TemperatureLoop"), params=loop_params(tl, ["kp", "ki", "kd", "Ts"]))
        dl = twin.diameter_loop
        g.node("c_dia", "m:target_rpm", "target_rpm",
               "diameter_mode closed: every 2 s  e = d_sp - d_meas;  I = I + e·2;\n"
               "target_rpm = clip(30 + Kp·e + Ki·I - Kd·Δd_meas/2, 1, 60)\nelse: rpm_setpoint",
               ["i:diameter_mode", "i:diameter_setpoint", "i:rpm_setpoint", "i:t"]
               + ["i:" + k for k in gains if k.startswith("diameter_")], ["m:measured_diameter"],
               code=where(lf, "class Fred3DiameterLoop"), params=loop_params(dl, ["kp", "ki", "kd", "Ts", "BASE_RPM"]))
        g.node("c_motor", "m:motor_pwm", "motor_pwm [%]",
               "closed: every 10 ms  e = target_rpm - |rpm_meas|;  I = I + e·0.01;\n"
               "u = Kp·e + Ki·I - Kd·Δrpm_meas/0.01;  motor_pwm = int(clip(u, 0, 255))·100/255\n"
               "open: input motor_pwm;  off: 0",
               ["i:motor_mode", "m:target_rpm", "i:motor_pwm", "i:t"] + ["i:" + k for k in gains if k.startswith("motor_")],
               ["m:measured_rpm"], code=where(lf, "class Fred3MotorLoop"),
               params=loop_params(twin.motor_loop, ["kp", "ki", "kd", "Ts"]))
    else:
        lf = "twin/control/mit_loops.py"
        g.node("c_temp", "m:heater_pwm", "heater_pwm [%]",
               "closed: every 0.1 s  e = T_sp - T_meas;  I = I + e·dt;\n"
               "heater_pwm = clip(Kp·e + Ki·I - Kd·dT_meas/dt, 0, 100)\nopen: input heater_pwm;  off: 0",
               ["i:heater_mode", "i:temperature_setpoint", "i:heater_pwm", "i:t"] + t_gains, ["m:measured_temperature"],
               code=where(lf, "class TemperaturePID"), params=loop_params(tl, ["kp", "ki", "kd", "Ts"]))
        g.node("c_motor", "m:target_rpm", "target_rpm", "rpm_setpoint (this GUI has no diameter loop)",
               ["i:rpm_setpoint"], code=where("twin/control/controllers.py", 'target_rpm = self.setpoints["rpm"]'))
        cal = twin.motor_loop.calibration
        g.node("c_motor", "m:motor_pwm", "motor_pwm [%]",
               "closed: every 0.1 s  e = target_rpm - rpm_meas;  I = clip(I + e·dt, ±100);\n"
               "n_out = Kp·e + Ki·I + Kd·de/dt;  motor_pwm = clip(slope·n_out + intercept, 0, 100)\n"
               "open: input motor_pwm;  off: 0",
               ["i:motor_mode", "m:target_rpm", "i:motor_pwm", "i:t"] + ["i:" + k for k in gains if k.startswith("motor_")],
               ["m:measured_rpm"], code=where(lf, "class SpoolerPID"),
               params=loop_params(twin.motor_loop, ["kp", "ki", "kd", "Ts"])
               + [{"name": k, "value": v, "unit": "", "source": "calibration.yaml"} for k, v in cal.items()])

    # blocks in the order of twin/graph.py
    order = ["stepper", "heater", "thermistor", "nozzle", "motor", "encoder", "spool", "fans", "filament", "spinline",
             "camera"]
    defs = {b["id"]: b for b in model_definition.BLOCKS}

    def block_params(bid, definition=None):
        blk = twin.blocks[bid]
        out = []
        for name, value in blk.params.items():
            meta = (definition or {}).get("params", {}).get(name, {})
            source = meta.get("source", "firmware / assumed (twin/components)")
            if meta and value != meta["value"]:
                source = "%s profile override (fred3_plant.json or placeholder in MACHINES)" % machine
            out.append({"name": name, "value": value, "unit": meta.get("unit", ""), "source": source})
        out += [{"name": k, "value": v, "unit": "", "source": "health (changed by faults)"} for k, v in blk.health.items()]
        return out

    sensors = {
        "thermistor": ("Sensor · thermistor", [("measured_temperature",
                       "every Ts:  T_true = gain·T + offset;  T_adc = NTC Beta(ADC 12 bit(T_true));\n"
                       "measured_temperature += alpha·(T_adc - measured_temperature)", ["hot_end_temperature"])]),
        "encoder": ("Sensor · encoder", [("measured_rpm",
                    "position += rpm/60·counts_per_rev·dt·(1 - missed_counts);\n"
                    "every Ts: measured_rpm = |Δfloor(position)| / counts_per_rev / Ts · 60;\n"
                    "glitch (glitch_rate): × U(glitch_gain_min, glitch_gain_max);  > rpm_discard (if > 0): 0", ["rpm"])]),
        "camera": ("Sensor · camera (virtual)", [("measured_diameter",
                   "every 1/fps, unless dropped or take_up_speed < min_speed:\n"
                   "px = round((d + bias)/mm_per_px + noise(sigma_px·noise_mult));\n"
                   "measured_diameter = EMA_alpha(median_7(px)) · mm_per_px", ["fiber_diameter", "take_up_speed"])]),
    }
    for bid in order:
        if bid in sensors:
            title, rows = sensors[bid]
            g.table("b_" + bid, 3, title)
            for target, expr, inputs in rows:
                g.node("b_" + bid, "m:" + target, target, expr, [sig[s] for s in inputs] + ["i:t"]
                       + (["i:T0"] if bid == "thermistor" else []),
                       code=where("twin/components/%s.py" % bid, "def step"), params=block_params(bid))
            continue
        d = defs[bid]
        g.table("b_" + bid, 3, "Block · " + d["title"])
        targets = [e["target"] for e in d["equations"]]
        for i, e in enumerate(d["equations"]):
            t, expr = e["target"], e["expr"]
            used_names = {n.id for n in ast.walk(ast.parse(expr, mode="eval")) if isinstance(n, ast.Name)}
            data, back = [], []
            for n in sorted(used_names):
                if n in targets:
                    j = targets.index(n)
                    if j != i:
                        (data if j < i else back).append("m:%s.%s" % (bid, n))
                elif n in d["inputs"]:
                    # spool reads the fiber diameter of the previous step
                    (back if bid == "spool" and n == "fiber_diameter" else data).append(sig[n])
                elif n == "k_sync":
                    back.append("o:k_sync")
            if t in d["state"]:
                if d["state"][t] != "0" and (bid in ("heater", "filament")) and e["kind"] == "rate":
                    data.append("i:T0")
            if e["kind"] == "rate":
                shown = "d(%s)/dt = %s" % (t, expr)
            elif e["kind"] == "delay":
                shown = "%s(t) = %s(t - %s)" % (t, expr, e["delay"])
            else:
                shown = "%s = %s" % (t, expr)
            g.node("b_" + bid, "m:%s.%s" % (bid, t), t, shown, data, back,
                   code=where("twin/model_definition.py", 'eq("%s"' % t) if bid != "fans" else
                   where("twin/model_definition.py", 'eq("fan_level"'), params=block_params(bid, d))

    # health values driven by the fault queue
    outputs_of = {"thermistor": "m:measured_temperature", "encoder": "m:measured_rpm", "camera": "m:measured_diameter",
                  "heater": "m:heater.T", "nozzle": "m:nozzle.flow_rate", "stepper": "m:stepper.feed_speed",
                  "motor": "m:motor.rpm_ss", "spool": "m:spool.take_up_speed", "fans": "m:fans.fan_level",
                  "spinline": "m:spinline.broken"}
    for kind, fault in FAULTS.items():
        if not fault.get("enabled", True):
            continue
        for block, param, value in fault["twin"]:
            g.edge("a:fault_twin", outputs_of[block], "fault")
            g.nodes[outputs_of[block]]["note"] += "Fault %s: %s.%s = %s. " % (kind, block, param, value)

    g.table("m_health", 3, "Health index", "not written to the shadow twin CSV", closed=True)
    h = twin.health_index
    hp = [{"name": k, "value": v, "unit": "", "source": "machine profile"} for k, v in vars(h).items()]
    margins = [("m_diameter", "1 - |d - d_sp| / tol_d", ["m:spinline.fiber_diameter"]),
               ("m_temperature", "(T_max - T) / (T_max - T_sp)", ["m:heater.hot_end_temperature", "i:temperature_setpoint"]),
               ("m_heater", "(heater_pwm_max - heater_pwm) / (heater_pwm_max - heater_pwm_nom)", ["m:heater_pwm"]),
               ("m_motor", "(motor_pwm_max - motor_pwm) / (motor_pwm_max - motor_pwm_nom)", ["m:motor_pwm"])]
    for name, expr, src in margins:
        g.node("m_health", "h:" + name, name, expr, src, code=where("twin/health/health_index.py", '"%s"' % name), params=hp)
    g.node("m_health", "h:HI", "HI", "clip(min(m_diameter, m_temperature, m_heater, m_motor), 0, 1)",
           ["h:" + m[0] for m in margins], code=where("twin/pipeline/twin.py", '"HI":'))

    # -------------------------------------------------------------- observer and outputs
    o = DiameterObserver()
    obs = "twin/observers/diameter.py"
    op = [{"name": k, "value": getattr(o, k), "unit": "", "source": obs}
          for k in ("tau_fast", "tau_slow", "k_min", "k_max", "min_ig", "min_twin", "settle_s")]
    g.table("o_obs", 2, "Diameter observer", "closes the loop: only the synced twin")
    g.node("o_obs", "o:innovation", "innovation ε", "ε = measured - d_sync (before correcting)",
           ["i:measured"], code=where(obs, "e = measured - d"), params=op)
    g.node("o_obs", "o:d_sync", "diameter correction", "d_sync += min(dt/tau_fast, 1) · ε",
           ["o:innovation"], code=where(obs, 'spinline.state["d"] = d +'), params=op,
           note="Written into the spinline state d of the synced twin.")
    g.node("o_obs", "o:k_sync", "k_sync (level learning)",
           "k += min(dt/tau_slow, 1) · k · ε / max(d, min_twin), limited to [k_min, k_max]\n"
           "only with inputs and fiber stable for settle_s, no active fault",
           ["o:innovation", "a:fault_twin", "i:t"], code=where(obs, 'k = spinline.params["k_sync"]'), params=op,
           note="Fed back to the spinline d_target (synced twin). In the free twin k_sync = 1.")
    # the loop: real measurement and model estimate into the observer, corrections back into the model
    g.edge("i:measured", "o:innovation", "data")
    g.loop("i:measured", "o:innovation", "meas")
    g.edge("m:spinline.d", "o:innovation", "feedback")
    g.loop("m:spinline.d", "o:innovation", "est")
    g.edge("o:d_sync", "m:spinline.d", "feedback")
    g.loop("o:d_sync", "m:spinline.d", "fix")
    g.loop("o:k_sync", "m:spinline.d_target", "fix")

    # Luenberger observers of the plant (twin/observers/plant.py): real sensor -> twin state and one parameter
    lib = "digital_twin_modeler/observers/parameter.py"
    g.table("o_plant", 2, "Plant observers (Luenberger)", "state and parameter feedback: only the synced twin")
    for name, real, duty, est, state in (("heater", "temperature_filtered_C", "heater_duty_pct", "m:measured_temperature", "T"),
                                         ("motor", "spooler_rpm", "spooler_duty_pct", "m:measured_rpm", "rpm")):
        po = twin.graph.observers.get(name) if hasattr(twin, "graph") else None
        if po is None or "d:" + real not in g.nodes:
            continue
        pp = [{"name": k, "value": str(getattr(po, k)), "unit": "", "source": "twin/observers/plant.py (assumed)"}
              for k in ("poles", "bounds", "min_sensitivity", "settle_s", "filter_s")]
        g.node("o_plant", "o:%s_innovation" % name, "%s innovation" % name, "innovation = %s - %s (synced twin)" % (real, est[2:]),
               ["d:" + real], [est], code=where(lib, "self.innovation = measured"), params=pp)
        g.node("o_plant", "o:%s_state" % name, "%s correction" % po.state, "%s += k1 * innovation" % po.state,
               ["o:%s_innovation" % name], code=where(lib, "blk.state[self.state] += k1"), params=pp,
               note="Written into the %s state of the synced twin." % name)
        g.node("o_plant", "o:%s_param" % name, "%s (learned)" % po.param,
               "%s += k2 * mean innovation, limited to bounds * nominal\n"
               "only while the synced twin follows the real duty, inputs settled, no active fault" % po.param,
               ["o:%s_innovation" % name] + (["d:" + duty] if "d:" + duty in g.nodes else []) + ["a:fault_twin"],
               code=where(lib, "theta = blk.params[self.param] + k2"), params=pp,
               note="k1, k2: pole placement on the block linearized at the operating point.")

    g.table("o_out", 4, "Outputs · shadow twin CSV", "_twin = free (inputs only) · _sync = synced")
    src_node = {"measured_temperature": "m:measured_temperature", "measured_rpm": "m:measured_rpm",
                "heater_pwm": "m:heater_pwm", "motor_pwm": "m:motor_pwm", "fiber_diameter": "m:spinline.fiber_diameter",
                "flow_rate": "m:nozzle.flow_rate", "take_up_speed": "m:spool.take_up_speed"}
    code = where(sync, "OUT = {")
    for src, name in OUT.items():
        real = "d:" + name if "d:" + name in g.nodes else None
        if name == "fiber_diameter_mm":
            real = "d:diameter_mm"
        for suffix, label in (("_twin", "free twin"), ("_sync", "synced twin")):
            nid = "o:" + name + suffix
            sources = [src_node[src]]
            if name == "fiber_diameter_mm" and suffix == "_sync":
                sources.append("o:d_sync")
            g.node("o_out", nid, name + suffix, "%s · %s" % (src, label), sources, code=code)
            if real:
                g.edge(real, nid, "compare")
    g.node("o_out", "o:residual_mm", "residual_mm", "measured - fiber_diameter_mm_twin",
           ["i:measured", "o:fiber_diameter_mm_twin"], code=where(sync, 'out["residual_mm"]'))
    g.node("o_out", "o:residual_extra_mm", "residual_extra_mm", "extra - fiber_diameter_mm_twin",
           ["i:extra", "o:fiber_diameter_mm_twin"], code=where(sync, 'out["residual_extra_mm"]'))
    for nid, name, expr, src, needle in (
            ("o:innovation_mm", "innovation_mm", "innovation ε of this row", "o:innovation", 'out["innovation_mm"]'),
            ("o:k_sync_out", "k_sync", "current level correction", "o:k_sync", 'out["k_sync"]'),
            ("o:k_learning", "k_learning", "1 if k_sync is learning on this row", "o:k_sync", 'out["k_learning"]'),
            ("o:fiber_ok", "fiber_ok", "int(fiber_ok); if 0, diameters and residuals are cleared", "i:fiber_ok",
             'out["fiber_ok"]')):
        g.node("o_out", nid, name, expr, [src], code=where(sync, needle))
    page = {**g.dump(), "components": twin_map_docs.components(machine, g)}
    # block diagram view: the twin graph as declared in twin/graph.py
    page["blocks"] = blocks_of(twin.graph)
    # on the map the spinline goes on top of the model column: the observer loop closes there
    page["tables"] = sorted(g.tables, key=lambda t: t["id"] != "b_spinline")
    next(t for t in g.tables if t["id"] == "b_spinline")["subtitle"] = "the observer loop closes here"
    return page


def blocks_of(graph):
    """The block diagram view: the compiled graph as declared in the project's graph file, observers placed on their block."""
    blocks = graph.describe()
    # parameters and initial state of each block, as dtm studio lists them in its detail panel
    for node in blocks["nodes"]:
        instance = graph.nodes[node["name"]]
        node["params"] = dtm.node_values(getattr(instance, "params", None))
        node["state"] = dtm.node_values(getattr(instance, "state", None))
    for observer in blocks["observers"]:
        instance = graph.observers[observer["name"]]
        observer["node"] = getattr(instance, "block", None) or graph.producer.get(observer["output"], "")
        observer["param"] = getattr(instance, "param", "")
    return blocks


def build_project():
    """The page of a project that is not the FrED twin: its block diagram, no variable map (that one describes the FrED)."""
    folder, config = dtm.load_project(PROJECT, quiet=True)
    graph = dtm.build_graph(config)
    page = {**Graph().dump(), "components": [], "blocks": blocks_of(graph)}
    page["project"] = {"name": config.get("name") or os.path.basename(folder), "graph": config["graph"],
                       "note": "The loop overview and the variable map describe the FrED twin (sync.py, model_definition.py, "
                               "faults): this project has none of those, so only the block diagram is drawn."}
    return page


def render():
    """(page, {machine: graph})"""
    if FRED:
        data = {"stages": STAGES, "machines": {"fred3": build("fred3"), "mit": build("mit")}}
    else:
        page = build_project()
        data = {"stages": [], "machines": {"project": page}, "project": page["project"]}
    with open(TEMPLATE, encoding="utf-8") as fh:
        html = fh.read()
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    return html.replace("/*DATA*/null", payload), data["machines"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    ap.add_argument("--stdout", action="store_true", help="print the page instead of writing it")
    args = ap.parse_args()
    html, machines = render()
    if args.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(html)
        return
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(html)
    for name, g in machines.items():
        print("%s: %d variables, %d links" % (name, len(g["nodes"]), len(g["edges"])))
    print("written to %s" % os.path.abspath(args.out))
    if args.open:
        webbrowser.open("file:///" + os.path.abspath(args.out).replace("\\", "/"))


if __name__ == "__main__":
    main()
