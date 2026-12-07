from pathlib import Path

from PySide6.QtWidgets import QDialog

from python.resources import replace_image_paths

from generated.CalibrationComplete_Message import Ui_CalibrationComplete_Dialog

BASE_DIR = Path(__file__).resolve().parents[2]
IMAGE_DIR = BASE_DIR / "images"

class CalibrationCompleteDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)


        self.ui = Ui_CalibrationComplete_Dialog()
        self.ui.setupUi(self)
        
                # Fix relative image paths
        replace_image_paths(self)
        
                # Make sure the dialog is modal
        self.setModal(True)
        
        # Connect buttons
        
        self.ui.CalibrationComplete_OK_PushButton.clicked.connect(
            self.reject
        )