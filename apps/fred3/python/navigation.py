from PySide6.QtCore import QObject, Signal

from PySide6.QtWidgets import QDialog

from python.dialogs.calibration_confirmation import (
    CalibrationConfirmationDialog
)


class NavigationManager(QObject):

    page_changed = Signal(int)
    
    MAIN_PAGE = 0
    INFO_PAGE = 1
    CALIBRATION_PAGE = 2
    

    def __init__(
        self,
        ui,
        main_page,
        calibration_page,
        parent_window
    ):
        super().__init__()

        self.ui = ui
        self.main_page = main_page
        self.calibration_page = calibration_page
        self.parent_window = parent_window

        self.current_page = self.MAIN_PAGE

        self.ui.stackedWidget.setCurrentIndex(
            self.MAIN_PAGE
        )

        self.connect_buttons()

    # ---------------------------------------------------------
    # Connections
    # ---------------------------------------------------------

    def connect_buttons(self):

        self.ui.Calibration_PushButton.clicked.connect(
            self.go_to_calibration
        )

        self.ui.Info_PushButton.clicked.connect(
            self.go_to_info
        )

        self.ui.CalibrationBack_PushButton.clicked.connect(
            self.go_to_main
        )

        self.ui.InfoBack_PushButton.clicked.connect(
            self.go_to_main
        )

    # ---------------------------------------------------------
    # Navigation
    # ---------------------------------------------------------

    def go_to_main(self):

        self.set_page(
            self.MAIN_PAGE
        )

    def go_to_info(self):

        self.set_page(
            self.INFO_PAGE
        )

    def go_to_calibration(self):

        dialog = CalibrationConfirmationDialog(
            self.parent_window
        )

        result = dialog.exec()

        if result != QDialog.Accepted:
            return

        # User confirmed calibration.
        self.main_page.stop_all_controls()
        self.main_page.reset_state()

        self.set_page(
            self.CALIBRATION_PAGE
        )

    # ---------------------------------------------------------
    # Page switching
    # ---------------------------------------------------------

    
    def set_page(self, page):

        # Never navigate away while calibration is active.
        if (
            self.calibration_page.calibration_running
            and page != self.CALIBRATION_PAGE
        ):
            return

        if page == self.current_page:
            return

        self.ui.stackedWidget.setCurrentIndex(page)

        self.current_page = page

        self.page_changed.emit(page)