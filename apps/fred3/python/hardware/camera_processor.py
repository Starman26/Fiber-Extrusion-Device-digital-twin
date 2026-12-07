import cv2
import numpy as np
import time
from collections import deque

# --- twin --- optional: our fiber width model (python/twin/camera_measure.py)
try:
    from python.twin import camera_measure as twin_camera
except Exception as exc:
    twin_camera = None
    print("[camera] twin width model unavailable: %s" % exc)
# --- twin end ---


class CameraProcessor:

    # =========================================================
    # CAMERA / MEASUREMENT SETTINGS
    # =========================================================

    DIAMETER_COEFFICIENT = 0.0105966

    MEDIAN_WINDOW = 7
    EMA_ALPHA = 0.3

    MIN_VALID_PIXELS = 5
    MAX_PIXEL_JUMP = 150

    NO_DETECTION_TIMEOUT = 2.0

    FRAME_WIDTH = 640
    FRAME_HEIGHT = 480

    # =========================================================

    def __init__(self, camera_path):

        self.camera_path = camera_path

        self.pixel_buffer = deque(
            maxlen=self.MEDIAN_WINDOW
        )

        self.ema_pixel_value = None
        self.last_valid_pixel = None
        self.last_detection_time = time.time()

        self.raw_frame = None
        self.gaussian_frame = None
        self.binary_frame = None
        self.scan_frame = None

        self.diameter_mm = 0.0
        self.filtered_pixel_diameter = None
        self.measurement_valid = False

        self.running = False
        self.cap = None

    # =========================================================
    # PREPROCESSING
    # =========================================================

    def preprocess(self, frame):

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        gaussian = cv2.GaussianBlur(
            gray,
            (5, 5),
            0
        )

        _, binary = cv2.threshold(
            gaussian,
            100,
            255,
            cv2.THRESH_BINARY
        )

        return gray, gaussian, binary

    # =========================================================
    # DIAMETER MEASUREMENT
    # =========================================================

    def measure_diameter(self, binary):

        h, w = binary.shape

        center_y = h // 2

        scan_half_height = 30
        scan_step = 4

        centers = []
        widths = []

        overlay_points = []

        for y in range(
            center_y - scan_half_height,
            center_y + scan_half_height,
            scan_step
        ):

            row = binary[y]

            white_pixels = np.where(
                row > 0
            )[0]

            if len(white_pixels) < 2:
                continue

            groups = np.split(
                white_pixels,
                np.where(
                    np.diff(white_pixels) > 1
                )[0] + 1
            )

            largest_group = max(
                groups,
                key=len
            )

            left_edge = largest_group[0]
            right_edge = largest_group[-1]

            width = right_edge - left_edge

            center_x = (
                left_edge +
                right_edge
            ) / 2

            centers.append(
                (center_x, y)
            )

            widths.append(width)

            overlay_points.append(
                (
                    left_edge,
                    right_edge,
                    y
                )
            )

        if len(centers) < 3:
            return None, None

        centers = np.array(centers)

        x = centers[:, 0]
        y = centers[:, 1]

        fit = np.polyfit(
            y,
            x,
            1
        )

        slope = fit[0]

        angle = np.arctan(slope)

        measured_width = np.median(
            widths
        )

        corrected_width = (
            measured_width *
            np.cos(angle)
        )

        return (
            corrected_width,
            overlay_points
        )

    # =========================================================
    # VALIDATION
    # =========================================================

    def is_measurement_valid(
        self,
        pixel_value
    ):

        if pixel_value is None:
            return False

        if pixel_value < self.MIN_VALID_PIXELS:
            return False

        if self.last_valid_pixel is not None:

            jump = abs(
                pixel_value -
                self.last_valid_pixel
            )

            if jump > self.MAX_PIXEL_JUMP:
                return False

        self.last_valid_pixel = pixel_value
        self.last_detection_time = time.time()

        return True

    # =========================================================
    # MEDIAN FILTER
    # =========================================================

    def median_filter(self, value):

        self.pixel_buffer.append(value)

        return np.median(
            self.pixel_buffer
        )

    # =========================================================
    # EMA FILTER
    # =========================================================

    def ema_filter(self, value):

        if self.ema_pixel_value is None:

            self.ema_pixel_value = value

        else:

            self.ema_pixel_value = (
                self.EMA_ALPHA * value
                +
                (1 - self.EMA_ALPHA)
                * self.ema_pixel_value
            )

        return self.ema_pixel_value

    # =========================================================
    # START
    # =========================================================

    def reset_measurement_filters(self):
            self.pixel_buffer.clear()
            self.ema_pixel_value = None
            self.last_valid_pixel = None
            self.filtered_pixel_diameter = None
            self.measurement_valid = False
            # --- twin ---
            if twin_camera is not None:
                twin_camera.reset(self)
            # --- twin end ---
    
    
    def start(self):

        self.cap = cv2.VideoCapture(
            self.camera_path,
            cv2.CAP_V4L2
            if isinstance(self.camera_path, str)
            else cv2.CAP_ANY
        )

        if not self.cap.isOpened():

            self.cap.release()
            self.cap = None

            return False

        self.cap.set(
            cv2.CAP_PROP_BUFFERSIZE,
            1
        )

        self.cap.set(
            cv2.CAP_PROP_FRAME_WIDTH,
            self.FRAME_WIDTH
        )

        self.cap.set(
            cv2.CAP_PROP_FRAME_HEIGHT,
            self.FRAME_HEIGHT
        )

        self.running = True

        return True

    # =========================================================
    # PROCESS ONE FRAME
    # =========================================================

    def process_frame(self):

        # --- twin --- our width model measures the frame when it is enabled (CAMERA_METHOD, CAMERA_TWIN)
        if twin_camera is not None and twin_camera.ACTIVE:
            return twin_camera.process_frame(self)
        # --- twin end ---

        if not self.running:
            return False

        ret, frame = self.cap.read()

        if not ret:
            return False

        # Preserve original crop
        h, _, _ = frame.shape

        frame = frame[
            h // 4:
            3 * h // 4,
            :
        ]

        # Raw image
        self.raw_frame = frame.copy()

        # Preprocessing
        (
            gray,
            gaussian,
            binary
        ) = self.preprocess(frame)

        # Gaussian image
        self.gaussian_frame = gaussian.copy()

        # Binary image
        self.binary_frame = binary.copy()

        # Diameter measurement
        (
            pixel_diameter,
            overlay_points
        ) = self.measure_diameter(
            binary
        )

        # Scan overlay
        scan_frame = cv2.cvtColor(
            binary,
            cv2.COLOR_GRAY2BGR
        )

        if overlay_points is not None:

            for (
                left_edge,
                right_edge,
                y
            ) in overlay_points:

                cv2.line(
                    scan_frame,
                    (left_edge, y),
                    (right_edge, y),
                    (0, 255, 0),
                    1
                )

        self.scan_frame = scan_frame

        # Validation
        if not self.is_measurement_valid(
            pixel_diameter
        ):

            self.measurement_valid = False

            # print(
            #     f"[CAMERA DIAMETER] INVALID measurement: "
            #     f"{pixel_diameter}"
            # )

            return True

        # Filtering
        
        pixel_diameter = self.median_filter(pixel_diameter)
        pixel_diameter = self.ema_filter(pixel_diameter)

        self.filtered_pixel_diameter = pixel_diameter

        self.diameter_mm = (
            pixel_diameter * self.DIAMETER_COEFFICIENT
        )

        # print(
        #     f"[CAMERA DIAMETER] "
        #     f"pixels={pixel_diameter:.2f} | "
        #     f"coefficient={self.DIAMETER_COEFFICIENT:.7f} | "
        #     f"diameter={self.diameter_mm:.4f} mm"
        # )

        self.measurement_valid = True

        return True

    # =========================================================
    # STOP
    # =========================================================

    
    
    
    def stop(self):

        self.running = False

        if self.cap is not None:

            self.cap.release()

            self.cap = None
