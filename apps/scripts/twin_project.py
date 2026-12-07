"""Project folder the app works on: its twin/ package is imported instead of the one of this repository.

    sys.path.insert(0, ROOT)
    from apps.scripts.twin_project import PROJECT, OWN

The app sets DTM_PROJECT to a folder made by dtm new (twin.json and twin/); without it the project is this
repository, as before. Runs, backups and the app's own files stay in this repository.
"""
import os
import sys

__all__ = ["OWN", "PROJECT", "ROOT", "problem"]

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROJECT = os.path.realpath(os.environ.get("DTM_PROJECT") or ROOT)
OWN = os.path.normcase(PROJECT) == os.path.normcase(os.path.realpath(ROOT))
NEEDED = ("twin.json", "twin/__init__.py", "twin/graph.py", "twin/charts/__init__.py")

if not OWN and PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)


def problem(folder) -> str:
    """'' when the app can open the folder, else why not."""
    if not os.path.isdir(folder):
        return f"{folder} is not a folder"
    missing = [name for name in NEEDED if not os.path.isfile(os.path.join(folder, *name.split("/")))]
    if missing:
        return f"not a FrED twin project (missing {', '.join(missing)}): create one with dtm new <folder>"
    return ""
