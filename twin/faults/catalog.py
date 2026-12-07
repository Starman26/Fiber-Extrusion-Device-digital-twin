"""Fault catalog, grouped like industrial extruder and winder faults.

Each fault sets block health values while active. "physical": also reproduced on the FrED by
apps/fred3/python/twin/faults.py (FrED 3.0) and fred-device-mod/twin_faults.py (MIT FrED). One fixed severity per fault.
"""

FAULTS = {
    # thermal
    "heater_degraded": {"group": "Thermal", "label": "Heater degraded (60 % power)",
                        "twin": [("heater", "efficiency", 0.6)], "physical": True},
    "thermistor_drift": {"group": "Thermal", "label": "Temperature sensor drift (+8 °C)",
                         "twin": [("thermistor", "offset", 8.0)], "physical": True},
    # extruder
    "feed_slip": {"group": "Extruder", "label": "Feed slip / starvation (30 % lost)",
                  "twin": [("stepper", "step_loss", 0.3)], "physical": True},
    "nozzle_clog": {"group": "Extruder", "label": "Partial nozzle clog (50 %)",
                    "twin": [("nozzle", "clog", 0.5)], "physical": False},
    # winding / tension
    "bearing_wear": {"group": "Winding", "label": "Take-up bearing wear (drive x0.65)",
                     "twin": [("motor", "drive_gain", 0.65)], "physical": True},   # same as twin_faults.py: duty x 0.65
    "encoder_missed": {"group": "Winding", "label": "Encoder missing pulses (20 %)",
                       "twin": [("encoder", "missed_counts", 0.2)], "physical": True},
    "belt_slip": {"group": "Winding", "label": "Belt slip (20 %)",
                  "twin": [("spool", "belt_slip", 0.2)], "physical": False},
    # cooling
    "fan_degraded": {"group": "Cooling", "label": "Fan degraded (30 % airflow)",
                     "twin": [("fans", "efficiency", 0.3)], "physical": True},
    # measurement
    "camera_bias": {"group": "Measurement", "label": "Camera calibration offset (+0.05 mm)",
                    "twin": [("camera", "bias", 0.05)], "physical": True},
    "camera_dropout": {"group": "Measurement", "label": "Camera dropping frames (60 %)",
                       "twin": [("camera", "dropout", 0.6)], "physical": True},
}


import copy as _copy

DEFAULT = _copy.deepcopy(FAULTS)   # the code catalog, untouched by extend()


def extend(rows, graph=None):
    """Replace FAULTS with table rows ({id, group, label, twin: [[block, param, value]...], physical, enabled}).

    Rows whose twin entries name a block or health parameter the graph lacks are skipped; the skipped ids are
    returned. Disabled rows are dropped. Called by apps/scripts/faults_table.py and at import when TWIN_FAULTS_FILE
    names a JSON file written by it, so the app, the shadow twin and the playback all see the same list.
    """
    kept, skipped = {}, []
    for row in rows:
        fid = str(row.get("id", "")).strip()
        if not fid or not row.get("enabled", True):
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
        if twin is None:
            skipped.append(fid)
            continue
        kept[fid] = {"group": row.get("group") or "Other", "label": row.get("label") or fid,
                     "twin": twin, "physical": bool(row.get("physical", False))}
    FAULTS.clear()
    FAULTS.update(kept)
    return skipped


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
