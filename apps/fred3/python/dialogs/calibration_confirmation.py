from pathlib import Path

from PySide6.QtWidgets import QDialog

from generated.CalibrationConfirmation_Message import Ui_CalibrationConfirmation_Dialog
from python.resources import replace_image_paths


BASE_DIR = Path(__file__).resolve().parents[2]
IMAGE_DIR = BASE_DIR / "images"


class CalibrationConfirmationDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.ui = Ui_CalibrationConfirmation_Dialog()
        self.ui.setupUi(self)

        # Fix relative image paths
        replace_image_paths(self)

        # Make sure the dialog is modal
        self.setModal(True)

        # Connect buttons
        self.ui.CalibrationConfirmation_YES_PushButton.clicked.connect(
            self.accept
        )

        self.ui.CalibrationConfirmation_NO_PushButton.clicked.connect(
            self.reject
        )