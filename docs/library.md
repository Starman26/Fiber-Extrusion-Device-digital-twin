# The library and `dtm`

`digital_twin_modeler` is the library (nothing FrED-specific) and `dtm` its command; `twin/` is the FrED twin built on it. Back to the [README](../README.md).

The repository holds a small library and the FrED twin built on it, organized like a LangGraph project: one
`graph.py` declares the architecture and imports its parts from the other folders.

```
digital_twin_modeler/        library, nothing FrED-specific
  block.py                   Block: INPUTS, OUTPUTS, params, health, state, step(u, dt)
  expression_block.py        ExpressionBlock: a Block defined by data (MathJSON equations)
  graph.py                   TwinGraph -> compile() -> CompiledGraph.step() / .correct()
  observers/                 Observer, LuenbergerObserver (A, B, C, poles), ParameterObserver (state + parameter of a block)
  charts.py                  Dashboard, Chart, Trace -> compile(): the charts of a panel as a JSON spec
  cli.py, project.py         dtm new / check / run / validate; twin.json and its validation
  scaffold.py, templates/    project templates of dtm new: the minimal one, and the entry point other packages use
  studio.py, studio_app/     dtm studio: local page with the graph, a run and the charts of a project
twin/                        the FrED twin
  graph.py                   build_graph(machine): nodes, feedback signals and observers of the FrED
  charts/                    dashboards of the app, one file per panel: twin_panel.py (Digital Twin), app_panel.py (App)
  components/, physics/      plant blocks (hand-coded) and their equations; model_definition.py is the editable version
  control/                   loops of each machine, machine profiles, controller nodes
  observers/                 DiameterObserver (spinline), heater and motor Luenberger observers
  faults/, health/           fault injection, health index
  pipeline/twin.py           FrEDTwin: runs the graph with run inputs, schedule, faults and health
  run.py, columns.py         run(): the default run (dtm run), under the column names of the device logs
  pyproject.toml             the fred-twin package; scaffold.py, template/: its dtm new template
  contract.json, contract.py the machine contract: columns of a session the twin reads and writes (both sides agree here)
  sync.py                    ShadowTwin: free and synced twins following the real machine, row by row
  shadow.py                  dtm shadow: the shadow twin on a live FrED (TCP) or a recorded session; JSON lines out
```

```python
from digital_twin_modeler import TwinGraph

graph = TwinGraph("FrED (mit)")
graph.add_input("t", "feed_rpm", "fan_pwm")
graph.add_node("controller", make_controller("mit"))
graph.add_node("heater", Heater())
graph.add_node("thermistor", Thermistor())
...
graph.add_feedback("measured_temperature")          # read by the controller one step late
graph.observe("measured_temperature", corrects="heater.T", learns="K2", poles=(-0.2, -0.005), needs="heater_pwm")
twin = graph.compile()                              # checks the wiring, infers the edges from the signal names
signals = twin.step({"t": 0.0, "feed_rpm": 0.2, "fan_pwm": 30.0}, dt=0.01)
twin.correct({"measured_temperature": 91.3}, dt=0.1, t=0.1)     # a real measurement corrects T and K2
```

Nodes run in the order they are added; an output feeds every later node that lists it as an input. `twin/graph.py`
is that code for the whole machine.

`graph.observe(output, corrects="block.state", learns="param", poles=(fast, slow))` is a `ParameterObserver` in one
line: the real measurement of `output` corrects that state and learns that parameter of the same block (`learns` may
name another block's parameter as `"block.param"`; a wrong block, state, parameter or signal is a `GraphError` that
says which). `name=` gives the observer another name (the default is the block), `needs=` names the actuator signal
the real machine must be driving for the parameter to learn (the shadow twin holds the observer while that duty is not
followed) and the other keywords (`bounds`, `min_sensitivity`, `settle_s`, `valid`, `filter_s`) are the
`ParameterObserver` options. `graph.add_observer(name, observer)` still attaches any `Observer` you build yourself.
The same declaration can live in `twin.json` instead of code:

```json
"observers": {
  "heater": {"output": "measured_temperature", "corrects": "heater.T", "learns": "K2",
             "poles": [-0.2, -0.005], "needs": "heater_pwm", "bounds": [0.5, 2.0]},
  "motor":  {"use": "twin.observers:motor_observer", "args": {"poles": [-4.0, -0.05]}}
}
```

`dtm` adds each one to the graph of `build_graph()` after it is built (an observer with the same name replaces the one
declared in code), so a project can tune the poles or try an observer without touching `twin/graph.py`. `"use"` names a
factory (`module:function`) called with `"args"`. `dtm validate` checks the shape without importing the project
(two negative poles, `corrects` as `block.state`, unknown keys with the closest valid name) and `dtm check` lists every
observer with what it corrects, learns and needs, marking the ones from `twin.json`.

## Starting a project (`dtm`)

The repository holds two installable packages: `digital-twin-modeler` (the library and the `dtm` command;
`pyproject.toml`, depends only on numpy) and `fred-twin` (the FrED twin, import name `twin`; `twin/pyproject.toml`,
depends on the library and pandas).

```
pip install digital-twin-modeler fred-twin     from PyPI: the library, dtm and the FrED twin with its template
pip install . ./twin                           the same from this checkout
```

`dtm new` creates a folder with a copy of the FrED twin to build on (without `fred-twin` installed it starts from the
minimal template and says so):

```
dtm new my-fred --machine fred3      twin.json, twin/ (the FrED twin, yours to edit), tests/, README.md
cd my-fred
dtm check                            builds the graph and the dashboards, prints what is wired to what
dtm run --set temperature_setpoint=95 --t-end 600      writes outputs/run.csv
dtm studio                           opens the project in the browser (http://127.0.0.1:8123)
dtm shadow --host <pi-ip>            runs the twin next to the real FrED; --replay session.csv on a recorded one
dtm validate                         checks twin.json without importing the project
python -m pytest
```

The project's dashboards (`twin/charts/twin_panel.py`, `app_panel.py`) start as skeletons: the views (Twin, Physical
Device, Compare) and the rows of each panel, with no charts. The charts of this repository are the FrED project's own
and stay here; a project adds its charts in those files or from the app with **Charts code** (the panels show the
empty rows with that hint, `dtm studio` says so too and draws every signal meanwhile).

`twin.json` names what the tools load (`"graph": "twin.graph:build_graph"`, `"dashboards"`, `"runner"`, `"shadow"`,
the machine in `"args"`, extra `"observers"`). `dtm shadow` passes its arguments to the project's `"shadow"` function (`twin.shadow:main`
in the FrED template; `dtm shadow -h` lists them), so the library stays generic and the machine link lives in the twin
package. Inside a project the folder's own `twin/` is the one imported, not the installed copy.
`dtm new my-rig --template minimal` gives a three-block example (controller, heater, thermometer) for a system that
is not a FrED. `dtm templates` lists what is installed. Templates are pluggable (`digital_twin_modeler/scaffold.py`):
a package registers a `Template` under the entry point group `digital_twin_modeler.templates`, as `fred-twin` does in
`twin/scaffold.py` with the files of `twin/template/`; template options are set with `-o name=value` (`--machine` is
short for `-o machine=`). Tests: `validation/test_cli.py`.

`twin.json` is checked every time it is loaded (`digital_twin_modeler/project.py`): every error is listed at once, an
unknown key is a warning with the closest valid name, and a wrong function, module, graph input or signal name says
which one was meant (`twin.graph has no build_grph; did you mean 'build_graph'?`).

**Public API.** The names in `digital_twin_modeler.__all__` (Block, ExpressionBlock, TwinGraph, CompiledGraph,
GraphError, Observer, LuenbergerObserver, ParameterObserver, acker, is_observable, observability_matrix, Dashboard,
Chart, Trace, ChartError, ExpressionError, ProjectError, validate_config), the `dtm` commands and the keys of
`twin.json` are what a project can rely on. Anything else (functions of `cli.py` and `studio.py`, names starting with
`_`, the JSON of `dtm describe`) can change in any version. While the version is 0.x a public name may change in a
minor version; it keeps working with a `DeprecationWarning` for one minor version first. The version is
`digital_twin_modeler.__version__` (0.3.0), read by `pyproject.toml`; `validation/test_cli.py` fails if the list of
public names changes.

`dtm studio` shows the graph of the project (click a node: what it reads, what it produces, its parameters and
observers; dashed edges are feedback read one step late), runs the twin with the arguments of `twin.json` edited in
the page, and draws the project's dashboards from the run. It loads the project in a new Python process on every
request, so after editing `twin/graph.py` or the charts press **Reload**; a file that fails to import is shown as the
error instead of the graph. The server is plain Python (`http.server`), answers only on 127.0.0.1 and needs no Node.
It draws charts with a copy of `apps/gui/src/chartSpec.js` (`studio_app/chartSpec.js`, kept equal by a test). It does
not edit code and does not connect to a real FrED: that is still the Electron app (`apps/gui`).

### Versions of a project

`dtm new` starts a git repository in the project folder and saves the first version. After that:

```
dtm save "feed slip term in the spinline"   every change since the last version becomes a new one (runs dtm check first)
dtm history                                 saved versions, newest first, and how many files changed since the last one
dtm restore a1b2c3d                         brings that version back as a new version
```

`dtm restore` never deletes: the files of the older version are saved again on top, so the versions after it stay in
`dtm history` and can be restored too. It refuses to run with unsaved changes. `dtm save --no-check` keeps work in
progress that does not pass `dtm check`. Without git installed the project is created unversioned; inside another git
repository it gets no repository of its own (`dtm new --no-git` skips it on purpose). The repository is a normal one:
add a remote and push it to keep a copy elsewhere (`digital_twin_modeler/versions.py`).

In the app, the version pill of the Digital Twin bar (v0.3) lists the model versions (`twin/versions.json`,
registered automatically by `twin/versioning.py`) and, under them, the saved versions of the code: **Save version**
commits `twin/` only (model, charts and the registry; nothing else of the repository is staged), with the model
version in the message, and **Restore** brings the `twin/` of an older commit back as a new commit. A restored model
registers as a new model version instead of reusing an old number. Restore is off while `twin/` has unsaved changes
(`apps/scripts/twin_versions.py`, `/api/twin/versions`).

**Opening a project in the app.** Settings → Project takes the folder of a project made by `dtm new` (fred template).
From then on every view of the app (charts, Modelation map, code editors, runs of the twin, versions) uses the
`twin/` of that folder instead of the one of this repository, and a saved version is a commit of the whole project
folder (the first one starts its repository). The choice is kept in `~/.digital-twin-modeler/app.json`; the
`DTM_PROJECT` environment variable overrides it, and "Use the app's own twin" goes back to this repository. Runs stay
in the app's `outputs/`; code editor backups go to the project's `outputs/`, which git ignores
(`apps/scripts/twin_project.py`, `/api/project`).
