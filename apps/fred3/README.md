# FrED 3.0 GUI with teleop, digital twin and fault injection built in

This folder is the FrED 3.0 GUI source (`EduFrED_V3.0_GUI`, received 2026-11-16) with everything `fred3-device-mod`
did from outside now inside the program: session recorder, twin link on port 5555, remote setpoints, physical fault
injection, phase labels, IG-028, our camera width model and the fake hardware. No bytecode extraction, no patches at
start-up: the GUI is started the normal way (`python main.py`, or the PyInstaller executable).

It is the machine side of the Digital Twin Modeler repository (`apps/fred3`): `firmware/` is the ESP32 firmware
with the fix that reports the PID duties, `tools/` the offline camera tools (`calibrate_camera.py`,
`inspect_frame.py`, `compare_camera_ig.py`), `update_pi.sh` (the Pi's update from GitHub) and `fred.sh` (the Pi's
`fred` command), `orion-plugin/` the
ORION Bridge plugin `orion-bridge-fred3` that puts this machine on ORION (its own README, in Spanish),
`packaging/build_deb.sh` builds the Debian package and `.github/workflows/fred3-deb.yml` attaches it to a release. The twin that reads this machine is `twin/` at the root
of the repository (`python -m twin.shadow --host <pi-ip>`, or Connect in the app's Digital Twin tab); the columns
both sides share are `twin/contract.json`, checked against `python/twin/recorder.py` by
`validation/test_fred3_device.py`, which also runs the checks below that need no Qt.

The ESP32 firmware is not touched. With the stock firmware the STATUS duties are only valid in open loop, so in closed
loop `python/twin/duty.py` replays the firmware temperature PID on the Pi and fills the **heater** duty (GUI, CSV, twin
link; within about one PWM count, event row `duty_source heater estimate`). The **spooler** closed-loop duty cannot be
replayed from a 100 ms STATUS (10 ms loop): it still needs the 4-line firmware fix of `firmware/`
(`firmware/README.md`), which is also the exact fix for the heater; once flashed the reported values are used
automatically.

## The two buttons

On the main page, in the free right half of the status bar (next to System / Camera / ESP32), stacked:

| Button | Off (default) | On |
|---|---|---|
| **Allow teleop / twin control** | every `set` request is refused | allowed PCs can change the five setpoints; the button turns green and reads `Teleop / twin control: ON` |
| **Allow fault injection** | every `fault` request is refused | allowed PCs can inject one fault at a time; the button turns orange and reads `Fault injection: ON` |

- Both start OFF on every run. Nothing is saved between runs.
- Turning one off revokes at once: with the fault button, the active fault is cleared in the same click.
- Every change is an event row in the session CSV: `twin_control_on/off`, `fault_injection_on/off`.
- At their right, three small lines: `twin: N connected`, `fault: ...`, `phase: ...` (refreshed every second).
- They are children of `ui.A_MainPage` at design coordinates (1920 x 1080 frame of `generated/ui_fred.py`), so
  `python/scaling.py` scales them with the rest of the page. Geometry in `python/twin/buttons.py`
  (`CONTROL_RECT`, `FAULT_RECT`, `STATUS_RECT`). They do not overlap any existing widget (checked by the test).
- They are disabled (grey) when the twin link is not running (`TWIN_LINK=0`, `FRED3_TWIN=0`, or port in use).

## Run

On the Pi, from source (Python 3.13 venv as in "Libraries needed for venv", plus `pyyaml`):

```sh
cd apps/fred3
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

On any PC, without hardware (simulated ESP32 speaking the real serial protocol, camera and IG; Python 3.12 or 3.13
with the same `requirements.txt`):

```sh
python main.py --fake         # or: FRED3_FAKE=1 python main.py
```

The twin follows it from the repository root with `python -m twin.shadow --host 127.0.0.1` (or the app's Digital
Twin tab, Connect to 127.0.0.1): one PC runs the whole loop, machine simulated, twin real.

Results go to `~/fred3_results/` (`FRED3_RESULTS` overrides): `session_<stamp>.csv`, `session_<stamp>.meta.json`,
`ig_stream_<stamp>.csv`, `frames_<stamp>/` + `frames_<stamp>.csv`. The GUI folder itself is never written
(it is read-only when installed in `/opt/FrED_3.0`). The camera calibration is saved to
`~/.config/fred3-twin/calibration.yaml` (`FRED3_CALIBRATION` overrides); until then
`python/twin/calibration.yaml` is used: 0.0085 mm/px, through-origin fit of our camera width against the IG-028
(session 2026-11-24). A calibration already saved on the Pi wins over it: delete that file to use the shipped value.

Closing the window works as before (exit confirmation, STOP_ALL). Ctrl+C / SIGTERM stop every actuator and save
everything without the dialog.

## Update on the Pi

The Pi keeps a sparse clone of this repository (only `apps/fred3`, with the GUI images from Git LFS) and updates it
with `git pull`, so nothing is copied by hand. Once, with Python 3.13 and `git-lfs` (`sudo apt install git git-lfs`):

```sh
git lfs install
git clone --filter=blob:none --sparse https://github.com/Starman26/Fiber-Extrusion-Device-digital-twin.git ~/fred-twin
cd ~/fred-twin && git sparse-checkout set apps/fred3
sh apps/fred3/tools/update_pi.sh
```

That also installs the `fred` command in `~/.local/bin` (a new terminal picks it up). From then on:

| Command | Does |
|---|---|
| `fred` | the GUI with the twin link and, beside it, the ORION bridge (`orion --start`, log `~/.orion/logs/fred3_bridge.log`); closing the GUI stops the bridge |
| `fred gui [args]` | only the GUI (`main.py` arguments pass through) |
| `fred fake` | the GUI with simulated ESP32, camera and IG, no bridge |
| `fred orion` | only the bridge, in the terminal |
| `fred id` | the ORION id of this FrED, the device the Digital Twin follows over MCP |
| `fred update` | the update below (`--check`, `--plugin`, `--restart`) |

Over SSH the GUI opens on the Pi's screen (`DISPLAY=:0` when no display is set). Optional settings in
`~/.config/fred3-twin/fred.env`: `FRED_ORION=0` never starts the bridge, `FRED_ORION_PROFILE=<name>` starts that
bridge profile (`orion --list`) instead of the default one, `FRED_ORION_ID=<id>` overrides the ORION id,
`FRED3_WEBCAM=/dev/video2` picks the overview webcam (see below).

**ORION id.** ORION routes by device id, and a second bridge online with the same id is refused (close code 4409). So
before starting the bridge, `fred` gives the profile's fred3 device the id `fred-<last 8 hex of this Pi's serial
number>` (`tools/fred_orion_id.py`; `/etc/machine-id` when there is no serial), renaming it or adding it
(`host 127.0.0.1`, `port 5555`) when the profile has none, and prints it. The profile is the default one, else the
only one with a fred3 device, else the only one of this Pi's own; when the Pi only has the bridge's built-in examples
(`dev`, `basic-bridge`) it creates the profile `fred-<serial>` (the same name as the device) as the window would, and the bridge is started with that profile. It then reads the bridge log (the bridge runs
with `ORION_LOG_LEVEL=INFO`) and says whether ORION took the id or another bridge already has it. That id is the one to
pick in the app's Digital Twin tab over MCP. Only `orion login` is needed once on a new Pi.

**Showing the FrED under an edge in (n) Soul.** The profile `fred-<serial>` above is the Pi's own and is not exposed:
ORION takes the device (for the user who is logged in), but (n) Soul draws edges only for bridges exposed to the team,
so no edge shows it. To put the FrED under an edge the team already exposed, set `FRED_ORION_EDGE=<edge>` in
`fred.env` (its name, display name or lab_id). `fred` then adopts that edge's profile on the Pi (only this Pi's own
devices in it, as the bridge window does), puts the fred3 device there with the same id and starts that profile, so
the FrED appears as one more device of the edge and the whole team sees it. When the edge cannot be used (no
`orion login`, not found, offline) it says why and starts the Pi's own profile, as before. Never both at once: ORION
refuses one id from two bridges (4409). To let ORION open the GUI
itself, give the device `gui_command = "/home/<user>/.local/bin/fred gui"` and
`gui_cwd = "/home/<user>/fred-twin/apps/fred3"`.

After every push, on the Pi:

```sh
fred update           # --check: only list what is new
```

It pulls (fast-forward only), fetches the images, creates `apps/fred3/.venv` the first time and reinstalls the
libraries only when `requirements.txt` changed, and installs `orion-plugin/` into the bridge's Python (`ORION_PYTHON`,
else the pipx venv of orion-bridge, else the one behind `orion`) when its version or files changed (`--plugin` forces
it). When the pull brings a new `update_pi.sh`, that new version finishes the update. It stops if files of
`apps/fred3` were edited on the Pi. Then close the FrED and start it again with `fred`; with `--restart` it restarts
the systemd units named in `FRED3_SERVICE` / `ORION_SERVICE` instead. Results and the camera calibration live outside the clone (`~/fred3_results`,
`~/.config/fred3-twin`), so a pull never touches them. The `.deb` below stays for fixed versions.

## What changed

New package `python/twin/`:

| File | Role |
|---|---|
| `hooks.py` | the two hooks the ESP32 layer calls: `on_status()` and the `@command` decorator; fault filters plug in here. No Qt. |
| `runtime.py` | `TwinRuntime`, started by `main.py`: recorder, IG, frames, camera model, twin link, control, faults, signal handlers, shutdown |
| `recorder.py` | session CSV + meta at 10 Hz. Same `COLUMNS` (names, order, meaning) as `fred3-device-mod/data_retrieval.py` |
| `link.py` | TCP server, one JSON object per line (twin_link.py + `stop` and `status`) |
| `control.py` | setpoints into the GUI spin boxes, phase labels, remote stop, status |
| `faults.py` | fault table and safety rules of twin_faults.py |
| `buttons.py` | the two buttons and the status lines |
| `camera_measure.py`, `fiber_width.py`, `calibration.yaml` | our camera width model |
| `ig_sensor.py`, `ig_calibration.json` | Keyence IG-028 through the Teensy |
| `frame_logger.py` | camera frames next to the session CSV |
| `fake_hw.py` | simulated ESP32, camera and IG |
| `paths.py` | results folder and calibration file |

Original files changed (every change is marked `# --- twin ---`):

| File | Change |
|---|---|
| `main.py` | `--fake` flag; creates `TwinRuntime` before the window, `attach(window)` after, `shutdown()` after the event loop |
| `python/communication/command_manager.py` | `@twin_hooks.command` on `set_fan`, `set_extruder`, `set_heater`, `set_spooler`, `set_temperature_pid`, `set_motor_pid`, `set_diameter_pid`, `set_diameter_control`, `stop_all` |
| `python/communication/serial_manager.py` | `status = twin_hooks.on_status(self, status)` in `_handle_status`, before the status goes to `DataManager` and the GUI; `connect()` renamed `open_port()` (see below) |
| `python/communication/test_extruder.py`, `test_spooler.py` | `manager.connect()` -> `manager.open_port()` |
| `python/data/data_manager.py` | `twin_event` callback: event rows `gui_experiment_start/stop <id>` and `download_csv:<path>` |
| `python/hardware/camera_processor.py` | `process_frame` hands the frame to `python/twin/camera_measure.py` when it is enabled; `reset_measurement_filters` resets our filter too |
| `python/pages/main_page.py` | creates `self.twin_buttons = TwinButtons(self.ui.A_MainPage)` |
| `EducationalFrED.spec` | `datas` and `hiddenimports` for the twin package |
| `packaging/requirements-freeze.txt` | `PyYAML` |

`SerialManager.connect()` -> `open_port()`: a method named `connect` shadows `QObject.connect`, and PySide6 6.8
(Debian Trixie) calls `self.connect` when one of the object's signals is connected. The mod had to patch this at
run time; here it is renamed in the source. Its only callers were `start()` and `_reconnect_loop()`.

With no fault active the hooks only store a copy of each STATUS and command, so the GUI behaves as the original.
`FRED3_TWIN=0` turns the recorder, link and faults off completely (the buttons stay disabled).

Different from the mod:
- no separate "FrED + digital twin" window: the two controls are buttons on the main page;
- results always go to `~/fred3_results` (the mod used `./results` when run from a folder);
- the GUI does not wait up to 6 s for the IG at start; the IG report is printed from a background thread;
- `{"stop": ...}` and `{"status": ...}` requests; event rows `fault_injection_on/off`, `remote_stop`;
- `"gui"` in the meta says "FrED 3.0 GUI source with the digital twin built in (python/twin)".

Not built into the GUI (offline tools that read the same files): `tools/compare_camera_ig.py` (the automatic
camera-vs-IG report at exit is gone), `tools/calibrate_camera.py`, `tools/inspect_frame.py`; run them from any
folder, they import `python/twin` next to them. `extract_app.py` and the mod's `build_deb.py` are obsolete: the GUI
is source here and `packaging/build_deb.sh` packages it.

## Session CSV

Header = `COLUMNS` of `fred3-device-mod/data_retrieval.py`, unchanged (99 columns; the test compares both).
`.meta.json`: `"machine": "edu_fred_3.0"`, `"twin_machine": "fred3"`, columns, camera calibration, IG, frames.
How each column is filled is in the docstring of `python/twin/recorder.py` (same rules as the mod).
With `CAMERA_TWIN=0` the width columns (`cam_method` ... `edge_sharpness`, `diameter_px`) stay empty and
`diameter_mm` is the GUI's own measurement. Without an IG the `ig_*` columns stay empty.

## Wire protocol (TCP port 5555, one JSON object per line, UTF-8, `\n` terminated)

The Pi is the server. Any number of clients. Everything in twin_link.py is unchanged; `stop` and `status` are new.

On connect the server sends `{"meta": {...the .meta.json...}, "stamp": "<stamp>"}`, then every row as it is written:
`{"row": {<column>: value, ...}}` at 10 Hz, plus one extra row per event (its `event` field is not empty).
Empty cells are `""`, NaN is `null`. Replies arrive on the same socket between rows: match them by `id`.
A client that reads too slowly loses its oldest queued lines (600 per client).

| Request | Reply | Needs |
|---|---|---|
| `{"set": {"target_temperature_C": 100, "extrusion_motor_rpm": 0.3}, "id": 7}` | `{"ack": {"target_temperature_C": 100, "extrusion_motor_rpm": 0.3}, "id": 7}` (values as applied, after the spin box limits) | allowed host + teleop button ON |
| `{"phase": "extrusion_ok", "note": "", "id": 8}` | `{"phase_ack": "extrusion_ok", "note": "", "id": 8}` | allowed host |
| `{"fault": "feed_slip", "max_s": 120, "id": 9}` | `{"fault_ack": "feed_slip", "id": 9}` | allowed host + fault button ON |
| `{"fault": "", "id": 10}` | `{"fault_ack": "", "id": 10}` (clears; works with the button off) | allowed host |
| `{"ping": true}` | none | - |
| **`{"stop": true, "id": 11}`** | **`{"stop_ack": true, "id": 11}`** | allowed host (teleop button NOT needed) |
| **`{"status": true, "id": 12}`** | **`{"status_ack": {...}, "id": 12}`** | allowed host |

Anything not allowed: `{"refused": "<reason>", "id": n}`. Lines that are not JSON objects, or have none of these
keys, are ignored without a reply.

- **Remote play** (2026-12-02): `{"loops": {"fans": true, "temperature": true}, "max_s": 1800}` ->
  `{"loops_ack": {"started": [...], "stopped": [...], "already": [...], "loops": {...}, "remote_started": [...],
  "remote_stop_in_s": 1800}}`. Four loops (closed-loop temperature, closed-loop spooler, extruder, fans), through the
  page's own toggle methods. Starting needs the teleop button; stopping does not. Checked before anything moves:
  machine ready (no dialog is opened), no open-loop choice of the operator in the way, and for the extruder the
  temperature loop running with the nozzle within `TWIN_EXTRUDE_MARGIN_C` of the setpoint. What the PC started stops
  by itself after `max_s` unless it asks again (the fans keep running); what the operator started is never touched.
  Checked by `python tests/test_remote_loops.py` (real control.py, a stand-in page; no Qt needed). **Never run on
  the real machine yet.**
- **Remote permissions** (2026-12-02): an allowed PC can switch the two buttons,
  `{"permit": {"control": true, "faults": true}}` -> `{"permit_ack": {"control_enabled": ..., "faults_enabled": ...}}`.
  The button moves on the screen as if pressed and an event row records which PC did it. The operator has the last
  word: a button switched OFF by hand cannot be switched on from the PC (`status_ack.operator_locked`) until the
  operator switches it on again or the program restarts. `TWIN_REMOTE_PERMIT=0` turns the message off. Checked by
  `python tests/test_remote_permit.py` (real control.py and link.py, stand-in buttons; no Qt needed).
- **Allowed hosts**: the peer IP must be in `TWIN_CONTROL_FROM` (default `127.0.0.1,192.168.137.1,100.87.152.32`).
  Other hosts still receive the meta and the rows (read only) and get `refused` for every request.
- **set**: keys `target_temperature_C`, `extrusion_motor_rpm`, `motor_setpoint_rpm`, `fan_duty_pct`,
  `target_diameter_mm` only. Any other key, or a value that is not a finite number, refuses the whole request.
  `motor_setpoint_rpm` is refused while the diameter loop runs. Values go into the GUI spin boxes; only the loops
  that are playing send them to the ESP32. Play/stop, loop modes, PWMs and gains cannot be set remotely.
- **phase**: `waiting`, `extrusion_ok`, `fiber_broke`, `insufficient_material`, `other`. Label only (`phase` column).
- **fault**: `heater_degraded`, `thermistor_drift`, `feed_slip`, `bearing_wear`, `encoder_missed`, `fan_degraded`,
  `camera_bias`, `camera_dropout` (table and equivalences in `python/twin/faults.py`, same as the mod).
  `nozzle_clog`, `belt_slip` and unknown names are refused. One fault at a time: a new request replaces the active one.
  `max_s` is capped at 300 s (default 300).
- **Heartbeat**: while a fault is active the server must receive `{"ping": true}` at least every 6 s (from any
  client); otherwise the fault is cleared (`fault_off <kind> no heartbeat from the twin`). The watchdog runs every 0.5 s.
- A fault is also cleared: after `max_s`; when the fault button is turned off; when **any** client disconnects;
  on a remote stop; when the real temperature passes `FAULT_T_MAX_C` (160 C); when the program ends.
  Each clear is an event row `fault_off <kind> <reason>`, each start `fault_on <kind>`.
- **stop**: runs `MainPageController.stop_all_controls()` in the GUI thread, the same call the window makes when it
  closes: STOP_ALL to the ESP32, every play button back to stopped, the GUI experiment closed. Then the active fault
  is cleared and the event `remote_stop` is logged. The reply is sent after that. The presence of the `stop` key is
  what triggers it (any value).
- **status_ack**:
  ```json
  {"control_enabled": false, "faults_enabled": false, "fault": null, "phase": null, "esp32_connected": true,
   "loops": {"extruder": false, "fans": false, "temperature_closed": false, "temperature_pwm": false,
             "spooler_closed": false, "spooler_pwm": false, "diameter": false},
   "remote_permit": true, "operator_locked": [], "remote_loops": true, "remote_started": [], "remote_stop_in_s": null}
  ```
  `loops` says which play buttons are on in the GUI. `fault` and `phase` are `null` when empty.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `FRED3_FAKE=1` | off | simulated hardware (same as `--fake`); `FAKE_IG=0` without the fake IG, `FAKE_STOCK_FIRMWARE=1` duties as the stock firmware, `FAKE_T0` start temperature |
| `FRED3_TWIN=0` | on | recorder, link, faults, IG, camera model all off |
| `FRED3_RESULTS` | `~/fred3_results` | results folder |
| `FRED3_CALIBRATION` | `~/.config/fred3-twin/calibration.yaml` | camera width calibration |
| `FRED3_DUTY` | `auto` | closed-loop heater duty: `auto` STATUS if the firmware reports it, else the Pi replay; `status` never replayed; `estimate` always |
| `TWIN_LINK=0`, `TWIN_LINK_PORT` | on, 5555 | twin link |
| `TWIN_CONTROL_FROM` | `127.0.0.1,192.168.137.1,100.87.152.32` | PCs allowed to send requests |
| `TWIN_REMOTE_LOOPS=0` | on | play can only be pressed at the machine (default: an allowed PC with the teleop button ON can start and stop four loops with `loops`) |
| `TWIN_EXTRUDE_MARGIN_C` | 10 | remote play starts the extruder only when the nozzle is within this many C of the temperature setpoint |
| `TWIN_REMOTE_PERMIT=0` | on | the two permission buttons can only be pressed at the machine (default: an allowed PC can switch them with `permit`) |
| `FAULT_T_MAX_C` | 160 | a fault is cleared above this real temperature |
| `CAMERA_TWIN=0` | on | GUI's original `process_frame` only |
| `CAMERA_METHOD` | `width` | `width`: the GUI shows and sends our measurement; `stock`: the GUI's own (ours still logged) |
| `CAMERA_FILTER_TAU_S` | 3.0 | EMA of our width |
| `IG_DISABLE=1`, `IG_PORT`, `IG_CALIBRATION` | on, first Teensy or `/dev/ttyACM0`, `python/twin/ig_calibration.json` | IG-028 |
| `FRED3_WEBCAM` | `auto` | overview webcam for the twin (`twin/webcam.py`, cam `webcam`, next to the microscope): `auto` the first USB camera that is not the microscope (a16f:0304), `0` none, `/dev/videoN` or `N` that one; opened only while a twin client wants video, let go 10 s after; `FRED3_WEBCAM_FPS` (10) frames read per second |
| `FRAMES_DISABLE=1`, `FRAMES_PERIOD_S`, `FRAMES_MIN_FREE_MB` | on, 1.0, 1000 | camera frames (about 1-2 GB per hour at 1 s) |

Note: with the defaults the GUI shows and sends to the ESP32 **our** width measurement, as the mod did. Use
`CAMERA_METHOD=stock` or `CAMERA_TWIN=0` for the GUI's original value.

## Rebuilding the executable / deb (SoP "Rebuilding Executable and Packaging Deb")

The procedure is the same. What is already added here:

- `EducationalFrED.spec`: `datas` now also has `('python/twin/calibration.yaml', 'python/twin')` and
  `('python/twin/ig_calibration.json', 'python/twin')`; `hiddenimports` lists `yaml`, `serial.tools.list_ports` and
  the `python.twin.*` modules that are imported inside functions.
- The build venv needs `pyyaml` (added to `packaging/requirements-freeze.txt`).
- `debian/` is unchanged (`dist/FrED_3.0/*` -> `/opt/FrED_3.0/`).

`packaging/build_deb.sh [version]` does those steps on the Pi (or in the `debian:trixie` arm64 container of
`.github/workflows/fred3-deb.yml`, which runs on a tag `fred3-v<version>` and attaches `fred-3.0_<version>_arm64.deb`
to the release). The package keeps the official name `fred-3.0` and path `/opt/FrED_3.0`, so `sudo apt install
./fred-3.0_<version>_arm64.deb` replaces the stock GUI; `sudo apt install ./fred-3.0_3.0-1_arm64.deb` of the SoP
brings the stock one back. The executable and the deb were **not** built or tried here, nor has the workflow run yet.

## Tests

```sh
python tests/test_twin_gui.py      # real FrEDWindow in-process, offscreen, fake hardware, TCP client on 5555
python tests/test_main_entry.py    # python main.py as a separate process: --fake, FRED3_FAKE=1, FRED3_TWIN=0
python tests/test_duty.py          # closed-loop heater duty replay against simulated firmware loops (no Qt, seconds)
```

Both use temporary result folders that they delete, and leave no process running. `TWIN_TEST_PORT` changes the port.

Run on 2026-11-23, Windows 11, Python 3.12.8, PySide6 6.12.0, opencv-python 5.1.0, numpy 2.5.5, pyqtgraph 0.14.0:

- `test_twin_gui.py`: 78 passed, 0 failed. Covers: buttons (two, checkable, off, on the main page, no overlap);
  hello/meta; rows at 10 Hz with the mod's keys in order; `status`; setpoint refused with the button off, applied
  with it on (spin boxes, clamping, gains refused); phase; fault refused with the button off; `feed_slip` at the
  command layer (0.5 rpm asked, 0.35 rpm received by the fake ESP32) and `thermistor_drift` at the STATUS layer
  (+8 C in the rows and in the GUI); fault cleared on untick, after `max_s`, without heartbeat, when a client
  disconnects, by `{"fault": ""}`; `stop` with the teleop button off (fake ESP32 in safe state, GUI reset, fault
  cleared, `remote_stop` logged); requests refused from a host outside `TWIN_CONTROL_FROM` (direct call and over TCP
  from the PC's LAN address); CSV header equal to the mod's `COLUMNS` (frozen copy and the mod's source file);
  event rows; meta; IG stream and frames written.
- `test_main_entry.py`: 20 passed, 0 failed.
- All `.py` files parse with Python 3.10 (syntax only; the GUI was not run on 3.10).
- `python main.py` without `--fake` on the PC (no ESP32, no camera, no Teensy): starts, records, link listens.

**Not tested**: the Raspberry Pi; Python 3.13 / PySide6 6.11.2 (the versions of the deb); a real ESP32, camera,
Teensy / IG-028; the PyInstaller build and the deb; the buttons on the Pi screen (their look was only checked on an
offscreen screenshot with Windows fonts; if "Agency FB" is not installed on the Pi the fallback font is wider, the
button is 246 px wide in the 1920 frame to leave room); the over-temperature clear (160 C); `encoder_missed`,
`heater_degraded`, `bearing_wear` (effect), `camera_bias`, `camera_dropout` (code copied from the mod, not exercised
by the test); the GUI Calibration page saving to `calibration.yaml`; `CAMERA_METHOD=stock`, `CAMERA_TWIN=0`,
`TWIN_LINK=0`; a run with the Digital Twin Modeler / `shadow_twin.py` against this GUI.
