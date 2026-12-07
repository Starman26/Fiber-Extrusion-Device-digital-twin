import sys

# --- twin --- digital twin runtime (recorder, twin link, teleop, fault injection, fake hardware)
from python.twin.runtime import TwinRuntime, fake_requested
# --- twin end ---

from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from python.data.data_manager import DataManager

from generated.ui_fred import Ui_MainWindow

from python.resources import replace_image_paths
from python.scaling import ScaledWidget
from python.navigation import NavigationManager
from PySide6.QtWidgets import QApplication, QMainWindow, QDialog
from python.dialogs.exit_confirmation import ExitConfirmationDialog
from python.system_status import SystemStatusController


from python.pages.main_page import MainPageController
from python.pages.calibration_page import CalibrationPageController
from python.hardware.camera_controller import CameraController

from python.communication.serial_manager import SerialManager
from python.communication.command_manager import CommandManager



class FrEDWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        # Load Designer UI
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # Fix IMAGE_PATH references
        replace_image_paths(self)
        
        self.system_status = SystemStatusController(self.ui)
        
        self.serial_manager = SerialManager()
        self.command_manager = CommandManager(self.serial_manager)
        
        self.serial_manager.start()
        
        self.data_manager = DataManager()


        # -------------------------------------------------
        # Camera controller
        # -------------------------------------------------

        self.camera_controller = CameraController(
            self.ui,
            self.ui,
            self
        )


        # -------------------------------------------------
        # Main page controller
        # -------------------------------------------------

        self.main_page = MainPageController(
            self.ui,
            self.system_status,
            self.command_manager,
            self.data_manager,
            self.camera_controller,
            self
        )


        # -------------------------------------------------
        # Calibration page controller
        # -------------------------------------------------

        self.calibration_page = CalibrationPageController(
            self.ui,
            self.system_status,
            self.camera_controller,
            self
        )


        # -------------------------------------------------
        # Navigation
        # -------------------------------------------------

        self.navigation = NavigationManager(
            self.ui,
            self.main_page,
            self.calibration_page,
            self
        )
        
        self.navigation.page_changed.connect(
            self.on_page_changed
        )
        
        
        # ==========================================
        # STARTUP STATE
        # ==========================================

        # Always boot to the Main Page.
        #self.ui.stackedWidget.setCurrentIndex(0)

        # ==========================================
        # IMAGE PATHS
        # ==========================================

        

        # Remove the UI from the QMainWindow's central area.
        original_ui = self.centralWidget()

        # Create scaling container
        self.scaled_widget = ScaledWidget(original_ui)

        self._fred_scaled_widget = self.scaled_widget

        #original_ui._fred_scaled_widget = self.scaled_widget

        # Put scaling container into the main window.
        self.setCentralWidget(self.scaled_widget)

        # Window limits
        self.setMinimumSize(1280, 760)
        self.setMaximumSize(1920, 1080)
        self.resize(1600, 943)
    
    def on_page_changed(self, page):
            
        if page == NavigationManager.MAIN_PAGE:
            self.camera_controller.set_page("MAIN")

        elif page == NavigationManager.CALIBRATION_PAGE:
            self.camera_controller.set_page("CALIBRATION")

        else:
            self.camera_controller.set_page("NONE")
            
            
    def closeEvent(self, event):

        dialog = ExitConfirmationDialog(self)

        if dialog.exec() == QDialog.Accepted:
                
                # Stop every ESP32 actuator/control loop.
            self.main_page.stop_all_controls()

            # Stop camera processing.
            self.camera_controller.stop()

            # Stop serial communication and heartbeat.
            self.serial_manager.stop()

            event.accept()

        else:

            event.ignore()


def main():

    # --- twin --- `python main.py --fake` (or FRED3_FAKE=1) runs with a simulated ESP32, camera and IG.
    fake = fake_requested(sys.argv)
    argv = [a for a in sys.argv if a != "--fake"]
    # --- twin end ---

    app = QApplication(argv)

    # --- twin --- created before the window: fake hardware, session recorder, IG, camera model
    twin = TwinRuntime(fake=fake)
    # --- twin end ---

    window = FrEDWindow()

    # --- twin --- recorder started, twin link (port 5555), the two buttons wired
    twin.attach(window)
    # --- twin end ---

    window.show()

    exit_code = app.exec()

    # --- twin --- fault cleared, session CSV and streams closed
    twin.shutdown()
    # --- twin end ---

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
