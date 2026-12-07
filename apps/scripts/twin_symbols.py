"""Names the code editors of the app offer after an @: the columns of the machine and of the twin, the blocks of the
graph and its signals, each with the Python literal it stands for.

    python apps/scripts/twin_symbols.py            request on stdin: {"file": "graph" | "charts" | "charts_app", "machine": "mit"}

Prints {"ok": true, "machine": ..., "symbols": [{"ref": "physical.measured_temperature", "insert": "\\"temperature_filtered_C\\"",
"about": "...", "files": ["charts", "charts_app"]}, ...]}. The editor replaces @ref with insert, so the saved code is
plain Python. Namespaces:

    physical.<signal>     column(s) of the machine for that signal (twin/contract.json)         chart files
    twin.<signal>         the free twin's column next to the machine (<column>_twin), or the      chart files
                          column of a run of the twin alone (twin/columns.py)
    sync.<signal>         the synced twin's column (<column>_sync, learned parameters, innovation) chart files
    twin.<block>[.<name>] a block of the graph, one of its states or parameters ("block.name")    graph file
    signal.<name>         an input of the graph or the output of one of its nodes                graph file
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401

CHARTS = ("charts", "charts_app")
GRAPH = ("graph",)


def literal(names) -> str:
    """Python literal of one column name or of a tuple of aliases."""
    names = tuple(dict.fromkeys(n for n in names if n))
    return json.dumps(names[0]) if len(names) == 1 else "(" + ", ".join(json.dumps(n) for n in names) + ")"


def physical_symbols(contract, columns) -> list:
    symbols = []
    seen = {}
    for signal, column in contract.outputs.items():
        seen.setdefault(signal, []).append(column)
    for source in (contract.measured, contract.inputs):
        for signal, aliases in source.items():
            seen.setdefault(signal, []).extend(aliases)
    for signal, aliases in contract.open_loop.items():
        seen.setdefault(f"{signal}_open", []).extend(aliases)
    for signal, column in contract.follow.items():
        seen.setdefault(signal, []).append(column)
    for signal, aliases in seen.items():
        if signal in columns:
            aliases.append(columns[signal])
        symbols.append({"ref": f"physical.{signal}", "insert": literal(aliases),
                        "about": f"machine column of {signal}", "files": list(CHARTS)})
    diameter = contract.data.get("diameter", {})
    if diameter.get("camera"):
        symbols.append({"ref": "physical.measured_diameter", "insert": literal([diameter["camera"], columns.get("measured_diameter")]),
                        "about": "camera diameter", "files": list(CHARTS)})
    if diameter.get("ig"):
        symbols.append({"ref": "physical.ig_diameter", "insert": literal([diameter["ig"]]),
                        "about": "IG sensor diameter", "files": list(CHARTS)})
    for gain in contract.gains:
        symbols.append({"ref": f"physical.{gain}", "insert": literal([gain]), "about": "controller gain", "files": list(CHARTS)})
    for mode, names in contract.data.get("modes", {}).items():
        for kind, column in names.items():
            symbols.append({"ref": f"physical.{mode}_{kind}", "insert": literal([column]), "about": f"{mode} flag", "files": list(CHARTS)})
    for key in ("time", "phase", "fault"):
        value = contract.data.get(key)
        column = value.get("column") if isinstance(value, dict) else value
        if column:
            symbols.append({"ref": f"physical.{key}", "insert": literal([column]), "about": f"{key} column", "files": list(CHARTS)})
    return symbols


def twin_symbols(contract, columns, graph) -> list:
    symbols = []
    for signal, column in contract.outputs.items():
        symbols.append({"ref": f"twin.{signal}", "insert": literal([f"{column}_twin"]),
                        "about": "free twin next to the machine", "files": list(CHARTS)})
        symbols.append({"ref": f"sync.{signal}", "insert": literal([f"{column}_sync"]),
                        "about": "synced twin", "files": list(CHARTS)})
    for signal, column in columns.items():
        if signal not in contract.outputs:
            symbols.append({"ref": f"twin.{signal}", "insert": literal([column]),
                            "about": "column of a run of the twin", "files": list(CHARTS)})
    symbols.append({"ref": "sync.k", "insert": literal(["k_sync"]), "about": "spinline level learned from the diameter", "files": list(CHARTS)})
    symbols.append({"ref": "twin.residual", "insert": literal(["residual_mm"]), "about": "measured minus free twin diameter", "files": list(CHARTS)})
    for name, observer in graph.observers.items():
        param = getattr(observer, "param", None)
        if param:
            symbols.append({"ref": f"sync.{name}_{param}", "insert": literal([f"{name}_{param}_sync"]),
                            "about": f"{param} of {observer.block} learned by the synced twin", "files": list(CHARTS)})
        if name in contract.innovation:
            symbols.append({"ref": f"sync.innovation_{name}", "insert": literal([contract.innovation[name]]),
                            "about": f"innovation of the {name} observer", "files": list(CHARTS)})
    return symbols


def graph_symbols(graph) -> list:
    symbols = []
    for name, node in graph.nodes.items():
        symbols.append({"ref": f"twin.{name}", "insert": json.dumps(name), "about": f"{type(node).__name__} block", "files": list(GRAPH)})
        for state in getattr(node, "state", {}) or {}:
            symbols.append({"ref": f"twin.{name}.{state}", "insert": json.dumps(f"{name}.{state}"), "about": "state", "files": list(GRAPH)})
        for param in getattr(node, "params", {}) or {}:
            symbols.append({"ref": f"twin.{name}.{param}", "insert": json.dumps(f"{name}.{param}"), "about": "parameter", "files": list(GRAPH)})
    for signal in graph.inputs:
        symbols.append({"ref": f"signal.{signal}", "insert": json.dumps(signal), "about": "input of the graph", "files": list(GRAPH)})
    for signal, producer in graph.producer.items():
        symbols.append({"ref": f"signal.{signal}", "insert": json.dumps(signal), "about": f"output of {producer}", "files": list(GRAPH)})
    return symbols


def project_graph():
    """The compiled graph of the open project, from its twin.json (a project of another template than the FrED)."""
    from digital_twin_modeler import cli as dtm

    folder, config = dtm.load_project(PROJECT, quiet=True)
    return dtm.build_graph(config)


def symbols(machine="mit", file=None) -> dict:
    try:
        from twin.columns import COLUMNS
        from twin.contract import CONTRACT
        from twin.graph import build_graph
    except ImportError:    # no machine contract: only the blocks and signals of the graph
        found = graph_symbols(project_graph())
    else:
        graph = build_graph(machine)
        found = physical_symbols(CONTRACT, COLUMNS) + twin_symbols(CONTRACT, COLUMNS, graph) + graph_symbols(graph)
    unique = {}
    for symbol in found:
        unique.setdefault(symbol["ref"], symbol)
    listed = [s for s in unique.values() if file is None or file in s["files"]]
    return {"ok": True, "machine": machine, "symbols": listed}


def main():
    try:
        request = json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
        result = symbols(request.get("machine") or "mit", request.get("file") or None)
    except Exception as e:
        result = {"ok": False, "error": f"twin symbols: {type(e).__name__}: {e}"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
