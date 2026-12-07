from pathlib import Path

from PySide6.QtWidgets import QDialog

from generated.ExitConfirmation_Message import Ui_ExitConfirmation_Dialog
from python.resources import replace_image_paths


BASE_DIR = Path(__file__).resolve().parents[2]
IMAGE_DIR = BASE_DIR / "images"


class ExitConfirmationDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.ui = Ui_ExitConfirmation_Dialog()
        self.ui.setupUi(self)

        # Fix relative image paths
        replace_image_paths(self)

        # Make sure the dialog is modal
        self.setModal(True)

        # Connect buttons
        self.ui.ExitConfirmation_EXIT_PushButton.clicked.connect(
            self.accept
        )

        self.ui.ExitConfirmation_CANCEL_PushButton.clicked.connect(
            self.reject
        )