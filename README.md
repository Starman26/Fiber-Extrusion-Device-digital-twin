# FrED Digital Twin · Digital Twin Modeler

A digital twin of **FrED (Fiber Extrusion Device, MIT / Tecnológico de Monterrey)**, built for the **NERVE** project,
and the small library it runs on. The twin simulates the machine from its subsystem models, injects parameterized
faults, follows the real machine row by row through its observers, and generates run-to-failure data in the spirit
of Saxena et al. (2008).

Everything a copy of this repository needs is inside it: the library and the `dtm` command, the FrED twin and its
`dtm new` template, the desktop app, the machine side that runs on the Raspberry Pi (with a fake hardware mode),
the ESP32 firmware, two example sessions and the tests.

```
digital_twin_modeler/   the library: Block, TwinGraph, observers, Dashboard; dtm new / check / run / studio / shadow / validate
twin/                   the FrED twin (fred-twin package): graph.py, model, control loops, observers, charts, contract, shadow
apps/gui/               the Digital Twin Modeler app (Electron + React); apps/scripts/ its Python backend
apps/fred3/             the FrED 3.0 GUI with the twin built in (Raspberry Pi), firmware/, tools/, Debian packaging
apps/device/            logger of the older MIT FrED
examples/sessions/      two session CSVs to replay and open in the app
validation/             the test suite (pytest), recorded experiments, MATLAB identification scripts
docs/                   the documentation, by topic
```

## Install

On a new computer you need [Git](https://git-scm.com), [Python](https://www.python.org/downloads/) 3.10 to 3.13 (tick
"Add python.exe to PATH") and [Node](https://nodejs.org) 22 LTS (20.19 or newer works). Then, in PowerShell:

```powershell
git clone https://github.com/Starman26/Fiber-Extrusion-Device-digital-twin.git
cd Fiber-Extrusion-Device-digital-twin
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
npm install
npm run dev
```

`npm install` also installs the app's packages (`apps/gui`), and `npm run dev` opens the Digital Twin Modeler using the
`.venv` above. If PowerShell says running scripts is disabled, type `npm.cmd` instead of `npm`. On Linux or macOS the
Python commands use `.venv/bin/python`.

Saved experiments, the editable fault list and workflow results need Supabase: copy `apps/gui/.env.example` to
`apps/gui/.env.local` and fill the project URL and publishable key. Without it the app runs on local files only.
Or connect a project from Settings → Project Settings → Database: the app reloads with that project's past sessions,
fault table and name. Run `supabase/faults.sql` and `supabase/project.sql` once in its SQL editor; the name comes from
the one row of the `project` table (renaming in Settings writes it there).
Model API keys are entered in the app's AI view and stay on that computer.

Without the repository, `pip install digital-twin-modeler fred-twin` gives the library, `dtm` and the FrED twin
with its template (PyPI; `pip install . ./twin` installs the same from this checkout). The app's Windows installer is
`DigitalTwinModeler-Setup.exe` on the releases page. The machine side has its own `apps/fred3/requirements.txt`
(PySide6; Python 3.12 or 3.13); its images are stored with Git LFS (`git lfs pull`).

## Quickstart

**A twin project of your own.** `dtm new` copies the FrED twin into a folder that is yours to edit, with the
skeleton of its dashboards and a test; `dtm check` says what is wired to what:

```powershell
dtm new my-fred --machine fred3
cd my-fred; dtm check; dtm run --t-end 600; dtm studio
```

**Replay a recorded session with the shadow twin.** The free twin runs on the session's inputs, the synced one is
corrected by its sensors:

```powershell
python -m twin.shadow --replay examples/sessions/mit_ig_20261022.csv --speed 10 --no-stdin --save outputs/shadow.csv
```

**The app.** `npm run dev` in `apps/gui` opens the Digital Twin Modeler: open a session CSV in the App tab
(`examples/sessions`), run the twin live in the Digital Twin tab, edit the model and the charts in the code editors.

**The whole loop on one PC, machine simulated.** The FrED 3.0 GUI runs with fake hardware and the twin follows it:

```powershell
cd apps\fred3; python -m venv .venv; .venv\Scripts\pip install -r requirements.txt; .venv\Scripts\python main.py --fake
```

then, in another terminal at the repository root, `python -m twin.shadow --host 127.0.0.1` or Connect to
127.0.0.1 in the app's Digital Twin tab.

## Documentation

- [The library and `dtm`](docs/library.md): blocks, graphs, `graph.observe`, projects, `twin.json`, the public API, `dtm studio`, versions.
- [Charts and the code editors](docs/charts.md): `Dashboard`, `Chart`, `Trace`; the `@` references and preset blocks of the editors.
- [Machine side and the live twin](docs/machine.md): `apps/fred3`, the firmware, the Debian package, the shadow twin, the machine contract.
- [The app](docs/app.md): the three tabs and opening a project in it.
- [Faults and agent workflows](docs/workflows.md): the editable fault table in Supabase, the workflow JSON and its runner.
- [Model status, identification and references](docs/validation.md): what is level 1 and level 0, the MATLAB reference model, the fits.
- [Example sessions](examples/sessions/README.md).

## Tests

```powershell
.\.venv\Scripts\python -m pytest -q
```

`validation/` holds the suite (library, FrED twin, machine contract, example sessions, the FrED 3.0 checks that
need no Qt). The app's unit tests run with `node --test src/*.test.js` in `apps/gui`. The GitHub workflow
`tests.yml` runs both on every push. Releases are tags: `v<version>` publishes the library to PyPI and
`fred-twin-v<version>` the FrED twin (`pypi.yml`, trusted publishing), `app-v<version>` builds the Windows installer
(`app-installer.yml`) and `fred3-v<version>` the Raspberry Pi package (`fred3-deb.yml`).

## License

MIT (`LICENSE`), except the FrED 3.0 GUI source redistributed in `apps/fred3`, which belongs to the FrED team: see
the note at the end of `LICENSE`.
