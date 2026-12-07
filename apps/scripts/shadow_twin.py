"""Shadow twin of the real FrED, for the app (apps/gui) and the terminal: the code is twin/shadow.py.

    python apps/scripts/shadow_twin.py --host <pi-ip> | --replay <session.csv> [--speed N] [--save out.csv] [--no-stdin]

Same arguments and JSON lines protocol as `dtm shadow` (twin/shadow.py). Runs on the project the app has open
(DTM_PROJECT, apps/scripts/twin_project.py), else on this repository's twin.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from apps.scripts.twin_project import PROJECT  # noqa: E402,F401

from twin.shadow import *  # noqa: E402,F401,F403
from twin.shadow import MEASURE, csv_rows, machine_for, main, tcp_rows  # noqa: E402,F401

if __name__ == "__main__":
    sys.exit(main())
