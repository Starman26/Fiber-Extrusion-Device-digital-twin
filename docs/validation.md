# Model status, identification and references

Where the model stands, the MATLAB reference model and the parameter identification behind the level-1 blocks. Back to the [README](../README.md).

**Under development · Level 1 for the hot-end and the DC motor, level 0 for the rest.**

The heater (eq. 70 of *FrED_modeling.pdf*, with delayed losses) and the DC motor (static duty-to-rpm line with dead
zone and a first-order lag) carry parameters identified on the MIT FrED of Work Station 8 on 2026-10-05
(`validation/data/exp1_thermal_fit.json`, `exp2b_motor_fit.json`). The default control profile is that machine's GUI
(`twin/control/mit_loops.py`); the V3.0 firmware loops remain available with `machine="v3"`. Feed, nozzle flow,
spool and camera are still level 0 with firmware constants or assumptions, pending the extrusion experiments.

## Reference model (MATLAB port)

`twin/physics/fred_model.py` ports `modelo_FrED.m` (Ángeles & Ponce): the five ODEs of *FrED_modeling.pdf*
(eqs. 68-72) in SI units with the delayed hot-end state. It reuses the level-1 functions of `twin/physics`.

```powershell
python apps/scripts/run_reference_model.py                 # MATLAB inputs, prints a table, saves outputs/reference_model.csv and .png
python apps/scripts/run_reference_model.py --um 1 --uh 0.8
```

To check the port against MATLAB once, export `validation/data/matlab_reference.csv` with the snippet in the
script's docstring; `validation/test_reference_model.py` compares both and is skipped while the file is absent.

## Parameter identification (MATLAB)

`validation/matlab/` reproduces the level-1 fits from the recorded experiments, no toolboxes needed:

- `identify_thermal.m`: eq. 70 by linear least squares (`A \ b`) on the smoothed dT/dt of experiment 1, with the
  delay chosen by grid search on the replay error (K2 0.92 C/s, hA/Cth 0.00092 1/s, K1 3.8e-12, tau 20 s,
  replay RMSE 1.4 C vs 39 C with the MATLAB placeholders).
- `identify_motor.m`: static line `rpm = 0.469 duty + 13.1` from the open-loop plateaus of the spooler
  (`polyfit`) and the time constant per step by a first-order fit (0.3-0.5 s on the clean steps).
- `read_fred_sections.m`: reader for the sectioned CSV that the GUI downloads.

Each script prints the fit, writes `validation/data/*_fit_matlab.json` and saves a figure next to itself.
Run them from MATLAB with the folder as current directory, or from a shell:

```powershell
matlab -batch "cd('validation/matlab'); identify_thermal; identify_motor"
```

## Methodological Reference

Saxena et al. (2008). Reference for the degradation simulation and run-to-failure data generation approach.
