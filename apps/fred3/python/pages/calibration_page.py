
from PySide6.QtCore import (
    QObject,
    QTimer,
    Slot,
)

from python.dialogs.please_connect import (
    PleaseConnectDialog
)

from python.dialogs.calibration_complete import (
    CalibrationCompleteDialog
)

from python.dialogs.calibration_failed import (
    CalibrationFailedDialog
)


class CalibrationPageController(QObject):

    CALIBRATION_TIMEOUT_MS = 15_000

    def __init__(
        self,
        ui,
        system_status,
        camera_controller,
        parent_window
    ):
        super().__init__()

        self.ui = ui
        self.system_status = system_status
        self.camera_controller = camera_controller
        self.parent_window = parent_window

        self.calibration_running = False
        self.system_was_ready = (
            self.system_status.SystemReady
        )

        # Timeout for obtaining the first valid measurement.
        self.calibration_timeout_timer = QTimer(self)
        self.calibration_timeout_timer.setSingleShot(True)
        self.calibration_timeout_timer.setInterval(
            self.CALIBRATION_TIMEOUT_MS
        )
        self.calibration_timeout_timer.timeout.connect(
            self._on_calibration_timeout
        )

        self.connect_buttons()
        self.connect_camera_signals()

        self.reset_calibration_ui()

        self.system_status.system_ready_changed.connect(
            self._on_system_ready_changed
        )

    # =====================================================
    # Connections
    # =====================================================

    def connect_buttons(self):

        self.ui.CalibrationStart_PushButton.clicked.connect(
            self.start_calibration
        )

    def connect_camera_signals(self):

        self.camera_controller.calibration_progress.connect(
            self.update_progress
        )

        self.camera_controller.calibration_finished.connect(
            self.calibration_finished
        )

        self.camera_controller.calibration_failed.connect(
            self.calibration_failed
        )

        self.camera_controller.calibration_cancelled.connect(
            self.calibration_cancelled
        )

    # =====================================================
    # System status
    # =====================================================

    def system_is_ready(self):

        if self.system_status.SystemReady:
            return True

        dialog = PleaseConnectDialog(
            self.parent_window
        )

        dialog.exec()

        return False

    # =====================================================
    # Start calibration
    # =====================================================

    @Slot()
    def start_calibration(self):

        if self.calibration_running:
            return

        if not self.system_is_ready():
            return

        known_diameter = (
            self.ui.Calibration_DoubleSpinBox.value()
        )

        if known_diameter <= 0:
            return

        self.calibration_running = True

        # -------------------------------------------------
        # Calibration UI
        # -------------------------------------------------

        self.ui.CalibrationText_Label.setStyleSheet(
            """
                color: white;
                font-size: 40px;
            """
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            False
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            False
        )

        self.ui.Calibration_ProgressBar.setValue(0)

        # Start a fresh timeout for this attempt.
        self.calibration_timeout_timer.stop()
        self.calibration_timeout_timer.start()

        # -------------------------------------------------
        # Start calibration
        # -------------------------------------------------

        self.camera_controller.start_calibration(
            known_diameter
        )

    # =====================================================
    # Timeout
    # =====================================================

    @Slot()
    def _on_calibration_timeout(self):

        if not self.calibration_running:
            return

        # Request cancellation of the worker's current attempt.
        self.camera_controller.cancel_calibration()

        # Use the existing failure path and dialog.
        self.calibration_failed(
            "No valid camera measurement was obtained "
            "within 60 seconds."
        )

    # =====================================================
    # Progress
    # =====================================================

    @Slot(int)
    def update_progress(self, value):
        
        if not self.calibration_running:
            return
        
        if self.calibration_running and value > 0:
            # Give the next valid sample another 60 seconds.
            self.calibration_timeout_timer.start(self.CALIBRATION_TIMEOUT_MS)

        self.ui.Calibration_ProgressBar.setValue(value)
    

    # =====================================================
    # Successful calibration
    # =====================================================

    @Slot(float, float)
    def calibration_finished(
        self,
        coefficient,
        median_pixels
    ):

        if not self.calibration_running:
            return

        self.calibration_timeout_timer.stop()
        self.calibration_running = False

        self.ui.Calibration_ProgressBar.setValue(100)

        self.ui.CalibrationText_Label.setStyleSheet(
            "color: black;"
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            True
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            True
        )

        dialog = CalibrationCompleteDialog(
            self.parent_window
        )

        dialog.exec()

    # =====================================================
    # Calibration failure
    # =====================================================

    @Slot(str)
    def calibration_failed(self, message):

        was_running = self.calibration_running

        # Stop the timeout before processing the failure.
        self.calibration_timeout_timer.stop()
        self.calibration_running = False

        self.ui.Calibration_ProgressBar.setValue(0)

        self.ui.CalibrationText_Label.setStyleSheet(
            "color: black;"
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            True
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            True
        )

        if not was_running:
            return

        #print(f"[CALIBRATION] Failed: {message}")

        # Show the existing failure dialog exactly once
        # for this active attempt.
        dialog = CalibrationFailedDialog(
            self.parent_window
        )

        dialog.exec()

    # =====================================================
    # Calibration cancelled
    # =====================================================

    @Slot()
    def calibration_cancelled(self):

        self.calibration_timeout_timer.stop()

        self.calibration_running = False

        self.ui.Calibration_ProgressBar.setValue(0)

        self.ui.CalibrationText_Label.setStyleSheet(
            "color: black;"
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            True
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            True
        )

    # =====================================================
    # Disconnect handling
    # =====================================================

    @Slot(bool)
    def _on_system_ready_changed(self, ready):

        if ready:
            self.system_was_ready = True
            return

        if not self.system_was_ready:
            return

        self.system_was_ready = False

        if not self.calibration_running:
            return

        # Cancel the active attempt and its timeout.
        self.calibration_timeout_timer.stop()

        self.camera_controller.cancel_calibration()

        self.calibration_running = False

        self.ui.Calibration_ProgressBar.setValue(0)

        self.ui.CalibrationText_Label.setStyleSheet(
            "color: black;"
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            True
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            True
        )

        dialog = PleaseConnectDialog(
            self.parent_window
        )

        dialog.exec()

    # =====================================================
    # UI reset
    # =====================================================

    def reset_calibration_ui(self):

        self.calibration_timeout_timer.stop()
        self.calibration_running = False

        self.ui.Calibration_ProgressBar.setValue(0)

        self.ui.CalibrationText_Label.setStyleSheet(
            "color: black;"
        )

        self.ui.CalibrationStart_PushButton.setEnabled(
            True
        )

        self.ui.Calibration_DoubleSpinBox.setEnabled(
            True
        )
