"""Fault audit: does each catalog fault change the twin, and does a chart of the Digital Twin panel show it?

    python validation/fault_audit.py [--machine fred3] [--jobs 4] [--only id,id]

Each fault of twin/faults/catalog.py (library and retired) runs against the same twin without the fault, in three
operating conditions, and every logged signal is compared over the time the fault is on:

    extruding    feed on, spool at its set-point, diameter loop off
    loop         the same with the diameter loop closed on the nominal diameter
    no_fiber     feed off: nothing is extruded (a session with the extruder stopped)

A signal "moves" when its mean over the settled window shifts more than its threshold (THRESHOLDS: what one can see
on a chart), or its mean over the first minute of the fault shifts more than twice the threshold (a transient the
loops then correct), or its spread grows to more than twice the nominal and half the threshold, or, for the camera,
when readings stop arriving. Means, not point by point: the FrED 3.0 temperature loop cycles +-1 C with or without a
fault, and a phase shift of that cycle is not a change.
A moved signal is "shown" when a trace of the Digital Twin dashboard (twin/charts/twin_panel.py) reads its column.
Writes outputs/fault_audit/<machine>.json and .md; prints the table.
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

T_END, T_FAULT, T_SETTLED = 500.0, 150.0, 250.0
# signal: (threshold, unit, label). Thresholds: the smallest change one would notice on the chart.
THRESHOLDS = {
    "measured_temperature": (1.0, "°C", "temperature (thermistor)"),
    "hot_end_temperature": (1.0, "°C", "hot-end temperature (true)"),
    "heater_pwm": (0.5, "%", "heater duty"),
    "measured_rpm": (1.0, "rpm", "spooler rpm (encoder)"),
    "rpm": (1.0, "rpm", "spooler rpm (true)"),
    "motor_pwm": (2.0, "%", "spooler duty"),
    "target_rpm": (1.0, "rpm", "spooler set-point"),
    "measured_diameter": (0.01, "mm", "diameter (camera)"),
    "fiber_diameter": (0.01, "mm", "fiber diameter (true)"),
    "fan_level": (0.05, "-", "fan airflow level"),
    "filament_temperature": (1.0, "°C", "filament temperature"),
    "feed_speed": (0.005, "mm/s", "feed speed"),
    "flow_rate": (0.08, "mm³/s", "flow rate"),
    "take_up_speed": (1.0, "mm/s", "take-up speed"),
}
CONDITIONS = ("extruding", "loop", "no_fiber")
OPERATOR_SIGNALS = ("measured_temperature", "heater_pwm", "measured_rpm", "motor_pwm", "measured_diameter")
OPERATOR = {"camera_low_speed": [{"t": T_FAULT, "set": {"rpm_setpoint": 10.0}}]}   # F9: the person lowers the spool speed


def simulate(job):
    """One run. job: (machine, condition, fault id or None, nominal diameter for the loop)."""
    machine, condition, kind, d_nominal = job
    from twin import FrEDTwin
    from twin.faults import Fault
    from twin.faults.catalog import DEFAULT
    kw = {"machine": machine, "seed": 1, "t_end": T_END, "fail_hold": 1e9}
    kw["initial_temperature"] = FrEDTwin(machine=machine, t_end=1.0).setpoints["temperature"]
    if condition == "loop" and machine != "mit":
        kw.update(diameter_mode="closed", diameter_setpoint=d_nominal)
    if condition == "no_fiber":
        kw["feed_rpm"] = 0.0
    faults = [Fault(b, p, T_FAULT, v) for b, p, v in DEFAULT[kind]["twin"]] if kind else []
    df = FrEDTwin(faults=faults, schedule=OPERATOR.get(kind, ()), **kw).run()
    return machine, condition, kind, {c: df[c].astype(float).tolist() for c in ("t", *THRESHOLDS) if c in df}


def compare(nominal, faulted):
    """{signal: {"shift", "peak", "spread", "held", "moves"}} over the time the fault is on."""
    import numpy as np
    t = np.asarray(nominal["t"])
    first, settled = (t >= T_FAULT) & (t < T_FAULT + 60.0), t >= T_SETTLED
    out = {}
    for signal, (threshold, _unit, _label) in THRESHOLDS.items():
        if signal not in nominal:
            continue
        a, b = np.asarray(nominal[signal]), np.asarray(faulted[signal])
        shift = float(np.mean(b[settled]) - np.mean(a[settled]))
        peak = float(np.mean(b[first]) - np.mean(a[first]))
        sa, sb = float(np.std(a[settled])), float(np.std(b[settled]))
        held = signal == "measured_diameter" and len(set(b[settled])) <= 1 < len(set(a[settled]))
        moves = abs(shift) > threshold or abs(peak) > 2.0 * threshold or (sb > 2.0 * sa and sb > threshold / 2.0) or held
        at = lambda lo, hi: float(np.mean(b[(t >= T_FAULT + lo) & (t < T_FAULT + hi)]) - np.mean(a[(t >= T_FAULT + lo) & (t < T_FAULT + hi)]))
        out[signal] = {"d20": at(10.0, 20.0), "d120": at(90.0, 120.0), "nominal": float(np.mean(a[settled])),
                       "shift": shift, "peak": peak, "spread": [sa, sb], "held": bool(held), "moves": bool(moves)}
    return out


def charted(machine):
    """{twin signal: chart title} for the signals a trace of the Digital Twin dashboard reads."""
    from twin.charts import build_dashboards
    from twin.columns import COLUMNS
    spec = build_dashboards(machine)["twin"]
    spec = spec.compile() if hasattr(spec, "compile") else spec
    by_column = {}
    for section in spec["sections"]:
        for chart in section["charts"]:
            for trace in chart["traces"]:
                for source in trace["source"]:
                    for suffix in ("_twin", "_sync", "_change"):
                        if source.endswith(suffix):
                            source = source[:-len(suffix)]
                    by_column.setdefault(source, chart["title"])
    return {signal: by_column[column] for signal, column in COLUMNS.items() if column in by_column}


def fmt(value, unit):
    return ("%+.3f" if abs(value) < 1 else "%+.1f") % value + " " + unit


def report(machine, results, shown):
    from twin.faults.catalog import DEFAULT
    lines = ["# Fault audit, twin %s" % machine, "",
             "Fault on from %.0f s; shift = mean change over %.0f-%.0f s against the same run without the fault."
             % (T_FAULT, T_SETTLED, T_END), ""]
    summary = []
    for kind, spec in DEFAULT.items():
        per = results[kind]
        lines += ["## %s %s (%s)%s" % (spec["code"] or "retired", spec["label"], kind, "" if spec["enabled"] else "  [hidden]"),
                  "twin: " + "; ".join("%s.%s = %s" % e for e in spec["twin"]), "",
                  "| condition | signals on a chart that move | signals that move with no chart |", "|---|---|---|"]
        verdicts = {}
        for condition in CONDITIONS:
            if condition not in per:
                continue
            seen, unseen = [], []
            for signal, m in per[condition].items():
                if not m["moves"]:
                    continue
                _thr, unit, label = THRESHOLDS[signal]
                if m["held"]:
                    text = "%s readings stop" % label
                elif abs(m["shift"]) > THRESHOLDS[signal][0]:
                    text = "%s %s" % (label, fmt(m["shift"], unit))
                elif abs(m["peak"]) > 2.0 * THRESHOLDS[signal][0]:
                    text = "%s %s in the first minute, then corrected" % (label, fmt(m["peak"], unit))
                else:
                    text = "%s spread x%.1f" % (label, m["spread"][1] / max(m["spread"][0], 1e-12))
                (seen if signal in shown else unseen).append(text + (" [%s]" % shown[signal] if signal in shown else ""))
            verdicts[condition] = "visible" if seen else "hidden" if unseen else "no change"
            lines.append("| %s | %s | %s |" % (condition, "; ".join(seen) or "-", "; ".join(unseen) or "-"))
        lines += ["", "Episode timing, what the operator sees (change against the run without the fault at +20 s / +120 s / settled):", ""]
        for condition in CONDITIONS:
            if condition not in per:
                continue
            cells = []
            for signal in OPERATOR_SIGNALS:
                m = per[condition].get(signal)
                if m is None:
                    continue
                _thr, unit, label = THRESHOLDS[signal]
                cells.append("%s %s / %s / %s (nominal %.3g)" % (label, fmt(m["d20"], unit), fmt(m["d120"], unit),
                                                             "stops" if m["held"] else fmt(m["shift"], unit), m["nominal"]))
            lines.append("- %s: %s" % (condition, "; ".join(cells)))
        lines.append("")
        summary.append((spec["code"] or "-", kind, spec["enabled"], verdicts))
    head = ["## Summary", "", "| code | fault | " + " | ".join(CONDITIONS) + " |", "|---|---|" + "---|" * len(CONDITIONS)]
    for code, kind, enabled, verdicts in summary:
        head.append("| %s | %s%s | %s |" % (code, kind, "" if enabled else " (hidden)",
                                           " | ".join(verdicts.get(c, "n/a") for c in CONDITIONS)))
    return "\n".join(lines[:4] + head + [""] + lines[4:]) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--machine", default="fred3")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", default="")
    args = parser.parse_args(argv)
    from twin.faults.catalog import DEFAULT
    kinds = [k for k in DEFAULT if not args.only or k in args.only.split(",")]
    conditions = [c for c in CONDITIONS if not (c == "loop" and args.machine == "mit")]
    _, _, _, base = simulate((args.machine, "extruding", None, None))
    d_nominal = round(sum(base["fiber_diameter"][-500:]) / 500.0, 3)
    jobs = [(args.machine, c, k, d_nominal) for c in conditions for k in [None, *kinds]]
    with Pool(args.jobs) as pool:
        runs = {(c, k): data for _, c, k, data in pool.imap_unordered(simulate, jobs)}
    results = {k: {c: compare(runs[(c, None)], runs[(c, k)]) for c in conditions} for k in kinds}
    shown = charted(args.machine)
    text = report(args.machine, results, shown)
    folder = os.path.join(ROOT, "outputs", "fault_audit")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, args.machine + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"machine": args.machine, "nominal_diameter": d_nominal, "charted": shown, "results": results}, fh, indent=1)
    with open(os.path.join(folder, args.machine + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
