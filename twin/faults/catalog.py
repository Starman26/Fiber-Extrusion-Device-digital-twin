"""Fault catalog: the fault library of the study (Table 7, F1-F11) plus the retired faults of earlier runs.

Each fault sets block health values in the twin while active ("twin": [(block, health parameter, value)]). Fields:

    code       F1..F11, the id in the paper's fault library ("" for retired faults)
    injection  how the fault reaches the real FrED in an episode:
                 "P" physical: a person does it on the machine (none in the library since 2026-12-14)
                 "S" software: the FrED's own software plays it (apps/fred3/python/twin/faults.py EFFECTS on the Pi,
                     or the fault layer to write in the ESP32 firmware)
                 "T" twin only: on screen and in the twin, never induced on the machine
    physical   the FrED 3.0 can play it by software (an EFFECTS entry on the Pi; spool_friction and feed_surging only
               with the fault layer of the ESP32 firmware); for "P" faults this is a rehearsal aid
    signature  the observable signature (shown to people and the evaluator, never to the agents)
    operator   what the person does on the machine, for "P" faults
    mode       how the twin moves the health value: "step" (twin/faults/fault.py also has ramp and saxena)
    enabled    False: kept so saved runs replay with their fault, but hidden from the fault lists
    notes      values still to measure, open points

Values marked "assumed" in notes have not been measured on the machine.
"""


def _fault(code, group, label, twin, injection, physical, signature="", operator="", notes="", enabled=True,
           mode="step"):
    return {"code": code, "group": group, "label": label, "twin": twin, "injection": injection,
            "physical": physical, "signature": signature, "operator": operator, "notes": notes,
            "enabled": enabled, "mode": mode}


FAULTS = {
    # ---- fault library F1-F11 (Table 7), options verified 2026-12-14 (outputs/fault_audit/fault_options.md).
    # Signatures are for the diameter loop off and the spool PID without derivative (Kd 0); numbers from the FrED 3.0
    # twin at 0.273 mm, nothing measured on a FrED 3.0 yet. "firmware fault layer": to write in the ESP32 firmware
    # (acts after the PID output limit or before the PID; STATUS keeps reporting the controller's command).
    "spool_friction": _fault(
        "F1", "Winding", "Spooler friction increase (bearing or gearbox drag)", [("motor", "friction", 1.2)], "S", True,
        signature="Spool duty ramps up about 14 points in 20-30 s and stays; speed dips 1-3 rpm for about 20 s, then "
                  "back on the set-point; heater unchanged",
        notes="no physical brake on the machine: the firmware fault layer subtracts a constant from the motor PWM after "
              "its limit (start with 36/255, tune until the duty rises ~14 points), a constant loss like a load torque. "
              "friction 1.2 assumed. Needs the ESP32 firmware with the fault layer (the stock firmware refuses it)"),
    "encoder_fault": _fault(
        "F2", "Winding", "Encoder count loss and read errors",
        [("encoder", "missed_counts", 0.2), ("encoder", "glitch_rate", 0.02)], "S", True,
        signature="Spool duty up about 15 points with the speed on the set-point; occasional speed spikes (about 4 in "
                  "20 s); fiber thins about 0.02 mm",
        notes="20 % of counts lost and 2 % of samples read x1.5-x4 (emulated outliers, assumed; with 10 % the outliers "
              "cancelled the count loss). The speed chart must plot raw samples. The MIT GUI discards readings above "
              "65 rpm (spooler.py), the FrED 3.0 firmware does not; the FrED GUI emulates only the count loss"),
    "supply_sag": _fault(
        "F3", "Winding", "Supply voltage sag (motor and heater)",
        [("motor", "drive_gain", 0.65), ("heater", "efficiency", 0.42)], "S", True,
        signature="Spool duty up about 15 points and heater duty stuck at its limit from about 25 s; temperature 1-2 C low",
        notes="bus at 65 %: motor x0.65, heater x0.42 (V squared). Holds only if heater and motor share the supply "
              "(check; a bench supply at ~7.8 V is the physical check), otherwise F3 is the same picture as F1. Heater "
              "part depends on the placeholder heater gain K2. Firmware fault layer: scale both PWMs after their limits "
              "(heater PWM at 12 bits); the FrED GUI plays it by scaling PID gains, which is not a weak actuator"),
    "heater_power_loss": _fault(
        "F4", "Thermal", "Heater power degradation", [("heater", "efficiency", 0.3)], "S", True,
        signature="Nothing in the first 20 s; heater duty climbs to its limit within about a minute and the "
                  "temperature sinks about 2.5 C per minute",
        notes="x0.3 placeholder: set the scale to 0.7 x nominal heater counts / 15 once the counts are measured "
              "(depends on the heater gain K2). The heater chart needs its limit drawn. Firmware fault layer: scale the "
              "heater PWM after its limit; the FrED GUI scales the PID gains instead, so on the machine the loop may "
              "recover the temperature"),
    "thermistor_drift": _fault(
        "F5", "Thermal", "Thermistor bias (step: connector or leakage fault)", [("thermistor", "offset", 8.0)], "S", True,
        signature="Measured temperature jumps about 7 C within seconds and the heater switches off; the reading is back "
                  "on the set-point about two minutes later",
        notes="reads high (safe side; never inject a negative bias). Matches the real MIT runs (+8.4..9.2 C, duty to 0). "
              "Firmware: add to the reading in PIDTempTask and in the STATUS builder; physical check ~27 kOhm across "
              "the NTC (estimate)"),
    "feed_surging": _fault(
        "F6", "Extruder", "Feed surging (preform voids, intermittent feeding)", [("stepper", "surge", 1.0)], "S", True,
        signature="Diameter swings in a 60 s sawtooth of about 0.07 mm, above and below its normal value, with no "
                  "actuator moving; in the first 20 s it only thins",
        notes="feed x0.2 for 20 s then x1.4 for 40 s, repeating (stepper surge_low, surge_high, surge_period: assumed). "
              "Firmware fault layer: same profile on the stepper speed, reported rpm unchanged. A necked rod cannot "
              "reach this size (about +-0.02 mm) nor be timed against the onset. Needs the ESP32 firmware with the fault "
              "layer (the stock firmware refuses it)"),
    "feeder_slip": _fault(
        "F7", "Extruder", "Extruder slip (missed steps)", [("stepper", "step_loss", 0.5)], "S", True,
        signature="Fiber thins about 0.03 mm in 20 s and 0.08 mm in two minutes at constant spool speed; nothing else moves",
        notes="feed x0.5: x0.7 (feed_slip, -0.045 mm) stayed inside the natural diameter variation in the 4 real runs. "
              "Real x0.5 untested (watch for fiber breaks)"),
    "camera_degraded": _fault(
        "F8", "Measurement", "Camera reading frozen (lost detection, lighting, occlusion)", [("camera", "dropout", 1.0)],
        "S", True,
        signature="Diameter reading stays exactly constant",
        notes="no new reading: the last one is held (the chart must hold it, no gap). On the machine the trace never "
              "stays flat more than ~3.5 s, so a constant value stands out; the twin's own trace is nearly flat until "
              "it has process noise. Dropping 90 % of frames was too weak"),
    "camera_wobble": _fault(
        "F9", "Measurement", "Camera reading oscillation (loose camera or lens)", [("camera", "wobble", 0.15)], "S", True,
        signature="Diameter reading swings about +0.15 / -0.15 mm every 20 s, 10 s up and 10 s down, with square "
                  "edges; the fiber itself does not change (with the diameter loop on, the spool follows the swing)",
        notes="replaces camera_shift (a +0.08 mm step, hard to tell from the natural wander) at the user's request "
              "2026-12-14: a large swing with a constant period. Amplitude 0.15 mm and period 20 s assumed; the "
              "natural trace never repeats with a fixed period"),
    "fan_failure": _fault(
        "F10", "Cooling", "Cooling fan failure (fan disabled)", [("fans", "efficiency", 0.0)], "S", True,
        signature="Fiber thickens slowly, about 0.03 mm in two minutes from fan 100 %: inside the natural variation",
        notes="weak: keep it only if the machine shows at least 0.05 mm or a clear rise in variance (run with the fan at "
              "100 %). Identified fan effect -11.7 % of diameter over 0-100 % (IG-028 run 2026-10-22). The reported fan "
              "duty must stay the command"),
    "thermal_runaway": _fault(
        "F11", "Thermal", "Heater driver stuck on; fiber break",
        [("heater", "stuck_on", 0.0588), ("spinline", "can_break", 1.0)], "T", False,
        signature="Temperature climbs steadily (+3 C in 20 s, +16 C in two minutes) with the heater duty at 0; the "
                  "fiber is lost after about 200 s",
        notes="twin and screen only. Heater stuck at the firmware limit 15/255 (stuck_on 0.0588); at full duty the "
              "FrED 3.0 twin heats 4.85 C/s, a placeholder; FrED 3.0 only: on the MIT profile 5.9 % is below the "
              "nominal duty. The fiber breaks above spinline T_break 127 degC (assumed)"),
    # ---- retired: faults of earlier runs (2026-11 paired runs, ORION plugin) and earlier definitions, kept so runs replay
    "preform_variation": _fault("", "Extruder", "Preform diameter variation (+-10 % every 5 mm)",
                                [("nozzle", "preform_var", 0.1), ("nozzle", "preform_period", 5.0)], "P", False,
                                notes="retired: see feed_surging (F6); +-0.008 mm, not observable", enabled=False),
    "feed_slip": _fault("", "Extruder", "Extruder slip (feed x0.7)", [("stepper", "step_loss", 0.3)], "S", True,
                        notes="retired: see feeder_slip (F7)", enabled=False),
    "camera_low_speed": _fault("", "Measurement", "Low spool speed disrupting camera readings",
                               [("camera", "min_speed", 12.0)], "P", False,
                               notes="retired: an operating limit, not an injected fault; see camera_wobble (F9)", enabled=False),
    "heater_degraded": _fault("", "Thermal", "Heater degraded (60 % power)", [("heater", "efficiency", 0.6)], "S", True,
                              notes="retired: see heater_power_loss (F4); at x0.6 the PID hides it", enabled=False),
    "encoder_missed": _fault("", "Winding", "Encoder missing pulses (20 %)", [("encoder", "missed_counts", 0.2)], "S", True,
                             notes="retired: see encoder_fault (F2), which adds read glitches", enabled=False),
    "bearing_wear": _fault("", "Winding", "Take-up bearing wear (drive x0.65)", [("motor", "drive_gain", 0.65)], "S", True,
                           notes="retired: see supply_sag (F3) and spool_friction (F1)", enabled=False),
    "fan_degraded": _fault("", "Cooling", "Fan degraded (30 % airflow)", [("fans", "efficiency", 0.3)], "S", True,
                           notes="retired: see fan_failure (F10)", enabled=False),
    "camera_dropout": _fault("", "Measurement", "Camera dropping frames (60 %)", [("camera", "dropout", 0.6)], "S", True,
                             notes="retired: see camera_degraded (F8)", enabled=False),
    "camera_bias": _fault("", "Measurement", "Camera calibration offset (+0.05 mm)", [("camera", "bias", 0.05)], "S", True,
                          notes="retired: see camera_wobble (F9)", enabled=False),
    "camera_shift": _fault("", "Measurement", "Camera calibration shift (+0.08 mm step)", [("camera", "bias", 0.08)], "S", True,
                           notes="retired 2026-12-14: see camera_wobble (F9)", enabled=False),
    "nozzle_clog": _fault("", "Extruder", "Partial nozzle clog (50 %)", [("nozzle", "clog", 0.5)], "T", False,
                          notes="retired: not in the fault library", enabled=False),
    "belt_slip": _fault("", "Winding", "Belt slip (20 %)", [("spool", "belt_slip", 0.2)], "T", False,
                        notes="retired: not in the fault library", enabled=False),
}

INJECTIONS = ("P", "S", "T")
FIELDS = ("code", "group", "label", "twin", "injection", "physical", "signature", "operator", "notes", "enabled", "mode")


import copy as _copy

DEFAULT = _copy.deepcopy(FAULTS)   # the code catalog, untouched by extend()


def extend(rows, graph=None):
    """Replace FAULTS with table rows ({id, code, group, label, twin: [[block, param, value]...], injection, physical,
    signature, operator, notes, enabled, mode}).

    Rows whose twin entries name a block or health parameter the graph lacks, or whose injection is not P, S or T, are
    skipped; the skipped ids are returned. Disabled rows are kept with enabled False (hidden from the lists, still
    played when a saved run names them), and code catalog faults the rows leave out are kept the same way. Called by
    apps/scripts/faults_table.py and at import when TWIN_FAULTS_FILE names a JSON file written by it, so the app, the
    shadow twin and the playback all see the same list.
    """
    kept, skipped = {}, []
    for row in rows:
        fid = str(row.get("id", "")).strip()
        if not fid:
            continue
        twin = []
        for entry in row.get("twin") or []:
            if not isinstance(entry, (list, tuple)) or len(entry) != 3:
                twin = None
                break
            block, param, value = entry
            if graph is not None:
                b = graph.blocks.get(block) if hasattr(graph, "blocks") else None
                health = getattr(b, "health", None)
                if health is None or param not in health:
                    twin = None
                    break
            twin.append((str(block), str(param), value))
        physical = bool(row.get("physical", False))
        injection = str(row.get("injection") or ("S" if physical else "T")).strip().upper()
        if twin is None or injection not in INJECTIONS:
            skipped.append(fid)
            continue
        kept[fid] = _fault(str(row.get("code") or ""), row.get("group") or "Other", row.get("label") or fid, twin,
                           injection, physical, signature=str(row.get("signature") or ""),
                           operator=str(row.get("operator") or ""), notes=str(row.get("notes") or ""),
                           enabled=bool(row.get("enabled", True)), mode=str(row.get("mode") or "step"))
    for fid, spec in DEFAULT.items():
        if fid not in kept and fid not in skipped:
            kept[fid] = dict(_copy.deepcopy(spec), enabled=False)
    FAULTS.clear()
    FAULTS.update(kept)
    return skipped


def listed():
    """The enabled faults, in catalog order: what the app, the workflows and the agents' runners offer."""
    return {fid: spec for fid, spec in FAULTS.items() if spec.get("enabled", True)}


def _load_file():
    import json
    import os
    path = os.environ.get("TWIN_FAULTS_FILE", "")
    if not path:
        return
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return
    rows = data.get("faults", data) if isinstance(data, dict) else data
    if isinstance(rows, list) and rows:
        extend(rows)


_load_file()


class TwinFaults:
    """Apply and clear catalog step faults on FrEDTwin blocks."""

    def __init__(self, twins):
        self.twins = list(twins)
        self.active = ""
        self._nominal = []   # (block_obj, param, value) to restore

    def set(self, kind):
        kind = kind or ""
        if kind == self.active:
            return
        self.clear()
        if kind not in FAULTS:
            return
        for twin in self.twins:
            for block, param, value in FAULTS[kind]["twin"]:
                b = twin.blocks[block]
                self._nominal.append((b, param, b.health[param]))
                b.health[param] = value
        self.active = kind

    def clear(self):
        for b, param, value in reversed(self._nominal):
            b.health[param] = value
        self._nominal = []
        self.active = ""
