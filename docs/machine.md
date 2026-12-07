# Machine side and the live twin

What runs on the Raspberry Pi, how the twin follows the machine row by row, and the contract that names the columns both sides share. Back to the [README](../README.md).

## Machine side (Raspberry Pi)

`apps/fred3/` is the FrED 3.0 GUI (PySide6, the program of the `fred-3.0` Debian package) with the digital twin
built in: session recorder (`~/fred3_results`, the columns of `twin/contract.json`), twin link on port 5555, remote
setpoints and physical faults behind two buttons the operator controls, Keyence IG-028, our camera width model, and a
fake hardware mode. `apps/fred3/firmware/` is the ESP32 firmware with the fix that reports the PID duties in STATUS
(flash it with the Arduino IDE as the stock one), `apps/fred3/tools/` the offline camera tools. `apps/device/` is the
logger of the older MIT FrED. `apps/fred3/README.md` has the wire protocol, the faults and every option.

The whole loop on one PC, no hardware (Python 3.12 or 3.13 for the GUI):

```powershell
python -m venv apps\fred3\.venv
apps\fred3\.venv\Scripts\pip install -r apps\fred3\requirements.txt
```

```powershell
cd apps\fred3; .venv\Scripts\python main.py --fake
```

then, in another terminal at the repository root, `python -m twin.shadow --host 127.0.0.1` (or Connect to
127.0.0.1 in the app's Digital Twin tab): the simulated machine records a session in `~/fred3_results` and the twin
follows it. On the Pi, `sh apps/fred3/packaging/build_deb.sh [version]` builds `fred-3.0_<version>_arm64.deb` (it
replaces the official package, same `/opt/FrED_3.0`); the GitHub workflow `fred3-deb.yml` builds it on a tag
`fred3-v<version>` and attaches it to the release. `validation/test_fred3_device.py` runs the GUI's checks that need
no Qt and compares its session columns with the contract.

## Live twin of the real FrED

`twin/sync.py` keeps the twin synchronized with the machine, row by row, from the `data_retrieval.py` columns:

- **free twin** (`*_twin`): driven only by the run inputs read from each row (setpoints, gains, loop modes, feed, fan;
  numbers after 2 s unchanged, modes at once). `residual_mm` = IG-028 - free twin grows when the machine drifts.
- **synced twin** (`*_sync`): the same plus `DiameterObserver`, which pulls the spinline state towards the IG-028
  (`tau_fast` 3 s) and learns the level offset `k_sync` (`tau_slow` 120 s, only once inputs and fiber have been steady
  for 120 s).
- The synced twin also runs two Luenberger observers (`twin/observers/plant.py`, `ParameterObserver` of the library):
  the real thermistor corrects the hot-end state `T` and the heater gain `K2`, the real encoder corrects the motor
  state `rpm` and its slope `K`. For each block, with `e = d(x')/d(parameter)` at the operating point:
  `x += k1 * innovation`, `parameter += k2 * mean innovation`, with `k1`, `k2` from pole placement. A parameter learns
  only while its actuator follows the measured duty (`follow`; default heater only on the MIT machine), the block is
  observable (duty on, out of the dead zone), inputs have settled and no fault is active. Output columns:
  `heater_K2_sync`, `innovation_temperature_C`, `motor_K_sync`, `innovation_rpm`. Poles are assumed, not tuned on a
  dedicated experiment. `ShadowTwin(observers=("diameter",), follow=False)` is the previous synced twin.
- The twin clock is the device clock (`t_s` of each row), so a live run and a replay of its CSV give the same result.

On the three IG runs (2026-10-22 00:23 and 22:06, 2026-11-03), RMSE against the IG-028 median of 10 s: free twin
0.067-0.21 mm, synced twin 0.023-0.067 mm (correlation 0.53-0.87). With the IG hidden for the last 15 min the synced
twin predicts 0.052-0.063 mm against 0.057-0.069 mm for the free twin. The live path reproduces the offline
`compare_json` free twin within 0.001 mm on average.

```powershell
python -m twin.shadow --host <pi-ip>                                    # live: the Pi runs apps/fred3 (twin link, port 5555)
python -m twin.shadow --replay <session.csv> --speed 10 --no-stdin --save outputs/shadow.csv
dtm shadow --replay <session.csv>                                       # the same inside a dtm project
```

`twin/shadow.py` prints the `live_twin.py` protocol (one JSON object per line: `ok`, then `{"t", "row", "label"}` per
device row, `applied` on input changes, `end`), so the viewer can draw it as a live run; `apps/scripts/shadow_twin.py`
is the wrapper the app spawns (it runs on the project the app has open).

**Machine contract.** `twin/contract.json` is the one place that names the columns a session and the twin share: the
mode flags and setpoint columns that become run inputs (`row_inputs`), the real sensors that correct the synced twin
(`measured`, `diameter`), the real duties the synced plant can follow (`follow`, per machine under `machines`), the
names the twin writes next to the device's (`outputs`, `innovation`), the phase and fault columns and the column
groups of the viewers. `twin/contract.py` reads it (`CONTRACT.row_inputs(row)`, `.measurements(row)`,
`.default_follow(machine)`, `.missing(header)` lists what a CSV lacks by role); `twin/sync.py`, `twin/shadow.py` and
`apps/scripts/replay_json.py` take their names from it. A machine that logs other names edits the file, not the
twin; `validation/test_machine_contract.py` checks it against the twin's run inputs and the recorded sessions.
