"""Where the twin modules read and write.

    results          ~/fred3_results                          (FRED3_RESULTS overrides)
    camera calib.    ~/.config/fred3-twin/calibration.yaml    (FRED3_CALIBRATION overrides)
The calibration.yaml shipped next to this file is the default until the first calibration is saved. The GUI folder
itself is never written (it is read only when installed in /opt/FrED_3.0).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CALIBRATION = os.path.join(HERE, "calibration.yaml")


def results_dir():
    path = os.environ.get("FRED3_RESULTS") or os.path.expanduser("~/fred3_results")
    os.makedirs(path, exist_ok=True)
    return path


def calibration_path():
    """Where calibrations are saved."""
    return os.environ.get("FRED3_CALIBRATION") or os.path.join(os.path.expanduser("~/.config/fred3-twin"),
                                                               "calibration.yaml")


def calibration_to_read():
    """The saved calibration, or the one shipped with the code."""
    path = calibration_path()
    return path if os.path.exists(path) else DEFAULT_CALIBRATION
