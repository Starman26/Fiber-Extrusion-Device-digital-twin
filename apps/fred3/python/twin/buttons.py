"""The two permission buttons and the twin status line on the main page.

They are children of the main page widget (ui.A_MainPage) at fixed design coordinates (1920 x 1080), in the free
right half of the status bar next to the SYSTEM / CAMERA / ESP32 indicators (buttons stacked, status text at their
right). The whole page lives inside
python/scaling.py's ScaledWidget (a QGraphicsView that scales the page uniformly), so they scale with everything else.

    control_button   "Allow teleop / twin control"   remote setpoints (control.py)
    fault_button     "Allow fault injection"         physical faults (faults.py)
Both are checkable, start OFF on every run and stay disabled until the twin link is listening (runtime.py).
"""
from PySide6.QtCore import QObject, QRect, QTimer, Qt
from PySide6.QtWidgets import QLabel, QPushButton

# design coordinates (same frame as generated/ui_fred.py)
CONTROL_RECT = QRect(556, 112, 246, 29)
FAULT_RECT = QRect(556, 144, 246, 29)
STATUS_RECT = QRect(810, 112, 136, 61)

# Agency FB is the font of the GUI pictures; the others are fallbacks (the Pi usually has DejaVu Sans).
_FONT = '"Agency FB", "DejaVu Sans", "Segoe UI", "Arial", sans-serif'

_BUTTON_STYLE = """
QPushButton {
    background-color: #2e2e2e; color: #d8d8d8; border: 1px solid #5a5a5a; border-radius: 8px;
    font-family: %(font)s; font-size: 14px; font-weight: bold; padding: 0px 4px;
}
QPushButton:hover { border: 1px solid #a0a0a0; }
QPushButton:checked { background-color: %(on)s; color: #ffffff; border: 1px solid #ffffff; }
QPushButton:disabled { color: #6a6a6a; border: 1px solid #3a3a3a; }
"""


class TwinButtons(QObject):
    CONTROL_TEXT = "Allow teleop / twin control"
    FAULT_TEXT = "Allow fault injection"

    def __init__(self, page):
        super().__init__(page)
        self.status_source = None      # callable -> str, set by runtime.py

        self.control_button = QPushButton(self.CONTROL_TEXT, page)
        self.control_button.setObjectName("TwinControl_PushButton")
        self.control_button.setGeometry(CONTROL_RECT)
        self.control_button.setStyleSheet(_BUTTON_STYLE % {"on": "#1f7a3a", "font": _FONT})

        self.fault_button = QPushButton(self.FAULT_TEXT, page)
        self.fault_button.setObjectName("TwinFaults_PushButton")
        self.fault_button.setGeometry(FAULT_RECT)
        self.fault_button.setStyleSheet(_BUTTON_STYLE % {"on": "#b3541e", "font": _FONT})

        for button in (self.control_button, self.fault_button):
            button.setCheckable(True)
            button.setChecked(False)
            button.setEnabled(False)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip("Digital twin link is not running")
            button.raise_()
        self.control_button.toggled.connect(
            lambda on: self.control_button.setText("Teleop / twin control: ON" if on else self.CONTROL_TEXT))
        self.fault_button.toggled.connect(
            lambda on: self.fault_button.setText("Fault injection: ON" if on else self.FAULT_TEXT))

        self.status_label = QLabel("twin: off", page)
        self.status_label.setObjectName("TwinStatus_Label")
        self.status_label.setGeometry(STATUS_RECT)
        self.status_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.status_label.setStyleSheet("QLabel { color: #b8b8b8; background: transparent; font-family: %s; "
                                        "font-size: 12px; padding-left: 2px; }" % _FONT)
        self.status_label.raise_()

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def enable(self, control_tip, fault_tip):
        """Called by runtime.py once the twin link is listening."""
        self.control_button.setEnabled(True)
        self.control_button.setToolTip(control_tip)
        self.fault_button.setEnabled(True)
        self.fault_button.setToolTip(fault_tip)
        self.refresh()

    def refresh(self):
        if self.status_source is None:
            return
        try:
            self.status_label.setText(self.status_source())
        except Exception:
            pass
