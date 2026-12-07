"""The FrED project of `dtm new` (entry point "digital_twin_modeler.templates" of the fred-twin package).

The project gets a copy of this package as its own twin/, then twin/template/ on top: twin.json, README.md, tests, and
the skeleton dashboards twin/charts/twin_panel.py and app_panel.py (views and rows, no charts: the ones of this
repository are the FrED project's own, the project draws its own).
"""
import json
import os

from digital_twin_modeler.scaffold import Template

from twin.control.machines import MACHINES, profile

HERE = os.path.dirname(os.path.abspath(__file__))


def write_run(target: str, values: dict) -> None:
    """Default setpoints of the machine as the run arguments of twin.json, to edit there and in dtm studio."""
    setpoints = profile(values["machine"])["setpoints"]
    path = os.path.join(target, "twin.json")
    with open(path, encoding="utf-8") as fh:
        config = json.load(fh)
    config["run"].update({"temperature_setpoint": setpoints["temperature"], "rpm_setpoint": setpoints["rpm"],
                          "diameter_setpoint": setpoints["diameter"], "feed_rpm": setpoints["feed_rpm"],
                          "fan_pwm": setpoints["fan_pwm"]})
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(config, fh, indent=2)
        fh.write("\n")


TEMPLATE = Template(
    name="fred",
    description="the FrED fiber extrusion twin: graph, physics, loops, observers and charts, as your own copy",
    files=os.path.join(HERE, "template"),
    options={"machine": {"choices": tuple(MACHINES), "default": "mit", "help": "FrED the project starts on"}},
    package=HERE,
    package_name="twin",
    exclude=("template", "scaffold.py", "pyproject.toml", "README.md", "versions.json", "twin_panel.py", "app_panel.py"),
    finish=write_run,
)
