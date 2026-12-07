from PySide6.QtCore import QObject, Signal, QTimer

from python.resources import set_stylesheet_image

from python.hardware.camera_detector import CameraDetector
from python.hardware.esp32_detector import ESP32Detector


class SystemStatusController(QObject):

    system_ready_changed = Signal(bool)

    def __init__(self, ui):
        super().__init__()

        self.ui = ui

        # =====================================================
        # Hardware status
        # =====================================================

        self.StatusESP32 = False
        self.StatusCamera = False
        self.SystemReady = False

        # =====================================================
        # Hardware monitoring timer
        # =====================================================

        self.hardware_check_timer = QTimer(self)

        self.hardware_check_timer.setInterval(
            1000
        )

        self.hardware_check_timer.timeout.connect(
            self.check_hardware
        )

        # =====================================================
        # Initial hardware check
        # =====================================================

        self.check_hardware()

        # =====================================================
        # Start continuous monitoring
        # =====================================================

        self.hardware_check_timer.start()

    # =========================================================
    # HARDWARE CHECK
    # =========================================================

    def check_hardware(self):

        camera_connected = (
            CameraDetector.is_connected()
        )

        esp32_connected = (
            ESP32Detector.is_connected()
        )

        self.update_camera_status(
            camera_connected
        )

        self.update_esp32_status(
            esp32_connected
        )

    # =========================================================
    # CAMERA
    # =========================================================

    def update_camera_status(self, connected):

        connected = bool(connected)

        if connected == self.StatusCamera:
            return

        self.StatusCamera = connected

        self.update_system_ready()

        self.update_visuals()

    # =========================================================
    # ESP32
    # =========================================================

    def update_esp32_status(self, connected):

        connected = bool(connected)

        if connected == self.StatusESP32:
            return

        self.StatusESP32 = connected

        self.update_system_ready()

        self.update_visuals()

    # =========================================================
    # SYSTEM READY
    # =========================================================

    def update_system_ready(self):

        new_status = (
            self.StatusESP32
            and self.StatusCamera
        )

        if new_status == self.SystemReady:
            return

        self.SystemReady = new_status

        self.system_ready_changed.emit(
            self.SystemReady
        )

    # =========================================================
    # VISUALS
    # =========================================================

    def update_visuals(self):

        # -----------------------------------------------------
        # ESP32
        # -----------------------------------------------------

        if self.StatusESP32:

            set_stylesheet_image(
                self.ui.StatusESP32_Label,
                "SatusESP32_Ready.png"
            )

        else:

            set_stylesheet_image(
                self.ui.StatusESP32_Label,
                "SatusESP32_Down.png"
            )

        # -----------------------------------------------------
        # Camera
        # -----------------------------------------------------

        if self.StatusCamera:

            set_stylesheet_image(
                self.ui.StatusCamera_Label,
                "StatusCamera_Ready.png"
            )

        else:

            set_stylesheet_image(
                self.ui.StatusCamera_Label,
                "StatusCamera_Down.png"
            )

        # -----------------------------------------------------
        # Overall system
        # -----------------------------------------------------

        if self.SystemReady:

            set_stylesheet_image(
                self.ui.SystemStatus_Label,
                "SystemStatus_Ready.png"
            )

        else:

            set_stylesheet_image(
                self.ui.SystemStatus_Label,
                "SystemStatus_Down.png"
            )
