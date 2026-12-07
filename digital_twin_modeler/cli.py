"""dtm: start a twin project and work on it.

    dtm new my-twin                  folder with the FrED twin as the starting point (your copy: edit it);
                                     needs the fred-twin package, else it starts from the minimal template
    dtm new my-twin --machine fred3  same, set up for another FrED ("mit", "v3", "fred3")
    dtm new my-twin --template minimal    three-block example instead (controller, heater, thermometer)
    dtm templates                    templates installed (digital_twin_modeler/scaffold.py)
    dtm check                        builds the graph and the dashboards of the project and prints the wiring
    dtm run                          runs the twin with twin.json and writes outputs/run.csv
    dtm run --set temperature_setpoint=95 --t-end 300
    dtm validate                     checks twin.json without importing the project
    dtm studio                       opens the project in the browser: graph, run and charts (digital_twin_modeler/studio.py)
    dtm shadow --host <ip>           runs the twin next to the real system (twin.json "shadow"; FrED: twin/shadow.py)
    dtm shadow --replay <session.csv>

    dtm save "what changed"          keeps the project as a new version (digital_twin_modeler/versions.py)
    dtm history                      saved versions, newest first
    dtm restore a1b2c3d              brings an older version back as a new one; the later ones stay

A project is a folder with twin.json (digital_twin_modeler/project.py) and its own git repository, started by dtm new.
"""
import argparse
import csv
import importlib
import inspect
import json
import os
import re
import subprocess
import sys

from digital_twin_modeler import __version__, versions
from digital_twin_modeler.graph import CompiledGraph, GraphError, TwinGraph
from digital_twin_modeler.project import PROJECT_FILE, ProjectError, suggestion, validate_config
from digital_twin_modeler.scaffold import available_templates, create_project

__all__ = ["main"]



def find_project(start=".") -> str:
    """Folder with twin.json: start or the nearest parent."""
    folder = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(folder, PROJECT_FILE)):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            raise ProjectError(f"no {PROJECT_FILE} here or in a parent folder: run it inside a project (dtm new <folder>)")
        folder = parent


def read_config(folder: str) -> tuple:
    """(config, warnings) of the folder's twin.json. Raises ProjectError listing every error in it."""
    try:
        with open(os.path.join(folder, PROJECT_FILE), encoding="utf-8") as fh:
            config = json.load(fh)
    except json.JSONDecodeError as e:
        raise ProjectError(f"{PROJECT_FILE} is not valid JSON: {e}") from e
    errors, warnings = validate_config(config)
    if errors:
        raise ProjectError(f"{PROJECT_FILE}: " + "\n     ".join(errors))
    return config, warnings


def forget_other_copies(folder: str) -> None:
    """Drops already imported packages that the project also has (e.g. an installed twin), so the project's are used."""
    for entry in os.listdir(folder):
        name = entry[:-3] if entry.endswith(".py") else entry
        loaded = sys.modules.get(name)
        if loaded is None or name == "digital_twin_modeler":
            continue
        origin = os.path.abspath(getattr(loaded, "__file__", None) or "")
        if not origin.startswith(folder + os.sep):
            for module in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
                del sys.modules[module]


def load_project(start=".", quiet=False) -> tuple:
    """(folder, config). The folder goes first on sys.path: the project's own twin package is the one imported."""
    folder = find_project(start)
    config, warnings = read_config(folder)
    if not quiet:
        for warning in warnings:
            print(f"dtm: warning: {PROJECT_FILE}: {warning}", file=sys.stderr)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    forget_other_copies(folder)
    return folder, config


def resolve(target: str):
    """"module:function" -> the function."""
    module, _, name = target.partition(":")
    if not module or not name:
        raise ProjectError(f'"{target}" must look like "twin.graph:build_graph"')
    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name and (module == e.name or module.startswith(e.name + ".")):
            raise ProjectError(f'"{target}": there is no module {e.name} in the project (looked from {sys.path[0]})') from e
        raise ProjectError(f'"{target}": {module} needs the module {e.name}, which is not installed') from e
    if not hasattr(loaded, name):
        public = [n for n in vars(loaded) if not n.startswith("_") and callable(getattr(loaded, n))]
        raise ProjectError(f"{module} has no {name}{suggestion(name, public)}")
    return getattr(loaded, name)


def accepted(function, options: dict) -> dict:
    """The options the function takes."""
    parameters = inspect.signature(function).parameters
    if any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
        return dict(options)
    return {k: v for k, v in options.items() if k in parameters}


def build_graph(config: dict) -> CompiledGraph:
    factory = resolve(config["graph"])
    graph = factory(**accepted(factory, config.get("args", {})))
    if isinstance(graph, TwinGraph):
        graph = graph.compile()
    if not isinstance(graph, CompiledGraph):
        raise ProjectError(f'{config["graph"]} must return a TwinGraph or a CompiledGraph, got {type(graph).__name__}')
    for name, spec in config.get("observers", {}).items():
        try:
            if "use" in spec:
                factory = resolve(spec["use"])
                graph.set_observer(name, factory(**spec.get("args", {})))
            else:
                graph.observe(name=name, **spec)
        except GraphError as e:
            raise ProjectError(f'twin.json "observers": "{name}": {e}') from e
        except TypeError as e:
            raise ProjectError(f'twin.json "observers": "{name}": {spec.get("use", "")} {e}') from e
    return graph


def build_dashboards(config: dict) -> dict:
    """{name: compiled spec} of the project's dashboards ({} when it declares none)."""
    if "dashboards" not in config:
        return {}
    factory = resolve(config["dashboards"])
    boards = factory(**accepted(factory, config.get("args", {})))
    if not isinstance(boards, dict):
        boards = {getattr(boards, "name", "dashboard"): boards}
    return {name: board.compile() for name, board in boards.items()}


def parse_value(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def parse_sets(pairs, flag="--set") -> dict:
    out = {}
    for pair in pairs or ():
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ProjectError(f"{flag} {pair}: expected name=value")
        out[key] = parse_value(value)
    return out


def table(columns) -> tuple:
    """(names, rows) from {column: list}, a list of dict rows, or a pandas DataFrame."""
    if hasattr(columns, "to_dict") and hasattr(columns, "columns"):
        columns = columns.to_dict(orient="list")
    if isinstance(columns, dict):
        names = list(columns)
        return names, list(zip(*(columns[name] for name in names)))
    rows = list(columns)
    names = list(dict.fromkeys(name for row in rows for name in row))
    return names, [[row.get(name, "") for name in names] for row in rows]


def step_graph(graph: CompiledGraph, run: dict) -> dict:
    """Steps the graph with constant inputs. Columns: t_s and every numeric signal."""
    dt, t_end = float(run.get("dt", 0.1)), float(run.get("t_end", 60.0))
    inputs = dict(run.get("inputs", {}))
    for name in inputs:
        if name not in graph.inputs:
            raise ProjectError(f"the graph has no input '{name}'{suggestion(name, graph.inputs)} "
                               f"(inputs: {', '.join(graph.inputs) or 'none'})")
    missing = [name for name in graph.inputs if name not in inputs and name != "t"]
    if missing:
        raise ProjectError(f'the graph needs the inputs {missing}: give them in "run": {{"inputs": ...}} or with --set')
    rows = []
    for k in range(int(round(t_end / dt))):
        t = k * dt
        signals = graph.step({**inputs, "t": t} if "t" in graph.inputs else inputs, dt)
        rows.append({"t_s": round(t, 9), **{name: value for name, value in signals.items()
                                            if name != "t" and isinstance(value, (int, float))}})
    names = list(dict.fromkeys(name for row in rows for name in row))
    return {name: [row.get(name, "") for row in rows] for name in names}


def write_csv(path: str, names, rows) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(names)
        writer.writerows(rows)


def command_new(options) -> int:
    target = os.path.abspath(options.folder)
    if os.path.exists(target) and (not os.path.isdir(target) or os.listdir(target)):
        raise ProjectError(f"{target} already exists and is not empty")
    name = options.name or os.path.basename(target)
    if not re.fullmatch(r"[\w .-]+", name):
        raise ProjectError(f"name {name!r}: letters, digits, spaces, '.', '-' and '_' only")
    templates = available_templates()
    chosen = parse_sets(options.option, flag="-o")
    if options.machine:
        chosen["machine"] = options.machine
    wanted = options.template or ("fred" if "fred" in templates else "minimal")
    if wanted not in templates:
        hint = " (the FrED twin is its own package: pip install fred-twin)" if wanted == "fred" else ""
        raise ProjectError(f"no template '{wanted}'{suggestion(wanted, templates)}{hint}; installed: {', '.join(templates)}")
    if not options.template and wanted == "minimal":
        print("the FrED twin is not installed (pip install fred-twin): starting from the minimal template")
    values = create_project(templates[wanted], target, name, chosen)
    shown = "".join(f", {key} {value}" for key, value in values.items() if key != "name")
    print(f"created {target} (template {wanted}{shown})")
    for entry in sorted(os.listdir(target)):
        print(f"  {entry}{'/' if os.path.isdir(os.path.join(target, entry)) else ''}")
    if options.no_git:
        pass
    elif not versions.available():
        print("\ngit is not installed: the project is not versioned (install git, then dtm save)")
    elif versions.owner(target):
        print(f"\ninside the git repository {versions.owner(target)}: no repository of its own was created")
    else:
        version = versions.start(target, f"Project created from template {wanted}")
        print(f"\nversion {version}: project created (dtm save keeps the next ones)")
    print(f"\nnext:\n  cd {options.folder}\n  dtm check\n  dtm run\n  dtm studio\n  dtm save \"what changed\"")
    return 0


def command_templates(options) -> int:
    for name, template in available_templates().items():
        print(f"{name:<10} {template.description}")
        for key, spec in template.options.items():
            choices = f" ({', '.join(map(str, spec['choices']))})" if spec.get("choices") else ""
            print(f"{'':<10}   -o {key}=...{choices}  default {spec.get('default')}  {spec.get('help', '')}")
    return 0


def command_check(options) -> int:
    folder, config = load_project(options.project)
    graph = build_graph(config)
    described = graph.describe()
    print(f"{config.get('name', os.path.basename(folder))}: graph {described['name']!r}")
    print(f"  inputs    {', '.join(described['inputs']) or '-'}")
    width = max(len(node["name"]) for node in described["nodes"])
    for node in described["nodes"]:
        print(f"  {node['name']:<{width}}  {node['type']}: {', '.join(node['inputs']) or '-'} -> {', '.join(node['outputs']) or '-'}")
    print(f"  feedback  {', '.join(described['feedback']) or '-'}")
    declared = config.get("observers", {})
    for observer in described["observers"]:
        print(f"  observer  {observer['name']} ({observer['type']}) <- {observer['output']}{observer_text(observer)}"
              f"{'  [twin.json]' if observer['name'] in declared else ''}")
    inputs = {name: 0.0 for name in graph.inputs}
    inputs.update({k: v for k, v in config.get("run", {}).get("inputs", {}).items() if k in inputs})
    graph.step(inputs, float(config.get("run", {}).get("dt", 0.1)))
    print(f"  step      ok ({len(graph.signals)} signals)")
    for name, spec in build_dashboards(config).items():
        charts = [chart["title"] for section in spec["sections"] for chart in section["charts"]]
        rows = [section["title"] for section in spec["sections"]]
        print(f"  dashboard {name}: " + (", ".join(charts) if charts else
                                         f"no charts yet (rows {', '.join(rows)}; add a Chart in the dashboards file)"))
    if "runner" in config:
        resolve(config["runner"])
        print(f"  runner    {config['runner']}")
    if "shadow" in config:
        resolve(config["shadow"])
        print(f"  shadow    {config['shadow']}")
    print("ok")
    return 0


def observer_text(observer: dict) -> str:
    """": corrects heater.T, learns heater.K2, needs heater_pwm" from Observer.describe()."""
    parts = [f"{key} {observer[key]}" for key in ("corrects", "learns", "needs") if observer.get(key)]
    return f": {', '.join(parts)}" if parts else ""


def checked(folder) -> str:
    """'' when dtm check passes on the project, else what it printed."""
    library = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [library, os.environ.get("PYTHONPATH", "")])))
    done = subprocess.run([sys.executable, "-m", "digital_twin_modeler", "check", "--project", folder],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return "" if done.returncode == 0 else (done.stderr or done.stdout).strip()


def command_save(options) -> int:
    folder = find_project(options.project)
    if not options.no_check:
        problem = checked(folder)
        if problem:
            raise ProjectError(f"the project does not pass dtm check, not saved (--no-check saves it anyway):\n{problem}")
    version = versions.save(folder, options.message)
    print(f"version {version}: {options.message}" if version else "nothing changed since the last version")
    return 0


def command_history(options) -> int:
    folder = find_project(options.project)
    entries = versions.history(folder, options.limit)
    pending = versions.changes(folder)
    if pending:
        print(f"         {len(pending)} file(s) changed since the last version (dtm save)")
    for entry in entries:
        print(f"{entry['id']:<8} {entry['date']}  {entry['message']}")
    return 0


def command_restore(options) -> int:
    folder = find_project(options.project)
    version = versions.restore(folder, options.version)
    print(f"version {version}: the project is back to {options.version} (the later versions stay in dtm history)"
          if version else f"the project already equals version {options.version}")
    return 0


def command_run(options) -> int:
    folder, config = load_project(options.project)
    run = dict(config.get("run", {}))
    sets = parse_sets(options.set)
    if options.t_end is not None:
        run["t_end"] = options.t_end
    if options.dt is not None:
        run["dt"] = options.dt
    if "runner" in config:
        runner = resolve(config["runner"])
        run.update(sets)
        parameters = inspect.signature(runner).parameters
        if not any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
            for name in run:
                if name not in parameters:
                    raise ProjectError(f"{config['runner']} takes no argument '{name}'{suggestion(name, parameters)}")
        names, rows = table(runner(**accepted(runner, config.get("args", {})), **run))
    else:
        run["inputs"] = {**run.get("inputs", {}), **sets}
        names, rows = table(step_graph(build_graph(config), run))
    path = os.path.abspath(options.out) if options.out else os.path.join(folder, "outputs", "run.csv")
    write_csv(path, names, rows)
    print(f"{len(rows)} rows, {len(names)} columns -> {path}")
    if rows:
        last = dict(zip(names, rows[-1]))
        shown = [name for name in names if isinstance(last[name], (int, float)) and not isinstance(last[name], bool)][:8]
        print("last row: " + "  ".join(f"{name}={last[name]:.4g}" for name in shown))
    return 0


def node_values(values) -> dict:
    return {k: v for k, v in (values or {}).items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)}


def describe_project(start=".") -> dict:
    """Everything dtm studio shows, JSON-ready. A graph or dashboards that fail to build are reported, not raised."""
    folder, config = load_project(start, quiet=True)
    out = {"ok": True, "name": config.get("name", os.path.basename(folder)), "folder": folder, "config": config,
           "warnings": validate_config(config)[1],
           "graph": None, "graph_error": "", "dashboards": {}, "dashboards_error": ""}
    try:
        graph = build_graph(config)
        described = graph.describe()
        for node in described["nodes"]:
            instance = graph.nodes[node["name"]]
            node["params"] = node_values(getattr(instance, "params", None))
            node["state"] = node_values(getattr(instance, "state", None))
        for observer in described["observers"]:
            observer["node"] = graph.producer.get(observer["output"], "")
            observer["declared"] = observer["name"] in config.get("observers", {})
        out["graph"] = described
    except Exception as e:
        out["graph_error"] = f"{type(e).__name__}: {e}"
    try:
        out["dashboards"] = build_dashboards(config)
    except Exception as e:
        out["dashboards_error"] = f"{type(e).__name__}: {e}"
    return out


def command_describe(options) -> int:
    from digital_twin_modeler.studio import MARK
    print(MARK + json.dumps(describe_project(options.project)))
    return 0


def command_validate(options) -> int:
    folder = find_project(options.project)
    _, warnings = read_config(folder)
    for warning in warnings:
        print(f"warning: {warning}")
    print(f"{os.path.join(folder, PROJECT_FILE)} ok" + (f" ({len(warnings)} warning{'s' if len(warnings) > 1 else ''})" if warnings else ""))
    return 0


def command_shadow(options) -> int:
    """Runs the project's shadow entry (twin.json "shadow") with the remaining arguments, in this process."""
    _, config = load_project(options.project)
    if "shadow" not in config:
        raise ProjectError('twin.json declares no "shadow": the function that runs the twin next to the real system, '
                           'e.g. "shadow": "twin.shadow:main" (the FrED template has one)')
    shadow = resolve(config["shadow"])
    result = shadow(list(options.arguments))
    return int(result or 0)


def command_studio(options) -> int:
    from digital_twin_modeler.studio import serve
    folder, _ = load_project(options.project)
    return serve(folder, port=options.port, browser=not options.no_browser, strict=options.strict_port)


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(prog="dtm", description="Digital Twin Modeler: start a twin project and work on it.")
    main_parser.add_argument("--version", action="version", version=f"digital-twin-modeler {__version__}")
    commands = main_parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="create a project folder to build your twin on")
    new.add_argument("folder")
    new.add_argument("--template", help="see dtm templates (default: fred when the fred-twin package is installed)")
    new.add_argument("-o", "--option", action="append", metavar="NAME=VALUE", help="option of the template")
    new.add_argument("--machine", help="same as -o machine=... (fred template: mit, v3, fred3)")
    new.add_argument("--name", help="project name (default: the folder name)")
    new.add_argument("--no-git", action="store_true", help="do not start the versions (git repository) of the project")
    new.set_defaults(handler=command_new)

    save = commands.add_parser("save", help="keep the project as it is now as a new version")
    save.add_argument("message", help="what changed, in a few words")
    save.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    save.add_argument("--no-check", action="store_true", help="save even if dtm check fails")
    save.set_defaults(handler=command_save)

    history = commands.add_parser("history", help="list the saved versions, newest first")
    history.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    history.add_argument("-n", "--limit", type=int, help="only the last N versions")
    history.set_defaults(handler=command_history)

    restore = commands.add_parser("restore", help="bring an older version back as a new version (nothing is deleted)")
    restore.add_argument("version", help="id shown by dtm history")
    restore.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    restore.set_defaults(handler=command_restore)

    templates = commands.add_parser("templates", help="list the project templates dtm new can start from")
    templates.set_defaults(handler=command_templates)

    check = commands.add_parser("check", help="build the graph and the dashboards and print the wiring")
    check.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    check.set_defaults(handler=command_check)

    run = commands.add_parser("run", help="run the twin and write outputs/run.csv")
    run.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    run.add_argument("--set", action="append", metavar="NAME=VALUE", help="override a run argument or a graph input")
    run.add_argument("--t-end", type=float, help="run length [s]")
    run.add_argument("--dt", type=float, help="step [s]")
    run.add_argument("--out", help="CSV path (default: outputs/run.csv in the project)")
    run.set_defaults(handler=command_run)

    validate = commands.add_parser("validate", help="check twin.json without importing the project")
    validate.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    validate.set_defaults(handler=command_validate)

    describe = commands.add_parser("describe", help="print the graph and the dashboards of the project as JSON")
    describe.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    describe.set_defaults(handler=command_describe)

    studio = commands.add_parser("studio", help="open the project in the browser: graph, run and charts")
    studio.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    studio.add_argument("--port", type=int, default=8123, help="first port to try (default 8123)")
    studio.add_argument("--strict-port", action="store_true", help="fail if the port is taken instead of trying the next")
    studio.add_argument("--no-browser", action="store_true", help="do not open the browser")
    studio.set_defaults(handler=command_studio)

    shadow = commands.add_parser("shadow", add_help=False,
                                 help="run the twin next to the real system (arguments go to the project's shadow, -h lists them)")
    shadow.add_argument("--project", default=".", help="project folder (default: here or a parent)")
    shadow.add_argument("arguments", nargs=argparse.REMAINDER)
    shadow.set_defaults(handler=command_shadow, passthrough=True)
    return main_parser


def main(argv=None) -> int:
    main_parser = parser()
    try:
        options, extra = main_parser.parse_known_args(argv)
        if extra and not getattr(options, "passthrough", False):
            main_parser.error(f"unrecognized arguments: {' '.join(extra)}")
    except SystemExit as e:        # --help, --version, a wrong command or option
        return e.code if isinstance(e.code, int) else 1
    if extra:
        options.arguments = extra + list(options.arguments)
    try:
        return options.handler(options)
    except ProjectError as e:
        print(f"dtm: {e}", file=sys.stderr)
        return 1
    except SystemExit as e:        # argparse of a project's own command (dtm shadow -h, a wrong option)
        return e.code if isinstance(e.code, int) else 1
    except Exception as e:
        print(f"dtm {options.command}: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
