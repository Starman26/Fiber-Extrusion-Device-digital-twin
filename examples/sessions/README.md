# Example sessions

Session CSVs as the machines record them (`t_s` at 10 Hz, one `.meta.json` next to each), small enough to live in
the repository. Replay one with the shadow twin, open it in the app (App tab, open file) or use it in a test.

| File | Machine | What it is |
|---|---|---|
| `mit_ig_20261022.csv` | MIT FrED (Work Station 8), `twin_machine` mit | five minutes of steady extrusion (t_s 701 to 1001 of the 2026-10-22 00:23 run) with the camera and the Keyence IG-028 merged (`ig_mm_mean_window`) |
| `fred3_fake_20261207.csv` | FrED 3.0 GUI of `apps/fred3` with fake hardware | five minutes of `python main.py --fake` driven over the twin link: loops started, `extrusion_ok` phase, a `feed_slip` fault of 45 s, IG and camera of the fake fiber |

```powershell
python -m twin.shadow --replay examples/sessions/mit_ig_20261022.csv --speed 10 --no-stdin --save outputs/shadow.csv
dtm shadow --replay examples/sessions/fred3_fake_20261207.csv --speed 0          # inside a dtm project
```

`validation/test_examples.py` checks that both satisfy `twin/contract.json` and replay through the shadow twin.
The complete runs (hours, with the IG stream at 100 Hz and camera frames) are kept outside the repository.
