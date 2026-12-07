"""Project templates of `dtm new`.

A template is a folder of text files (twin.json, README.md, tests, ...) and, optionally, a Python package copied
whole into the project as the user's own editable code. The package is copied first and the text files on top, so a
template can replace files of the package (a skeleton version of one of its modules). "minimal" comes with the library. Other packages add theirs
with an entry point in the group "digital_twin_modeler.templates":

    [project.entry-points."digital_twin_modeler.templates"]
    fred = "twin.scaffold:TEMPLATE"          # a Template instance

In the text files {{name}} is the project name and {{option}} the value of each template option.
"""
import importlib
import os
import shutil
from dataclasses import dataclass, field
from importlib import metadata

from digital_twin_modeler.project import ProjectError, suggestion

__all__ = ["ENTRY_POINT_GROUP", "Template", "available_templates", "create_project"]

ENTRY_POINT_GROUP = "digital_twin_modeler.templates"
HERE = os.path.dirname(os.path.abspath(__file__))
RENAMED = {"gitignore.txt": ".gitignore"}
NEVER_COPIED = ("__pycache__", "*.pyc", "*.egg-info", "build", "dist")


@dataclass(frozen=True)
class Template:
    """name: what `dtm new --template` takes. files: folder of text files copied into the project.
    options: {name: {"choices": tuple, "default": value, "help": text}}, set with `dtm new -o name=value`.
    package: folder copied to <project>/<package_name> (None: nothing); exclude: names left out of that copy.
    finish(target, values): called last; values holds "name" and every option."""
    name: str
    description: str
    files: str
    options: dict = field(default_factory=dict)
    package: str | None = None
    package_name: str = "twin"
    exclude: tuple = ()
    finish: object = None


MINIMAL = Template("minimal", "three blocks to start any system: controller, heater, thermometer",
                   os.path.join(HERE, "templates", "minimal"))


def available_templates() -> dict:
    """{name: Template}: "minimal" plus the ones installed packages register. In a source checkout with the FrED twin
    next to the library and not installed, twin.scaffold is used directly."""
    found = {MINIMAL.name: MINIMAL}
    for entry in metadata.entry_points(group=ENTRY_POINT_GROUP):
        try:
            template = entry.load()
        except Exception:
            continue
        if isinstance(template, Template):
            found[template.name] = template
    if "fred" not in found and os.path.isfile(os.path.join(os.path.dirname(HERE), "twin", "scaffold.py")):
        try:
            found["fred"] = importlib.import_module("twin.scaffold").TEMPLATE
        except Exception:
            pass
    return found


def template_values(template: Template, name: str, chosen: dict) -> dict:
    """{"name": ..., option: value} with defaults filled; raises ProjectError on an option the template does not have."""
    values = {"name": name, **{key: spec.get("default", "") for key, spec in template.options.items()}}
    for key, value in chosen.items():
        if key not in template.options:
            known = ", ".join(template.options) or "none"
            raise ProjectError(f"template '{template.name}' has no option '{key}'{suggestion(key, template.options)} "
                               f"(options: {known})")
        choices = template.options[key].get("choices")
        if choices and value not in choices:
            raise ProjectError(f"option {key}={value}: expected one of {', '.join(map(str, choices))}"
                               f"{suggestion(value, choices)}")
        values[key] = value
    return values


def copy_text_files(source: str, target: str, values: dict) -> None:
    for root, folders, files in os.walk(source):
        folders[:] = [name for name in folders if name != "__pycache__"]
        out = os.path.join(target, os.path.relpath(root, source))
        os.makedirs(out, exist_ok=True)
        for name in files:
            if name.endswith(".pyc"):
                continue
            with open(os.path.join(root, name), encoding="utf-8") as fh:
                text = fh.read()
            for key, value in values.items():
                text = text.replace("{{" + key + "}}", str(value))
            with open(os.path.join(out, RENAMED.get(name, name)), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)


def create_project(template: Template, target: str, name: str, chosen: dict | None = None) -> dict:
    """Writes the project into the empty or missing folder `target`. Returns the values used."""
    values = template_values(template, name, chosen or {})
    if template.package:
        shutil.copytree(template.package, os.path.join(target, template.package_name), copy_function=shutil.copyfile,
                        ignore=shutil.ignore_patterns(*NEVER_COPIED, *template.exclude))
    copy_text_files(template.files, target, values)
    if template.finish:
        template.finish(target, values)
    return values
