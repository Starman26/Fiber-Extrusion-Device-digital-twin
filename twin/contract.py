"""The machine contract: what a FrED session must carry for the twin to follow it (twin/contract.json).

One file names, for both sides, the columns of a session (data_retrieval.py CSV or twin_link.py rows) the twin reads
and the ones it writes:

    modes, open_loop, inputs, gains   run inputs of FrEDTwin.apply() read from each row (row_inputs)
    measured, diameter                real sensors that correct the synced twin (measurements)
    follow, machines                  real duties the synced plant can run on (an observer says which one it needs)
    outputs, innovation               twin signal -> column written next to the device's (<column>_twin, _sync)
    phase, fault, groups              fiber phase, fault columns, column groups of the viewers

    from twin.contract import CONTRACT
    CONTRACT.row_inputs(row)                   {"heater_mode": "closed", "temperature_setpoint": 95.0, ...}
    CONTRACT.measurements(row)                 {"measured_temperature": 97.1, "measured_rpm": 30.2}
    CONTRACT.default_follow("mit")             ("heater_pwm",)
    CONTRACT.missing(header)                   columns of the contract a CSV header lacks, by role

A machine that logs other names edits contract.json, not the twin.
"""
import json
import math
import os

__all__ = ["CONTRACT", "Contract", "FILE", "load_contract", "num"]

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contract.json")


def num(row, *names):
    """First numeric value of the named columns, or None."""
    for name in names:
        value = row.get(name)
        if value is None or value == "":
            continue
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isnan(value):
            return value
    return None


class Contract:
    """The parsed contract. Attributes hold the sections of the file as tuples/dicts; methods read rows with them."""

    def __init__(self, data: dict):
        self.data = data
        self.version = data.get("version", 1)
        self.time = data.get("time", "t_s")
        self.event = data.get("event", "event")
        self.label = data.get("label", "label")
        self.meta_machine = data.get("meta_machine", "twin_machine")
        self.modes = {mode: dict(columns) for mode, columns in data.get("modes", {}).items()}
        self.open_loop = {k: tuple(v) for k, v in data.get("open_loop", {}).items()}
        self.inputs = {k: tuple(v) for k, v in data.get("inputs", {}).items()}
        self.gains = tuple(data.get("gains", ()))
        self.measured = {k: tuple(v) for k, v in data.get("measured", {}).items()}
        diameter = dict(data.get("diameter", {}))
        self.diameter_default = diameter.pop("default", None)
        self.diameter_sources = diameter
        self.initial_temperature = tuple(data.get("initial_temperature", ()))
        self.follow = dict(data.get("follow", {}))
        self.outputs = dict(data.get("outputs", {}))
        self.innovation = dict(data.get("innovation", {}))
        phase = data.get("phase", {})
        self.phase_column = phase.get("column", "phase")
        self.phase_ok = phase.get("ok", "extrusion_ok")
        self.phase_broken = tuple(phase.get("broken", ()))
        fault = data.get("fault", {})
        self.fault_column, self.fault_twin, self.fault_id = fault.get("column", "fault"), fault.get("twin", "fault_twin"), fault.get("id", "fault_id")
        self.machines = {name: dict(spec) for name, spec in data.get("machines", {}).items()}
        self.groups = {name: list(columns) for name, columns in data.get("groups", {}).items()}
        self.numeric = tuple(self.inputs) + tuple(self.open_loop) + self.gains

    # ---- reading rows ------------------------------------------------------------------------------------------
    def mode(self, row, name) -> str:
        """"closed" | "open" | "off" of a loop from its flag columns."""
        columns = self.modes[name]
        if "closed" in columns and num(row, columns["closed"]):
            return "closed"
        if "open" in columns and num(row, columns["open"]):
            return "open"
        return "off"

    def row_inputs(self, row) -> dict:
        """Run inputs (FrEDTwin.apply keys) held by the machine at this row: modes, open-loop duties, setpoints, gains > 0."""
        want = {name: self.mode(row, name) for name in self.modes}
        for key, columns in self.open_loop.items():
            loop = key.replace("_pwm", "_mode")
            if want.get(loop) == "open":
                value = num(row, *columns)
                want[key] = 0.0 if value is None else value
        for key, columns in self.inputs.items():
            value = num(row, *columns)
            if value is not None:
                want[key] = value
        for key in self.gains:
            value = num(row, key)
            if value is not None and value > 0:
                want[key] = value
        return want

    def measurements(self, row) -> dict:
        """{twin signal: value or None} of the real sensors (fiber diameter is read apart: diameter_column)."""
        return {signal: num(row, *columns) for signal, columns in self.measured.items()}

    def diameter_column(self, source=None) -> str:
        """Column of the diameter the synced twin follows: a key of "diameter" (camera, ig) or the default."""
        source = source or self.diameter_default
        if source not in self.diameter_sources:
            raise KeyError(f"no diameter source {source!r}: one of {', '.join(self.diameter_sources)}")
        return self.diameter_sources[source]

    def default_follow(self, machine) -> tuple:
        """Actuators whose real duty the synced plant runs on by default for a machine."""
        return tuple(self.machines.get(machine, {}).get("follow", ()))

    def followed(self, row, follow) -> dict:
        """{actuator: real duty or None} for the actuators in follow (names of self.follow)."""
        return {key: (num(row, column) if key in follow else None) for key, column in self.follow.items()}

    # ---- checking a session ------------------------------------------------------------------------------------
    def required(self) -> dict:
        """{role: columns} a session must carry: the time, every mode flag, one column of each input and measurement."""
        roles = {"time": [self.time]}
        roles["modes"] = [column for columns in self.modes.values() for column in columns.values()]
        roles["inputs"] = [columns[0] for columns in self.inputs.values()]
        roles["measured"] = [columns[0] for columns in self.measured.values()]
        roles["diameter"] = [self.diameter_column()]
        roles["follow"] = list(self.follow.values())
        return roles

    def missing(self, header) -> dict:
        """{role: missing columns} of a CSV header (any iterable of names); an alias in the header counts."""
        names = set(header)
        out = {}
        alternatives = {**{v[0]: v for v in self.inputs.values()}, **{v[0]: v for v in self.measured.values()}}
        for role, columns in self.required().items():
            lost = [c for c in columns if not (c in names or any(a in names for a in alternatives.get(c, ())))]
            if lost:
                out[role] = lost
        return out


def load_contract(path=FILE) -> Contract:
    with open(path, encoding="utf-8") as fh:
        return Contract(json.load(fh))


CONTRACT = load_contract()
