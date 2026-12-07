# {{name}}

Digital twin of the FrED (fiber extrusion device), machine `{{machine}}`, built on `digital_twin_modeler`.
Everything under `twin/` is your copy: edit it, add blocks, change the charts.

```
twin.json                 what the tools load: graph, dashboards, default run, machine, extra observers
twin/
  graph.py                build_graph(): the architecture (inputs, nodes, feedback, observers). Start here.
  model_definition.py     editable physics: equations and parameters of each block, with unit and source
  components/             hand-coded version of each block (physics="handcoded")
  control/                loops of each machine (mit, v3, fred3) and machines.py (setpoints, sensor timing)
  observers/              how real measurements correct the twin: heater (T, K2), motor (rpm, K), diameter
  charts/                 twin_panel.py, app_panel.py: the dashboards, declared in code. They start as skeletons: the
                          views (Twin, Physical Device, Compare) and the rows of each panel, with no charts. Add yours
                          there, or from the app with "Charts code": type @ for the columns of the machine
                          (@physical.x), of the twin (@twin.x, @sync.x) or of the open session (@session.x), and
                          Insert for a preset chart (heat, 1 vs 1, compare) whose variables are already filled in.
  contract.json           the machine contract: which columns of a session are the run inputs, the real measurements
                          and the real duties, and the names the twin writes next to them (twin/contract.py reads it)
  shadow.py               the twin next to the real machine: dtm shadow
  run.py                  run(): what dtm run executes
  columns.py              names of the run columns (the same as the device logs)
  pipeline/twin.py        FrEDTwin: the graph plus schedule, faults and health
  faults/, health/        fault catalog and health index
  sync.py                 the twin following a real FrED sample by sample
tests/test_twin.py        python -m pytest
outputs/                  runs written by dtm run
```

```
dtm check                                    builds the graph and the dashboards and prints what is wired to what
dtm run                                      runs the twin and writes outputs/run.csv
dtm run --set temperature_setpoint=95 --set rpm_setpoint=40 --t-end 600
dtm studio                                   opens the graph, a run and the charts in the browser
dtm shadow --host <pi-ip>                    runs the twin next to the FrED (twin_link.py on its Raspberry Pi, port 5555)
dtm shadow --replay session.csv --speed 10   the same on a recorded session; --save outputs/shadow.csv keeps the rows
dtm shadow -h                                every option (which diameter to follow, observers, follow, ...)
```

The machine side (the FrED 3.0 GUI with the twin link, its firmware and its Debian package) is `apps/fred3` of the
Digital Twin Modeler repository; `python main.py --fake` there simulates the machine on any PC.

`dtm shadow` prints one JSON object per device row with the device columns and the twin's next to them (`<column>_twin`
the free twin, `<column>_sync` the twin corrected by the real sensors, `heater_K2_sync`, `motor_K_sync` the learned
gains). It is what the Digital Twin panel of the app draws when it connects to a FrED. The columns it reads are
named in `twin/contract.json`: a machine that logs other names edits that file, not the twin.

From Python:

```python
from twin import FrEDTwin
from twin.graph import build_graph

df = FrEDTwin(machine="{{machine}}", t_end=300.0, fail_hold=float("inf")).run()

graph = build_graph("{{machine}}")
signals = graph.step({"t": 0.0, "feed_rpm": 0.2, "fan_pwm": 30.0}, dt=0.01)
graph.correct({"measured_temperature": 91.4}, dt=0.1, t=0.1)      # a real sample corrects the twin
```

Building on it:

- A new part of the machine: a `Block` (or an entry in `twin/model_definition.py`), then one `graph.add_node(...)`
  line in `twin/graph.py`. Signals connect by name.
- A parameter that should follow the real machine: one `graph.observe("measured_x", corrects="block.state",
  learns="param", poles=(fast, slow), needs="actuator_pwm")` line in `twin/graph.py` (the heater and motor are declared
  this way, with their options in `twin/observers/plant.py`), or the same entry under `"observers"` in `twin.json` to
  try it without editing code. `dtm check` lists what each observer corrects, learns and needs.
- A new chart: a `Chart` with its `Trace`s in `twin/charts/twin_panel.py` (Digital Twin panel) or
  `twin/charts/app_panel.py` (a saved session). Both files start with the rows and no charts; their docstrings show one.
- Other column names in the session CSV: `twin/contract.json`.
- Another machine: a profile in `twin/control/machines.py` and its loops in `twin/control/`.

Parameter values are the ones identified on the FrEDs of the original project (source noted next to each value in
`twin/model_definition.py`); the ones marked "assumed" or "estimated" must be measured on your machine. A FrED 3.0
plant fitted on your own device is read from `validation/data/fred3_plant.json` (or the path in `FRED3_PLANT_FILE`).
