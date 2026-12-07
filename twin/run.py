"""Default run of the FrED twin: what `dtm run` executes (twin.json, "runner")."""
import inspect

from digital_twin_modeler.project import suggestion

from twin.columns import series
from twin.pipeline import FrEDTwin


def run(machine="mit", t_end=600.0, seed=1, **options) -> dict:
    """Twin alone, no faults. options: any FrEDTwin argument (temperature_setpoint [degC], rpm_setpoint [rpm],
    feed_rpm [rpm], fan_pwm [%], diameter_setpoint [mm], gains, modes, schedule).
    Returns {column: list} under the names of twin/columns.py, time in t_s [s]."""
    known = [name for name in inspect.signature(FrEDTwin).parameters if name != "self"]
    for name in options:
        if name not in known:
            raise ValueError(f"the FrED twin has no run argument '{name}'{suggestion(name, known)}")
    options.setdefault("fail_hold", float("inf"))
    df = FrEDTwin(machine=machine, t_end=float(t_end), seed=int(seed), **options).run()
    return {"t_s": df["t"].astype(float).tolist(), **series(df)}
