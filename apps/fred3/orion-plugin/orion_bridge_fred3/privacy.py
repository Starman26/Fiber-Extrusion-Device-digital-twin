"""Fields this device keeps from the agent.

The information experiments on the FrED give an agent the camera, the twin, or both,
and ask it to judge the process. Two things would spoil that if the agent saw them,
and both are withheld by default:

* the Keyence IG-028 laser gauge, the hidden ground truth of the fiber diameter
  (preset ``ig``);
* the machine's fault state: the fault name wherever the machine reports it
  (``fault`` in status, history and telemetry; ``last_fault_ended``;
  ``active_on_machine``; ``fault_on`` / ``fault_off`` events), and the unaltered
  ``*_true`` columns a fault leaves next to the altered reading (preset ``fault``).
  What the agent itself injected stays in the reply to its own inject_fault and
  fault scenario actions; the machine's view never names it.

The device's ``hidden_fields`` setting lists presets and glob patterns (``fnmatch``),
comma-separated; its default is ``ig, fault`` and an empty value hides nothing.
Hiding is by name, on every level of an answer and on lists of column names, so a
new gauge column that follows the machine's naming (``ig_*``) is hidden without a
code change. The live rows stream (``streaming.py``) is NOT filtered: it feeds the
researcher's own twin, which hides the gauge on its side and needs it for validation.
"""
from __future__ import annotations

import fnmatch
from typing import Any, Dict, Iterable, List, Optional

DEFAULT = "ig, fault"
PRESETS: Dict[str, List[str]] = {
    # agent-facing status names and raw session columns of the laser gauge
    "ig": ["ig_*", "*_ig_*", "*_ig", "diameter_ig_mm", "ig_connected"],
    # the unaltered readings logged during a fault (temperature_true_C, spooler_rpm_true)
    "fault": ["*_true_C", "*_true"],
}
FAULT_PRESET = "fault"
# answer keys that name the machine's fault; handled by the handler, not by strip(),
# because 'fault' is also a scenario step name (plan_s, windows)
FAULT_NAMES = frozenset({"fault", "last_fault_ended", "active_on_machine"})
FAULT_EVENT_PREFIXES = ("fault_on", "fault_off")


class Hidden:
    def __init__(self, patterns: Iterable[str] = (), fault: bool = False):
        self.patterns = [p for p in (str(p).strip() for p in patterns) if p]
        self.fault = bool(fault)

    @classmethod
    def from_config(cls, value: Any) -> "Hidden":
        """``hidden_fields``: presets and glob patterns, comma-separated; '' or 'none' hides nothing."""
        text = str(DEFAULT if value is None else value).strip()
        if text.lower() in ("", "none", "off", "false"):
            return cls()
        patterns: List[str] = []
        fault = False
        for part in text.replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if part.lower() == FAULT_PRESET:
                fault = True
            patterns.extend(PRESETS.get(part.lower(), [part]))
        return cls(patterns, fault)

    def __bool__(self) -> bool:
        return bool(self.patterns) or self.fault

    def is_hidden(self, name: Any) -> bool:
        """Whether a field of this name is withheld (as a status key, history field or column)."""
        text = str(name)
        if self.fault and text in FAULT_NAMES:
            return True
        return any(fnmatch.fnmatchcase(text, p) for p in self.patterns)

    def names(self, names: Iterable[Any]) -> List[Any]:
        return [n for n in names if not self.is_hidden(n)]

    def strip(self, value: Any, key: Any = None) -> Any:
        """A copy without pattern-hidden keys, at every level. A list of column names (under a
        key named ``columns``, ``*_columns`` or ``fields``) is filtered too; other lists of
        strings, such as ``unknown_fields`` or warnings, are left as they are. The fault
        keys are not stripped here (``fault`` is also a scenario step): the handler omits them."""
        if not self.patterns:
            return value
        if isinstance(value, dict):
            return {k: self.strip(v, k) for k, v in value.items() if not self._pattern_hidden(k)}
        if isinstance(value, list):
            if value and all(isinstance(v, str) for v in value) and self._is_name_list(key):
                return self.names(value)
            return [self.strip(v) for v in value]
        return value

    def _pattern_hidden(self, name: Any) -> bool:
        text = str(name)
        return any(fnmatch.fnmatchcase(text, p) for p in self.patterns)

    @staticmethod
    def _is_name_list(key: Any) -> bool:
        text = str(key or "")
        return text == "fields" or text == "columns" or text.endswith("_columns")

    # ── the machine's fault state ─────────────────────────────────────────────

    def events(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """The event log without the fault events, when the fault state is hidden."""
        if not self.fault:
            return events
        return [e for e in events
                if not str(e.get("event", "")).startswith(FAULT_EVENT_PREFIXES)]

    def without_name(self, info: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """A fault record (held by the bridge, running scenario) without the fault's name."""
        if info is None or not self.fault:
            return info
        return {k: v for k, v in info.items() if k not in ("name", "fault")}

    def describe(self) -> str:
        parts = list(self.patterns)
        if self.fault:
            parts.append("the machine's fault state (fault, last_fault_ended, active_on_machine, fault events)")
        return ", ".join(parts) if parts else "nothing"
