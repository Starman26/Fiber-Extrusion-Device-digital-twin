# FrED Digital Twin

A digital twin under development for **FrED (Fiber Extrusion Device, MIT / Tecnológico de Monterrey)**, as part of the **NERVE** project.

The project aims to simulate device behavior through subsystem models, introduce parameterized faults, and generate run-to-failure datasets, drawing on the methodology described by Saxena et al. (2008).

## Objectives

- **Subsystem simulation:** model FrED components and their interactions.
- **Fault injection:** introduce degradation scenarios through configurable parameters.
- **Dataset generation:** produce simulated degradation trajectories for fault analysis and prognostics model development.

## Current Status

**Under development · Level 0: first-order conceptual models.**

This stage establishes the simulation foundation. Results should be interpreted as conceptual approximations and do not yet constitute a validated representation of FrED's physical behavior.

## Installation

From the repository root, run in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## Tests

Run the test suite:

```powershell
.\.venv\Scripts\python -m pytest -q
```

## Methodological Reference

Saxena et al. (2008). Reference for the degradation simulation and run-to-failure data generation approach.
