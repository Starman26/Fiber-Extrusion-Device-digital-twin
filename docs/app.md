# The app

The Digital Twin Modeler desktop app (`apps/gui`, Electron + React, Python backend scripts in `apps/scripts`). Back to the [README](../README.md).

`npm run dev` (from `apps/gui`) opens the Digital Twin Modeler. `npm run dist` builds the Windows installer
(`apps/gui/release/DigitalTwinModeler-Setup.exe`: the vite build, a bundled Python 3.12 with the twin backend, a
smoke test of the local server, then electron-builder); the workflow `app-installer.yml` does the same on a tag
`app-v<version>` and attaches the installer to the GitHub release.

- **App**: playback of a session CSV recorded on the device (`data_retrieval.py`): temperature heatmap and charts,
  actuator and extrusion analysis, diameter gauge with on-target / anomaly / step filters, and correlation analysis.
  Sessions can be saved to and opened from Supabase (`apps/gui/.env.example` lists the variables).
- **Digital Twin**: runs the twin live (`apps/scripts/live_twin.py`) while you change setpoints, loop modes, PWM,
  fan and extrusion, like operating the real GUI. Set `PYTHON` to pick the interpreter.
- **Teleop**: placeholder.

**Opening a project in the app.** Settings → Project takes the folder of a project made by `dtm new` (fred template).
From then on every view of the app (charts, Modelation map, code editors, runs of the twin, versions) uses the
`twin/` of that folder instead of the one of this repository, and a saved version is a commit of the whole project
folder (the first one starts its repository). The choice is kept in `~/.digital-twin-modeler/app.json`; the
`DTM_PROJECT` environment variable overrides it, and "Use the app's own twin" goes back to this repository. Runs stay
in the app's `outputs/`; code editor backups go to the project's `outputs/`, which git ignores
(`apps/scripts/twin_project.py`, `/api/project`). A project of another template (`dtm new --template minimal`)
gets the Modelation block diagram from its `twin.json` graph and the `@` names of its blocks and signals; the loop
overview and the variable map describe the FrED twin (`sync.py`, `model_definition.py`, faults) and are not shown
for it. The Digital Twin panel and its charts still expect the FrED twin.

## The fault list

"Send failure" in the Digital Twin panel, the fault scenarios of the AI experiment form and the agent workflows read
one list: the Supabase table `faults` when the app's project has it (`supabase/faults.sql` creates and seeds it), else
`twin/faults/catalog.py`. Editing the table in the Supabase dashboard is how you add or remove faults; the app
fetches it on each panel load (`GET /api/faults`) and passes it to the twin processes it starts. See
[Faults and agent workflows](workflows.md).

The AI view has a Workflows tab: a canvas where agent workflows are drawn, edited, run on the FrED and scored. See
[Faults and agent workflows](workflows.md#in-the-app).
