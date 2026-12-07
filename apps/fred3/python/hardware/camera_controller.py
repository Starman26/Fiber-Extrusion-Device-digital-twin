import cv2

import numpy as np

from PySide6.QtCore import (
    QObject,
    QTimer,
    QThread,
    Qt,
    Signal,
    Slot,
)

from PySide6.QtGui import (
    QImage,
    QPixmap,
)

from python.hardware.camera_processor import CameraProcessor
from python.hardware.camera_detector import CameraDetector


class CameraWorker(QObject):

    calibration_progress = Signal(int)
    calibration_finished = Signal(float, float)
    calibration_failed = Signal(str)
    calibration_cancelled = Signal()
    
    
    def __init__(self):
        super().__init__()

        self.processor = None
        self.camera_path = None

        self.running = False

        self.process_timer = None
        self.reconnect_timer = None


        self.calibration_running = False
        self.calibration_cancel_requested = False
        self.calibration_known_diameter = 0.0
        self.calibration_samples = []
        self.calibration_sample_count = 50

    @Slot()
    def start(self):

        self.running = True

        # -------------------------------------------------
        # Timer for normal frame processing
        # -------------------------------------------------

        self.process_timer = QTimer(self)
        self.process_timer.setInterval(1)
        self.process_timer.timeout.connect(
            self.process_frame
        )

        # -------------------------------------------------
        # Timer for camera discovery / reconnection
        # -------------------------------------------------

        self.reconnect_timer = QTimer(self)
        self.reconnect_timer.setInterval(500)
        self.reconnect_timer.timeout.connect(
            self.check_camera
        )

        # Try immediately at startup.
        self.check_camera()

        self.process_timer.start()
        self.reconnect_timer.start()

    # -----------------------------------------------------
    # Camera discovery
    # -----------------------------------------------------

    @Slot()
    def check_camera(self):

        if not self.running:
            return

        camera_path = CameraDetector.find_video_device()

        # -------------------------------------------------
        # Camera is not connected
        # -------------------------------------------------

        if camera_path is None:

            if self.processor is not None:

                self.processor.stop()

                self.processor = None

            self.camera_path = None

            return

        # -------------------------------------------------
        # Camera is already open on the correct node
        # -------------------------------------------------

        if (
            self.processor is not None
            and self.processor.running
            and self.camera_path == camera_path
        ):

            return

        # -------------------------------------------------
        # Camera appeared or its video node changed
        # -------------------------------------------------

        if self.processor is not None:

            self.processor.stop()

        self.processor = CameraProcessor(
            camera_path
        )

        self.camera_path = camera_path

        if not self.processor.start():

            self.processor = None
            self.camera_path = None

    # -----------------------------------------------------
    # Frame processing
    # -----------------------------------------------------

    
    @Slot()
    def process_frame(self):

        if not self.running:
            return

        if self.processor is None:
            return

        if not self.processor.running:
            return

        success = self.processor.process_frame()

        if not success:

            self.processor.stop()
            self.processor = None
            self.camera_path = None

            if self.calibration_running:
                self.calibration_running = False
                self.calibration_cancel_requested = False
                self.calibration_samples = []
                self.calibration_failed.emit(
                    "Camera disconnected during calibration."
                )

            return

        # -------------------------------------------------
        # Calibration
        # -------------------------------------------------

        if not self.calibration_running:
            return

        # User/system requested cancellation.
        if self.calibration_cancel_requested:

            self.calibration_running = False
            self.calibration_cancel_requested = False
            self.calibration_samples = []

            self.calibration_cancelled.emit()

            return

        # Camera must still exist.
        if self.processor is None:
            self.calibration_running = False
            self.calibration_samples = []

            self.calibration_failed.emit(
                "Camera disconnected during calibration."
            )

            return

        # Only accept valid diameter measurements.
        if not self.processor.measurement_valid:
            return

        pixel_diameter = self.processor.filtered_pixel_diameter

        if pixel_diameter is None:
            return

        if pixel_diameter <= 0:
            return

        self.calibration_samples.append(
            float(pixel_diameter)
        )

        sample_count = len(self.calibration_samples)

        progress = int(
            100 * sample_count / self.calibration_sample_count
        )

        self.calibration_progress.emit(progress)

        # -------------------------------------------------
        # Calibration complete
        # -------------------------------------------------

        if sample_count < self.calibration_sample_count:
            return

        median_pixels = float(
            np.median(self.calibration_samples)
        )

        if median_pixels <= 0:
            self.calibration_running = False
            self.calibration_samples = []

            self.calibration_failed.emit(
                "Calibration produced an invalid pixel measurement."
            )

            return

        new_coefficient = (
            self.calibration_known_diameter
            / median_pixels
        )

        # Update the class-wide coefficient so newly
        # created CameraProcessor instances also use it.
        CameraProcessor.DIAMETER_COEFFICIENT = (
            new_coefficient
        )

        # Explicitly update the currently active processor.
        self.processor.DIAMETER_COEFFICIENT = (
            new_coefficient
        )

        self.calibration_running = False
        self.calibration_cancel_requested = False
        self.calibration_samples = []

        self.calibration_progress.emit(100)

        self.calibration_finished.emit(
            new_coefficient,
            median_pixels
        )
    
    

    # -----------------------------------------------------
    # Shutdown
    # -----------------------------------------------------

    @Slot()
    def stop(self):

        self.running = False

        if self.process_timer is not None:
            self.process_timer.stop()

        if self.reconnect_timer is not None:
            self.reconnect_timer.stop()

        if self.processor is not None:

            self.processor.stop()

            self.processor = None

        self.camera_path = None


    @Slot(float)
    def start_calibration(self, known_diameter):
    
        if self.calibration_running:
            return
    
        if self.processor is None:
            self.calibration_failed.emit(
                "Camera is not connected."
            )
            return
    
        if not self.processor.running:
            self.calibration_failed.emit(
                "Camera is not running."
            )
            return
    
        if known_diameter <= 0:
            self.calibration_failed.emit(
                "Invalid calibration diameter."
            )
            return
    
        self.calibration_running = True
        self.calibration_cancel_requested = False
        self.calibration_known_diameter = known_diameter
        self.calibration_samples = []
    
        self.processor.reset_measurement_filters()
    
        self.calibration_progress.emit(0)
        
    
    
    
    @Slot()
    def cancel_calibration(self):
    
        if not self.calibration_running:
            return
    
        self.calibration_cancel_requested = True


class CameraController(QObject):

    stop_requested = Signal()
    calibration_requested = Signal(float)
    calibration_cancel_requested = Signal()

    calibration_progress = Signal(int)
    calibration_finished = Signal(float, float)
    calibration_failed = Signal(str)
    calibration_cancelled = Signal()

    stop_requested = Signal()

    def __init__(
        self,
        main_ui,
        calibration_ui,
        parent=None
    ):
        super().__init__(parent)

        self.main_ui = main_ui
        self.calibration_ui = calibration_ui

        self.current_page = "MAIN"

        # -------------------------------------------------
        # Camera worker thread
        # -------------------------------------------------

        self.worker = CameraWorker()

        self.thread = QThread(self)

        self.worker.moveToThread(
            self.thread
        )

        self.thread.started.connect(
            self.worker.start
        )

        self.stop_requested.connect(
            self.worker.stop
        )

        self.calibration_requested.connect(
            self.worker.start_calibration
        )

        self.calibration_cancel_requested.connect(
            self.worker.cancel_calibration
        )

        self.thread.finished.connect(
            self.worker.deleteLater
        )

        self.worker.calibration_progress.connect(
            self._on_calibration_progress
        )

        self.worker.calibration_finished.connect(
            self._on_calibration_finished
        )

        self.worker.calibration_failed.connect(
            self._on_calibration_failed
        )

        self.worker.calibration_cancelled.connect(
            self._on_calibration_cancelled
        )

        self.thread.start()

        # -------------------------------------------------
        # GUI display timer
        # -------------------------------------------------

        self.display_timer = QTimer(self)

        self.display_timer.setInterval(66)

        self.display_timer.timeout.connect(
            self.update_camera_labels
        )

        self.display_timer.start()

    # -----------------------------------------------------
    # Page selection
    # -----------------------------------------------------

    def set_page(self, page):

        self.current_page = page

    # -----------------------------------------------------
    # GUI update
    # -----------------------------------------------------

    def get_diameter_mm(self):
        return float(self.worker.processor.diameter_mm)
    
    @Slot()
    def update_camera_labels(self):

        if self.current_page == "MAIN":

            self.update_main_page()

        elif self.current_page == "CALIBRATION":

            self.update_calibration_page()

        else:

            # INFO or another page:
            #
            # Camera processing continues in the
            # worker thread, but we don't render
            # frames that aren't visible.
            return

    # -----------------------------------------------------
    # Main page
    # -----------------------------------------------------

    def update_main_page(self):

        processor = self.worker.processor

        if processor is None:
            self.clear_main_page()
            return

        self.set_frame(
            self.main_ui.RawCam_Label,
            processor.raw_frame
        )

        self.set_frame(
            self.main_ui.GaussianCam_Label,
            processor.gaussian_frame
        )

        self.set_frame(
            self.main_ui.BinaryCam_Label,
            processor.binary_frame
        )

        self.set_frame(
            self.main_ui.ScanCam_Label,
            processor.scan_frame
        )

    # -----------------------------------------------------
    # Calibration page
    # -----------------------------------------------------

    def update_calibration_page(self):

        processor = self.worker.processor

        if processor is None:
            self.clear_calibration_page()
            return

        self.set_frame(
            self.calibration_ui.RawCam_Label_2,
            processor.raw_frame
        )

        self.set_frame(
            self.calibration_ui.GaussianCam_Label_2,
            processor.gaussian_frame
        )

        self.set_frame(
            self.calibration_ui.BinaryCam_Label_2,
            processor.binary_frame
        )

        self.set_frame(
            self.calibration_ui.ScanCam_Label_2,
            processor.scan_frame
        )

    # -----------------------------------------------------
    # Clear GUI frames
    # -----------------------------------------------------

    def clear_main_page(self):

        self.main_ui.RawCam_Label.clear()
        self.main_ui.GaussianCam_Label.clear()
        self.main_ui.BinaryCam_Label.clear()
        self.main_ui.ScanCam_Label.clear()

    def clear_calibration_page(self):

        self.calibration_ui.RawCam_Label_2.clear()
        self.calibration_ui.GaussianCam_Label_2.clear()
        self.calibration_ui.BinaryCam_Label_2.clear()
        self.calibration_ui.ScanCam_Label_2.clear()

    # -----------------------------------------------------
    # OpenCV → Qt
    # -----------------------------------------------------

    @staticmethod
    def set_frame(label, frame):

        if frame is None:

            label.clear()

            return

        if len(frame.shape) == 2:

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_GRAY2RGB
            )

        else:

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

        height, width, channels = rgb.shape

        bytes_per_line = channels * width

        image = QImage(
            rgb.data,
            width,
            height,
            bytes_per_line,
            QImage.Format_RGB888
        ).copy()

        pixmap = QPixmap.fromImage(image)

        label.setPixmap(
            pixmap.scaled(
                label.size(),
                Qt.KeepAspectRatio,
                Qt.FastTransformation
            )
        )

    # -----------------------------------------------------
    # Shutdown
    # -----------------------------------------------------

    
    def start_calibration(self, known_diameter):

        self.calibration_requested.emit(
            float(known_diameter)
        )


    def cancel_calibration(self):

        self.calibration_cancel_requested.emit()


    @Slot(int)
    def _on_calibration_progress(self, value):

        self.calibration_progress.emit(value)


    @Slot(float, float)
    def _on_calibration_finished(
        self,
        coefficient,
        median_pixels
    ):

        self.calibration_finished.emit(
            coefficient,
            median_pixels
        )


    @Slot(str)
    def _on_calibration_failed(self, message):

        self.calibration_failed.emit(message)


    @Slot()
    def _on_calibration_cancelled(self):

        self.calibration_cancelled.emit()
    
    
    
    def stop(self):

        # Stop GUI rendering first.
        self.display_timer.stop()

        # Tell the worker to shut itself down.
        self.stop_requested.emit()

        # Stop the worker thread.
        self.thread.quit()
        self.thread.wait()
