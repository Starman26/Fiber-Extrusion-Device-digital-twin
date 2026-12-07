# Charts and the code editors

Dashboards are declared in Python, one file per panel of the app; the app's code editors offer the twin's names after an `@` and preset blocks. Back to the [README](../README.md).

The charts of the app are declared the same way, in `twin/charts/`, one file per panel: `twin_panel.py` (Digital Twin
panel) and `app_panel.py` (App panel: a saved session and its Failure Reaction); colours in `palette.py`.

```python
from digital_twin_modeler import Chart, Dashboard, Trace

dashboard.add_section("Observers")
dashboard.add_chart(Chart("Heater gain", "-", traces=[
    Trace("K2 synced", "heater_K2_sync", "#1f5fbf", views=("twin", "compare")),
]))
```

A `Trace` reads one column of the run rows (or the first of several aliases) and says in which views it is shown;
options: `axis="right"`, `style="dashed" | "points"`, `above=` (lower values are gaps), `alone=` (views when the twin
runs with no machine), `hold=` (gaps repeat the last value), `merge=` (first alias with a value, row by row),
`smooth=` (moving mean, seconds), `only_with=` / `unless=` (drawn only with / without another column), `role=`
("physical" and "twin" are what the reaction table compares). `dashboard.compile()` checks it and returns the JSON the panel draws
(`apps/scripts/twin_charts.py`, `GET /api/twin/charts`). In the app, **Charts code** in each panel opens
that panel's file; saving tests it on a copy first, keeps the previous version in `outputs/code_backups` and redraws the
panel. After editing a file by hand run `python apps/scripts/twin_charts.py --write-default` (the copy bundled with
the app, checked by `validation/test_charts.py`).

In every code editor (Modelling code, both Charts code) typing `@` opens the names of this twin: `@physical.<signal>`
is the machine's column for that signal (`twin/contract.json`), `@twin.<signal>` the free twin's column next to the
machine (`<column>_twin`) or the column of a run alone, `@sync.<signal>` the synced twin's (`<column>_sync`, learned
parameters, innovations) and, in the App panel, `@session.<column>` the columns of the open file; in `twin/graph.py`
`@twin.<block>`, `@twin.<block>.<state or param>` and `@signal.<name>` are the blocks, their states and parameters and
the signals of the graph. Choosing one inserts the Python literal (`"temperature_filtered_C"`, `("target_temperature_C",
"temperature_setpoint")`, `"heater.T"`), so the file stays plain Python. **Insert ▾** adds a preset block at the cursor
(heat chart, 1 vs 1, compare chart, reaction chart, empty chart; observe a parameter and feedback signal in the graph)
with its variables already resolved for this twin; a variable the twin does not have stays as a dotted `@reference`
to pick, and the file cannot be saved until none is left. The list comes from `apps/scripts/twin_symbols.py`
(`GET /api/twin/symbols?file=`), the blocks and the `@` logic are `apps/gui/src/codeRefs.js`; tests in
`validation/test_twin_symbols.py` (every block resolves on the FrED and compiles) and `apps/gui/src/codeRefs.test.js`.
