from __future__ import annotations

import csv
import threading
import time

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ExperimentSample:
    experiment_id: int
    timestamp_s: float
    dt_s: float

    # ESP32 telemetry
    actual_rpm: float
    target_rpm: float

    actual_diameter_mm: float
    target_diameter_mm: float

    actual_temperature_C: float
    target_temperature_C: float

    heat_duty: int
    motor_duty: int
    fan_duty: int

    esp32_extruder_active: bool
    temperature_control_active: bool
    motor_control_active: bool
    diameter_control_active: bool
    communication_fault: bool

    # GUI configuration/state
    extruder_target_rpm: float
    fan_duty_percent: float

    temperature_target: float
    temperature_pwm_percent: float
    temperature_kp: float
    temperature_ki: float
    temperature_kd: float

    spooler_target_rpm: float
    spooler_pwm_percent: float
    spooler_kp: float
    spooler_ki: float
    spooler_kd: float

    diameter_target: float
    diameter_kp: float
    diameter_ki: float
    diameter_kd: float

    extruder_active: bool
    fans_active: bool

    diameter_mode: str
    gui_diameter_control_active: bool

    temperature_mode: str
    temperature_play_active: bool
    temperature_pwm_active: bool

    spooler_mode: str
    spooler_play_active: bool
    spooler_pwm_active: bool


@dataclass
class ExperimentSession:
    experiment_id: int
    start_monotonic_ns: int
    samples: list[ExperimentSample] = field(default_factory=list)

    end_monotonic_ns: int | None = None


class DataManager:

    def __init__(self):
        self.lock = threading.Lock()

        self.sessions: list[ExperimentSession] = []

        self.active_session: ExperimentSession | None = None

        self.next_experiment_id = 1

        # Latest GUI configuration/state snapshot.
        self.gui_snapshot = {}

        # --- twin --- callback(text) for event rows of the session recorder (set by python/twin/runtime.py)
        self.twin_event = None
        # --- twin end ---

    # ------------------------------------------------------------------
    # Experiment state
    # ------------------------------------------------------------------

    def is_experiment_active(self):
        with self.lock:
            return self.active_session is not None

    def start_experiment(self):
        with self.lock:

            if self.active_session is not None:
                return

            start_time = time.monotonic_ns()

            session = ExperimentSession(
                experiment_id=self.next_experiment_id,
                start_monotonic_ns=start_time,
            )

            self.next_experiment_id += 1

            self.sessions.append(session)
            self.active_session = session

            # --- twin ---
            if self.twin_event is not None:
                self.twin_event("gui_experiment_start %s" % session.experiment_id)
            # --- twin end ---

            #print(f"[DATA] Experiment {session.experiment_id} started.")

    def stop_experiment(self):
        with self.lock:

            if self.active_session is None:
                return

            # --- twin ---
            if self.twin_event is not None:
                self.twin_event("gui_experiment_stop %s" % self.active_session.experiment_id)
            # --- twin end ---

            self.active_session.end_monotonic_ns = (
                time.monotonic_ns()
            )

            # print(
            #     f"[DATA] Experiment "
            #     f"{self.active_session.experiment_id} stopped "
            #     f"with "
            #     f"{len(self.active_session.samples)} samples."
            # )

            self.active_session = None

    # ------------------------------------------------------------------
    # GUI snapshot
    # ------------------------------------------------------------------

    def update_gui_snapshot(self, snapshot):
        """
        Store the latest GUI configuration/state.

        Called from the Qt GUI thread.

        The snapshot is copied so the serial RX thread never
        accesses Qt widgets directly.
        """

        with self.lock:
            self.gui_snapshot = dict(snapshot)

    # ------------------------------------------------------------------
    # STATUS acquisition
    # ------------------------------------------------------------------

    def record_status(self, status, timestamp_ns=None):
        """
        Record one valid ESP32 STATUS packet.

        This function is safe to call from the SerialManager
        RX thread.
        """

        if timestamp_ns is None:
            timestamp_ns = time.monotonic_ns()

        with self.lock:

            if self.active_session is None:
                return

            session = self.active_session

            timestamp_s = (
                timestamp_ns - session.start_monotonic_ns
            ) / 1_000_000_000.0

            if session.samples:
                previous_timestamp = (
                    session.samples[-1].timestamp_s
                )

                dt_s = timestamp_s - previous_timestamp

            else:
                dt_s = 0.0

            gui = dict(self.gui_snapshot)

            sample = ExperimentSample(
                experiment_id=session.experiment_id,
                timestamp_s=timestamp_s,
                dt_s=dt_s,

                # ESP32 telemetry
                actual_rpm=status["rpm"],
                target_rpm=status["target_rpm"],

                actual_diameter_mm=self.gui_snapshot.get(
                    "camera_diameter_mm",
                    status["diameter"],
                ),
                target_diameter_mm=status["target_diameter"],

                actual_temperature_C=status["temperature"],
                target_temperature_C=status["target_temperature"],

                heat_duty=status["heat_duty"],
                motor_duty=status["motor_duty"],
                fan_duty=status["fan_duty"],

                esp32_extruder_active=status[
                    "extruder_active"
                ],

                temperature_control_active=status[
                    "temperature_control_active"
                ],

                motor_control_active=status[
                    "motor_control_active"
                ],

                
                gui_diameter_control_active=gui.get(
                    "diameter_control_active", False
                ),
                
                communication_fault=status[
                    "communication_fault"
                ],

                # GUI configuration/state
                extruder_target_rpm=gui.get(
                    "extruder_target_rpm", 0.0
                ),

                fan_duty_percent=gui.get(
                    "fan_duty_percent", 0.0
                ),

                temperature_target=gui.get(
                    "temperature_target", 0.0
                ),

                temperature_pwm_percent=gui.get(
                    "temperature_pwm_percent", 0.0
                ),

                temperature_kp=gui.get(
                    "temperature_kp", 0.0
                ),

                temperature_ki=gui.get(
                    "temperature_ki", 0.0
                ),

                temperature_kd=gui.get(
                    "temperature_kd", 0.0
                ),

                spooler_target_rpm=gui.get(
                    "spooler_target_rpm", 0.0
                ),

                spooler_pwm_percent=gui.get(
                    "spooler_pwm_percent", 0.0
                ),

                spooler_kp=gui.get(
                    "spooler_kp", 0.0
                ),

                spooler_ki=gui.get(
                    "spooler_ki", 0.0
                ),

                spooler_kd=gui.get(
                    "spooler_kd", 0.0
                ),

                diameter_target=gui.get(
                    "diameter_target", 0.0
                ),

                diameter_kp=gui.get(
                    "diameter_kp", 0.0
                ),

                diameter_ki=gui.get(
                    "diameter_ki", 0.0
                ),

                diameter_kd=gui.get(
                    "diameter_kd", 0.0
                ),

                extruder_active=gui.get(
                    "extruder_active", False
                ),

                fans_active=gui.get(
                    "fans_active", False
                ),

                diameter_mode=gui.get(
                    "diameter_mode", "OPEN_LOOP"
                ),

                diameter_control_active=status[
                    "diameter_control_active"
                ],
                

                temperature_mode=gui.get(
                    "temperature_mode", "OPEN_LOOP"
                ),

                temperature_play_active=gui.get(
                    "temperature_play_active", False
                ),

                temperature_pwm_active=gui.get(
                    "temperature_pwm_active", False
                ),

                spooler_mode=gui.get(
                    "spooler_mode", "OPEN_LOOP"
                ),

                spooler_play_active=gui.get(
                    "spooler_play_active", False
                ),

                spooler_pwm_active=gui.get(
                    "spooler_pwm_active", False
                ),
            )

            session.samples.append(sample)

    # ------------------------------------------------------------------
    # Data inspection
    # ------------------------------------------------------------------

    def has_data(self):
        with self.lock:
            return any(
                len(session.samples) > 0
                for session in self.sessions
            )

    
    
        # ------------------------------------------------------------------
    # Graph data
    # ------------------------------------------------------------------

        # ------------------------------------------------------------------
    # Graph data
    # ------------------------------------------------------------------

    def get_graph_samples(self, max_points=4000):
        """
        Return a lightweight snapshot of the most recent experiment
        for GUI graph rendering.

        The raw experiment data remains untouched.

        If an experiment is currently active, its samples are returned.
        Otherwise, the most recently completed experiment is returned.

        Returns:
            list[ExperimentSample]
        """

        with self.lock:

            if not self.sessions:
                return []

            if self.active_session is not None:
                session = self.active_session
            else:
                session = self.sessions[-1]

            samples = session.samples

            if not samples:
                return []

            if len(samples) <= max_points:
                return list(samples)

            step = len(samples) / max_points

            indices = [
                int(i * step)
                for i in range(max_points)
            ]

            indices[-1] = len(samples) - 1

            return [
                samples[index]
                for index in indices
            ]


    # ------------------------------------------------------------------
    # CSV export
    # ------------------------------------------------------------------

    def export_csv(self, path):
        """
        Export all recorded experiment sessions to one CSV file.

        Returns:
            bool
        """

        path = Path(path)

        # --- twin ---
        if self.twin_event is not None:
            self.twin_event("download_csv:%s" % path)
        # --- twin end ---

        with self.lock:

            rows = []

            for session in self.sessions:
                rows.extend(session.samples)

        if not rows:
            return False

        fieldnames = [
            "experiment_id",
            "timestamp_s",
            "dt_s",

            "actual_rpm",
            "target_rpm",

            "actual_diameter_mm",
            "target_diameter_mm",

            "actual_temperature_C",
            "target_temperature_C",

            "heat_duty",
            "motor_duty",
            "fan_duty",

            "esp32_extruder_active",
            "temperature_control_active",
            "motor_control_active",
            "diameter_control_active",
            "communication_fault",

            "extruder_target_rpm",
            "fan_duty_percent",

            "temperature_target",
            "temperature_pwm_percent",
            "temperature_kp",
            "temperature_ki",
            "temperature_kd",

            "spooler_target_rpm",
            "spooler_pwm_percent",
            "spooler_kp",
            "spooler_ki",
            "spooler_kd",

            "diameter_target",
            "diameter_kp",
            "diameter_ki",
            "diameter_kd",

            "extruder_active",
            "fans_active",

            "diameter_mode",
            "diameter_control_active",

            "temperature_mode",
            "temperature_play_active",
            "temperature_pwm_active",

            "spooler_mode",
            "spooler_play_active",
            "spooler_pwm_active",
        ]

        try:

            with path.open(
                "w",
                newline="",
                encoding="utf-8",
            ) as file:

                writer = csv.DictWriter(
                    file,
                    fieldnames=fieldnames,
                )

                writer.writeheader()

                for sample in rows:
                    writer.writerow(
                        {
                            field: getattr(sample, field)
                            for field in fieldnames
                        }
                    )

            # print(
            #     f"[DATA] CSV exported: {path}"
            # )

            return True

        except (OSError, csv.Error) as error:

            # print(
            #     f"[DATA] CSV export failed: {error}"
            # )

            return False
