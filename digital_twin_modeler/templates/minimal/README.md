# {{name}}

A digital twin built on `digital_twin_modeler`.

```
twin.json            what the tools load: the graph, the dashboards and the default run
twin/
  graph.py           build_graph(): the architecture (inputs, nodes, feedback, observers)
  blocks.py          one class per physical part: signals in, signals out, parameters
  charts.py          build_dashboards(): the charts, declared in code
tests/test_twin.py   python -m pytest
outputs/             runs written by dtm run
```

```
dtm check            builds the graph, steps it, compiles the dashboards and lists what is wired to what
dtm run              runs the twin with the inputs of twin.json and writes outputs/run.csv
dtm run --set setpoint=80 --t-end 600
dtm studio           opens the graph, a run and the charts in the browser
```

The example is a heated chamber (PI controller, heater, thermometer). To make it yours: write your blocks in
`twin/blocks.py`, wire them in `twin/graph.py`, declare what you want to see in `twin/charts.py`. Parameter values in
the example are placeholders: measure them on your system.

To keep the twin on the real system, call `graph.correct({"measured_temperature": value}, dt, t)` with every real
sample: the observer declared in `twin/graph.py` (`graph.observe(...)`) corrects the heater temperature and learns its gain.
