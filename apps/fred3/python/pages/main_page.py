from dataclasses import dataclass
from enum import Enum

from python.dialogs.csv_saved import CSVSavedDialog
from python.dialogs.csv_failed import CSVFailedDialog
from PySide6.QtWidgets import QFileDialog

from PySide6.QtCore import QObject, QSignalBlocker, QTimer
from PySide6.QtCore import SIGNAL

from python.dialogs.please_connect import PleaseConnectDialog
from python.data.data_manager import DataManager
from python.graphs.experiment_graph import ExperimentGraph

# --- twin --- the two permission buttons (teleop / twin control, fault injection)
from python.twin.buttons import TwinButtons
# --- twin end ---

from python.resources import (
    set_stylesheet_property,
    set_stylesheet_image,
)

class DiameterMode(Enum):

    OPEN_LOOP = 0
    CLOSED_LOOP = 1

class TemperatureMode(Enum):
    OPEN_LOOP = 0
    CLOSED_LOOP = 1


class SpoolerMode(Enum):
    OPEN_LOOP = 0
    CLOSED_LOOP = 1


@dataclass
class MainPageState:

    extruder_motor_active: bool = False
    fans_active: bool = False

    diameter_mode: DiameterMode = DiameterMode.OPEN_LOOP
    diameter_control_active: bool = False

    temperature_mode: TemperatureMode = TemperatureMode.OPEN_LOOP
    temperature_play_active: bool = False
    temperature_pwm_active: bool = False

    spooler_mode: SpoolerMode = SpoolerMode.OPEN_LOOP
    spooler_play_active: bool = False
    spooler_pwm_active: bool = False



class MainPageController(QObject):

    
    def __init__(self, ui, system_status, command_manager, data_manager, camera_controller, parent_window):
        super().__init__()

        self.ui = ui
        self.system_status = system_status
        self.command_manager = command_manager
        self.data_manager = data_manager
        self.camera_controller = camera_controller
        self.parent_window = parent_window

        self.command_manager.serial_manager.set_data_manager(
            self.data_manager
        )
        
        self.command_manager.serial_manager.status_received.connect(
            self._on_status_received
        )
        
        # Live ESP32 telemetry
        self.actual_rpm = 0.0
        self.actual_diameter = 0.0
        self.actual_temperature = 0.0

        self.target_rpm = 0.0
        self.target_diameter = 0.0
        self.target_temperature = 0.0

        self.heat_duty = 0
        self.motor_duty = 0
        self.fan_duty = 0

        self.temperature_control_active = False
        self.motor_control_active = False
        self.diameter_control_active = False
        self.communication_fault = False
        
        self.configuration_dirty = False

        # Graph state
        self.graph_experiment_id = None

        self.state = MainPageState()
        
        self.manual_spooler_rpm = self.ui.Spooler_DoubleSpinBox.value()
        
        self.configuration_widgets = [
            self.ui.Extruder_DoubleSpinBox,
            self.ui.Fans_SpinBox,

            self.ui.Temp_SpinBox,
            self.ui.TempPWM_SpinBox,
            self.ui.TempKp_DoubleSpinBox,
            self.ui.TempKi_DoubleSpinBox,
            self.ui.TempKd_DoubleSpinBox,

            self.ui.Spooler_DoubleSpinBox,
            self.ui.SpoolerPWM_SpinBox,
            self.ui.SpoolerKp_DoubleSpinBox,
            self.ui.SpoolerKi_DoubleSpinBox,
            self.ui.SpoolerKd_DoubleSpinBox,

            self.ui.Diameter_DoubleSpinBox,
            self.ui.DiameterKp_DoubleSpinBox,
            self.ui.DiameterKi_DoubleSpinBox,
            self.ui.DiameterKd_DoubleSpinBox,
        ]
        
        self.configuration_timer = QTimer(self)
        self.configuration_timer.setInterval(100)
        self.configuration_timer.timeout.connect(
            self._sync_active_configuration
        )
        self.configuration_timer.start()


        self.diameter_measurement_timer = QTimer(self)
        self.diameter_measurement_timer.setInterval(100)
        self.diameter_measurement_timer.timeout.connect(
            self._update_camera_diameter
        )
        self.diameter_measurement_timer.start()
        
        
        self.system_was_ready = self.system_status.SystemReady

        self.system_status.system_ready_changed.connect(
            self._on_system_ready_changed
        )
        
        self.connect_buttons()
        self.connect_configuration_signals()

        # --- twin --- two checkable buttons + status line in the status bar of the main page.
        # They start OFF and disabled; python/twin/runtime.py wires and enables them.
        self.twin_buttons = TwinButtons(self.ui.A_MainPage)
        # --- twin end ---

        self._setup_graphs()
        self._setup_graph_timer()

        self.update_all_visuals()

    
        
        # print(
        #     "[FAN BUTTON CONFIG]",
        #     "autoRepeat =", self.ui.FansPlay_PushButton.autoRepeat(),
        #     "autoRepeatDelay =", self.ui.FansPlay_PushButton.autoRepeatDelay(),
        #     "autoRepeatInterval =", self.ui.FansPlay_PushButton.autoRepeatInterval(),
        # )
        
        # print(
        #     "[FAN BUTTON DEBUG]",
        #     "receivers =",
        #     self.ui.FansPlay_PushButton.receivers(
        #         SIGNAL("clicked()")
        #     ),
        #     "checkable =",
        #     self.ui.FansPlay_PushButton.isCheckable(),
        #     "autoRepeat =",
        #     self.ui.FansPlay_PushButton.autoRepeat(),
        # )

    # --------------------------------------------------
    # BUTTON CONNECTIONS
    # --------------------------------------------------

    def connect_buttons(self):

        self.ui.ExtruderPlay_PushButton.clicked.connect(
            self.toggle_extruder_motor
        )

        self.ui.FansPlay_PushButton.clicked.connect(
            self.toggle_fans
        )

        self.ui.DiameterOpen_RadioButton.toggled.connect(
            self.diameter_open_loop_selected
        )

        self.ui.DiameterClosed_RadioButton.toggled.connect(
            self.diameter_closed_loop_selected
        )

        self.ui.DiameterPlay_PushButton.clicked.connect(
            self.toggle_diameter_control
        )
            
        self.ui.TempOpen_RadioButton.toggled.connect(
            self.temperature_open_loop_selected
        )

        self.ui.TempClosed_RadioButton.toggled.connect(
            self.temperature_closed_loop_selected
        )

        self.ui.TempPlay_PushButton.clicked.connect(
            self.toggle_temperature_control
        )

        self.ui.TempPWMPlay_PushButton.clicked.connect(
            self.toggle_temperature_pwm
        )

        self.ui.SpoolerOpen_RadioButton.toggled.connect(
            self.spooler_open_loop_selected
        )

        self.ui.SpoolerClosed_RadioButton.toggled.connect(
            self.spooler_closed_loop_selected
        )

        self.ui.SpoolerPlay_PushButton.clicked.connect(
            self.toggle_spooler_control
        )

        self.ui.SpoolerPWMPlay_PushButton.clicked.connect(
            self.toggle_spooler_pwm
        )
        
        self.ui.SaveCSV_PushButton.clicked.connect(
            self.save_csv
        )

    # --------------------------------------------------
    # EXTRUDER
    # --------------------------------------------------

    def toggle_extruder_motor(self):

        if not self.system_is_ready():
            return

        self.state.extruder_motor_active = (
            not self.state.extruder_motor_active
        )
        
        rpm = self.ui.Extruder_DoubleSpinBox.value()
        
        self.command_manager.set_extruder( active=self.state.extruder_motor_active, rpm=rpm, )

        self.update_extruder_motor_visual()
        
        self.update_experiment_logging_state()

    def update_extruder_motor_visual(self):

        if self.state.extruder_motor_active:

            self.set_label_image(
                self.ui.ExtruderPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.ExtruderPlay_Label,
                "PlayButton.png"
            )

    # --------------------------------------------------
    # FANS
    # --------------------------------------------------


    def toggle_fans(self):

        if not self.system_is_ready():
            return

        self.state.fans_active = (
            not self.state.fans_active
        )

        duty_percent = self.ui.Fans_SpinBox.value()

        self.command_manager.set_fan(
            active=self.state.fans_active,
            duty_percent=duty_percent,
        )

        self.update_fans_visual()
        
        self.update_experiment_logging_state()



    def update_fans_visual(self):

        if self.state.fans_active:

            self.set_label_image(
                self.ui.FansPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.FansPlay_Label,
                "PlayButton.png"
            )

    # --------------------------------------------------
    # DIAMETER MODE
    # --------------------------------------------------

    def diameter_open_loop_selected(self, checked):

        if not checked:
            return

        self.state.diameter_mode = DiameterMode.OPEN_LOOP
        self.state.diameter_control_active = False

        self.ui.Spooler_DoubleSpinBox.setReadOnly(False)

        self.update_diameter_visuals()

        # Re-enable the Spooler section.
        self.set_spooler_available(True)

        # Restore the Spooler according to its preserved mode.
        self.update_spooler_visuals()
        self.update_experiment_logging_state()
    
    

    def stop_spooler_operations(self):

        # Stop closed-loop spooler if active.
        if self.state.spooler_play_active:
            self.command_manager.set_motor_pid(
                active=False,
                target_rpm=self.ui.Spooler_DoubleSpinBox.value(),
                kp=self.ui.SpoolerKp_DoubleSpinBox.value(),
                ki=self.ui.SpoolerKi_DoubleSpinBox.value(),
                kd=self.ui.SpoolerKd_DoubleSpinBox.value(),
            )

        # Stop open-loop spooler if active.
        if self.state.spooler_pwm_active:
            self.command_manager.set_spooler(
                active=False,
                duty=0,
            )

        self.state.spooler_play_active = False
        self.state.spooler_pwm_active = False

        self.update_spooler_control_visual()
        self.update_spooler_pwm_visual()
    
    def diameter_closed_loop_selected(self, checked):

        if not checked:
            return

        # Enter diameter closed-loop mode.
        self.state.diameter_mode = DiameterMode.CLOSED_LOOP

        # Diameter control must start OFF.
        self.state.diameter_control_active = False

        # Stop any currently active normal Spooler operation.
        self.stop_spooler_operations()

        # Make sure the RPM spinbox is available for the
        # initial manual target before diameter control starts.
        self.ui.Spooler_DoubleSpinBox.setReadOnly(False)

        self.update_diameter_visuals()
        self.update_experiment_logging_state()

        # Temporarily disable only the Spooler mode/control
        # buttons. The spinboxes remain available.
        self.set_spooler_available(False)
    
    
    

    # --------------------------------------------------
    # TEMPERATURE MODE
    # --------------------------------------------------

    def temperature_open_loop_selected(self, checked):

        if not checked:
            return

        # If closed-loop temperature control was running,
        # explicitly stop that controller on the ESP32.
        if self.state.temperature_play_active:
            self.command_manager.set_temperature_pid(
                active=False,
                target_temp=self.ui.Temp_SpinBox.value(),
                kp=self.ui.TempKp_DoubleSpinBox.value(),
                ki=self.ui.TempKi_DoubleSpinBox.value(),
                kd=self.ui.TempKd_DoubleSpinBox.value(),
            )

        # If open-loop heater was running, explicitly stop it.
        if self.state.temperature_pwm_active:
            self.command_manager.set_heater(
                active=False,
                duty=0,
            )

        self.state.temperature_mode = TemperatureMode.OPEN_LOOP
        self.state.temperature_play_active = False
        self.state.temperature_pwm_active = False

        self.update_temperature_visuals()
        self.update_experiment_logging_state()
    
    def temperature_closed_loop_selected(self, checked):

        if not checked:
            return

        # If open-loop heater was running, explicitly stop it.
        if self.state.temperature_pwm_active:
            self.command_manager.set_heater(
                active=False,
                duty=0,
            )

        # If closed-loop temperature control was running,
        # explicitly stop it.
        if self.state.temperature_play_active:
            self.command_manager.set_temperature_pid(
                active=False,
                target_temp=self.ui.Temp_SpinBox.value(),
                kp=self.ui.TempKp_DoubleSpinBox.value(),
                ki=self.ui.TempKi_DoubleSpinBox.value(),
                kd=self.ui.TempKd_DoubleSpinBox.value(),
            )

        self.state.temperature_mode = TemperatureMode.CLOSED_LOOP
        self.state.temperature_play_active = False
        self.state.temperature_pwm_active = False

        self.update_temperature_visuals()
        self.update_experiment_logging_state()

    # --------------------------------------------------
    # SPOOLER MODE
    # --------------------------------------------------

    def spooler_open_loop_selected(self, checked):

        if not checked:
            return

        # If closed-loop spooler control was running,
        # explicitly stop the motor PID.
        if self.state.spooler_play_active:
            self.command_manager.set_motor_pid(
                active=False,
                target_rpm=self.ui.Spooler_DoubleSpinBox.value(),
                kp=self.ui.SpoolerKp_DoubleSpinBox.value(),
                ki=self.ui.SpoolerKi_DoubleSpinBox.value(),
                kd=self.ui.SpoolerKd_DoubleSpinBox.value(),
            )

        # If open-loop spooler was running, explicitly stop it.
        if self.state.spooler_pwm_active:
            self.command_manager.set_spooler(
                active=False,
                duty=0,
            )

        self.state.spooler_mode = SpoolerMode.OPEN_LOOP
        self.state.spooler_play_active = False
        self.state.spooler_pwm_active = False

        self.update_spooler_visuals()
        self.update_experiment_logging_state()
    
    def spooler_closed_loop_selected(self, checked):

        if not checked:
            return

        # If open-loop spooler was running, explicitly stop it.
        if self.state.spooler_pwm_active:
            self.command_manager.set_spooler(
                active=False,
                duty=0,
            )

        # If closed-loop spooler was running,
        # explicitly stop the motor PID.
        if self.state.spooler_play_active:
            self.command_manager.set_motor_pid(
                active=False,
                target_rpm=self.ui.Spooler_DoubleSpinBox.value(),
                kp=self.ui.SpoolerKp_DoubleSpinBox.value(),
                ki=self.ui.SpoolerKi_DoubleSpinBox.value(),
                kd=self.ui.SpoolerKd_DoubleSpinBox.value(),
            )

        self.state.spooler_mode = SpoolerMode.CLOSED_LOOP
        self.state.spooler_play_active = False
        self.state.spooler_pwm_active = False

        self.update_spooler_visuals()
        self.update_experiment_logging_state()

    # --------------------------------------------------
    # DIAMETER CONTROL
    # --------------------------------------------------

    def toggle_diameter_control(self):

        if not self.system_is_ready():
            return

        if self.state.diameter_mode != DiameterMode.CLOSED_LOOP:
            return

        # Toggle diameter control state.
        self.state.diameter_control_active = (
            not self.state.diameter_control_active
        )

        # --------------------------------------------------
        # Diameter control ON
        # --------------------------------------------------

        if self.state.diameter_control_active:

            # Save the user's manual spooler RPM.
            self.manual_spooler_rpm = (
                self.ui.Spooler_DoubleSpinBox.value()
            )

            target_diameter = (
                self.ui.Diameter_DoubleSpinBox.value()
            )

            kp_diam = (
                self.ui.DiameterKp_DoubleSpinBox.value()
            )

            ki_diam = (
                self.ui.DiameterKi_DoubleSpinBox.value()
            )

            kd_diam = (
                self.ui.DiameterKd_DoubleSpinBox.value()
            )

            # The saved manual RPM becomes the initial
            # target RPM for the inner motor controller.
            target_rpm = self.manual_spooler_rpm

            kp_motor = (
                self.ui.SpoolerKp_DoubleSpinBox.value()
            )

            ki_motor = (
                self.ui.SpoolerKi_DoubleSpinBox.value()
            )

            kd_motor = (
                self.ui.SpoolerKd_DoubleSpinBox.value()
            )

            # Start the inner motor PID first.
            self.command_manager.set_motor_pid(
                active=True,
                target_rpm=target_rpm,
                kp=kp_motor,
                ki=ki_motor,
                kd=kd_motor,
            )

            # The diameter controller now owns target RPM.
            self.ui.Spooler_DoubleSpinBox.setReadOnly(True)

            # Start the outer diameter PID.
            self.command_manager.set_diameter_pid(
                active=True,
                target_diameter=target_diameter,
                kp=kp_diam,
                ki=ki_diam,
                kd=kd_diam,
            )

        # --------------------------------------------------
        # Diameter control OFF
        # --------------------------------------------------

        else:

            target_diameter = (
                self.ui.Diameter_DoubleSpinBox.value()
            )

            kp_diam = (
                self.ui.DiameterKp_DoubleSpinBox.value()
            )

            ki_diam = (
                self.ui.DiameterKi_DoubleSpinBox.value()
            )

            kd_diam = (
                self.ui.DiameterKd_DoubleSpinBox.value()
            )

            # Stop the outer diameter loop first.
            self.command_manager.set_diameter_pid(
                active=False,
                target_diameter=target_diameter,
                kp=kp_diam,
                ki=ki_diam,
                kd=kd_diam,
            )

            # Return control of the RPM spinbox to the user.
            self.ui.Spooler_DoubleSpinBox.setReadOnly(False)

            # Restore the user's manual RPM without generating
            # a fake configuration change.
            with QSignalBlocker(self.ui.Spooler_DoubleSpinBox):
                self.ui.Spooler_DoubleSpinBox.setValue(
                    self.manual_spooler_rpm
                )

            # Stop the inner motor loop.
            self.command_manager.set_motor_pid(
                active=False,
                target_rpm=self.manual_spooler_rpm,
                kp=self.ui.SpoolerKp_DoubleSpinBox.value(),
                ki=self.ui.SpoolerKi_DoubleSpinBox.value(),
                kd=self.ui.SpoolerKd_DoubleSpinBox.value(),
            )

        self.update_diameter_control_visual()
        self.update_experiment_logging_state()
    

    # --------------------------------------------------
    # TEMPERATURE CONTROL
    # --------------------------------------------------
    
    def toggle_temperature_control(self):

        if not self.system_is_ready():
            return
        
        if self.state.temperature_mode != TemperatureMode.CLOSED_LOOP:
            return

        self.state.temperature_play_active = (
            not self.state.temperature_play_active
        )
        
        target_temp = self.ui.Temp_SpinBox.value()
        kp = self.ui.TempKp_DoubleSpinBox.value()
        ki = self.ui.TempKi_DoubleSpinBox.value()
        kd = self.ui.TempKd_DoubleSpinBox.value()

        self.command_manager.set_temperature_pid(
            active=self.state.temperature_play_active,
            target_temp=target_temp,
            kp=kp,
            ki=ki,
            kd=kd,
        )

        self.update_temperature_control_visual()
        self.update_experiment_logging_state() 

      
    def toggle_temperature_pwm(self):
        if not self.system_is_ready():
            return

        if self.state.temperature_mode != TemperatureMode.OPEN_LOOP:
            return

        self.state.temperature_pwm_active = (
            not self.state.temperature_pwm_active
        )

        duty_percent = self.ui.TempPWM_SpinBox.value()
        duty = round((duty_percent / 100.0) * 255.0)

        # print(
        #     f"[GUI] Temperature PWM: "
        #     f"active={self.state.temperature_pwm_active}, "
        #     f"duty_percent={duty_percent}, "
        #     f"duty={duty}"
        # )

        self.command_manager.set_heater(
            active=self.state.temperature_pwm_active,
            duty=duty,
        )

        self.update_temperature_pwm_visual()
        self.update_experiment_logging_state()

    # --------------------------------------------------
    # SPOOLER CONTROL
    # --------------------------------------------------

    def toggle_spooler_control(self):

        if not self.system_is_ready():
            return

        if self.state.spooler_mode != SpoolerMode.CLOSED_LOOP:
            return

        self.state.spooler_play_active = (
            not self.state.spooler_play_active
        )
        
        
        target_rpm = self.ui.Spooler_DoubleSpinBox.value()
        kp = self.ui.SpoolerKp_DoubleSpinBox.value()
        ki = self.ui.SpoolerKi_DoubleSpinBox.value()
        kd = self.ui.SpoolerKd_DoubleSpinBox.value()

        self.command_manager.set_motor_pid(
            active=self.state.spooler_play_active,
            target_rpm=target_rpm,
            kp=kp,
            ki=ki,
            kd=kd,
        )

        self.update_spooler_control_visual()
        self.update_experiment_logging_state()

    def toggle_spooler_pwm(self):
        if not self.system_is_ready():
            return

        if self.state.spooler_mode != SpoolerMode.OPEN_LOOP:
            return

        self.state.spooler_pwm_active = (
            not self.state.spooler_pwm_active
        )

        duty_percent = self.ui.SpoolerPWM_SpinBox.value()
        duty = round((duty_percent / 100.0) * 255.0)

        # print(
        #     f"[GUI] Spooler PWM: "
        #     f"active={self.state.spooler_pwm_active}, "
        #     f"duty_percent={duty_percent}, "
        #     f"duty={duty}"
        # )

        self.command_manager.set_spooler(
            active=self.state.spooler_pwm_active,
            duty=duty,
        )

        self.update_spooler_pwm_visual()
        self.update_experiment_logging_state()

    # --------------------------------------------------
    # DIAMETER VISUALS
    # --------------------------------------------------

    def update_diameter_visuals(self):

        blockers = [
            QSignalBlocker(self.ui.DiameterOpen_RadioButton),
            QSignalBlocker(self.ui.DiameterClosed_RadioButton),
        ]

        self.ui.DiameterOpen_RadioButton.setChecked(
            self.state.diameter_mode == DiameterMode.OPEN_LOOP
        )

        self.ui.DiameterClosed_RadioButton.setChecked(
            self.state.diameter_mode == DiameterMode.CLOSED_LOOP
        )

        if self.state.diameter_mode == DiameterMode.OPEN_LOOP:
            

            self.set_label_image(
                self.ui.DiameterOpen_Label,
                "OpenLoop_Active.png"
            )

            self.set_label_image(
                self.ui.DiameterClosed_Label,
                "ClosedLoop_Inactive.png"
            )

            self.ui.DiameterPlay_PushButton.setEnabled(False)

            self.set_label_image(
                self.ui.DiameterPlay_Label,
                "InactivePlayButton.png"
            )

            self.set_diameter_controls_enabled_visual(False)

        else:

            self.set_label_image(
                self.ui.DiameterOpen_Label,
                "OpenLoop_Inactive.png"
            )

            self.set_label_image(
                self.ui.DiameterClosed_Label,
                "ClosedLoop_Active.png"
            )

            self.ui.DiameterPlay_PushButton.setEnabled(True)

            self.update_diameter_control_visual()

            self.set_diameter_controls_enabled_visual(True)

    def update_diameter_control_visual(self):

        if self.state.diameter_control_active:

            self.set_label_image(
                self.ui.DiameterPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.DiameterPlay_Label,
                "PlayButton.png"
            )

    def update_temperature_visuals(self):

        blockers = [
            QSignalBlocker(self.ui.TempOpen_RadioButton),
            QSignalBlocker(self.ui.TempClosed_RadioButton),
        ]

        self.ui.TempOpen_RadioButton.setChecked(
            self.state.temperature_mode == TemperatureMode.OPEN_LOOP
        )

        self.ui.TempClosed_RadioButton.setChecked(
            self.state.temperature_mode == TemperatureMode.CLOSED_LOOP
        )

        if self.state.temperature_mode == TemperatureMode.OPEN_LOOP:

            # Mode indicators
            self.set_label_image(
                self.ui.TempOpen_Label,
                "OpenLoop_Active.png"
            )

            self.set_label_image(
                self.ui.TempClosed_Label,
                "ClosedLoop_Inactive.png"
            )

            # Main temperature control unavailable
            self.ui.TempPlay_PushButton.setEnabled(False)

            self.set_label_image(
                self.ui.TempPlay_Label,
                "InactivePlayButton.png"
            )

            # PWM available
            self.ui.TempPWMPlay_PushButton.setEnabled(True)

            self.update_temperature_pwm_visual()

            # Main temperature controls inactive
            self.set_temperature_main_controls_visual(False)

            # PWM controls active
            self.set_temperature_pwm_controls_visual(True)

        else:

            # Mode indicators
            self.set_label_image(
                self.ui.TempOpen_Label,
                "OpenLoop_Inactive.png"
            )

            self.set_label_image(
                self.ui.TempClosed_Label,
                "ClosedLoop_Active.png"
            )

            # Main temperature control available
            self.ui.TempPlay_PushButton.setEnabled(True)

            self.update_temperature_control_visual()

            # PWM unavailable
            self.ui.TempPWMPlay_PushButton.setEnabled(False)

            self.set_label_image(
                self.ui.TempPWMPlay_Label,
                "InactivePlayButton.png"
            )

            # Main temperature controls active
            self.set_temperature_main_controls_visual(True)

            # PWM controls inactive
            self.set_temperature_pwm_controls_visual(False)

    def update_temperature_control_visual(self):

        if self.state.temperature_play_active:

            self.set_label_image(
                self.ui.TempPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.TempPlay_Label,
                "PlayButton.png"
            )

    def update_temperature_pwm_visual(self):

        if self.state.temperature_pwm_active:

            self.set_label_image(
                self.ui.TempPWMPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.TempPWMPlay_Label,
                "PlayButton.png"
            )

    def update_spooler_control_visual(self):
    
        if self.state.spooler_play_active:
    
            self.set_label_image(
                self.ui.SpoolerPlay_Label,
                "PauseButton.png"
            )
    
        else:
    
            self.set_label_image(
                self.ui.SpoolerPlay_Label,
                "PlayButton.png"
            )

    def update_spooler_pwm_visual(self):

        if self.state.spooler_pwm_active:

            self.set_label_image(
                self.ui.SpoolerPWMPlay_Label,
                "PauseButton.png"
            )

        else:

            self.set_label_image(
                self.ui.SpoolerPWMPlay_Label,
                "PlayButton.png"
            )

    

    

    # --------------------------------------------------
    # DIAMETER COLORS
    # --------------------------------------------------

    def set_diameter_controls_enabled_visual(self, enabled):

        if enabled:

            text_color = "white"
            background_color = "#33383D"

        else:

            text_color = "#33383D"
            background_color = "#131517"

        spinboxes = [
            self.ui.Diameter_DoubleSpinBox,
            self.ui.DiameterKp_DoubleSpinBox,
            self.ui.DiameterKi_DoubleSpinBox,
            self.ui.DiameterKd_DoubleSpinBox,
        ]

        labels = [
            self.ui.DiameterText_Label,
            self.ui.DiameterKpText_Label,
            self.ui.DiameterKiText_Label,
            self.ui.DiameterKdText_Label,
        ]

        for spinbox in spinboxes:

            set_stylesheet_property(
                spinbox,
                "color",
                text_color
            )

            set_stylesheet_property(
                spinbox,
                "background-color",
                background_color
            )

        for label in labels:

            set_stylesheet_property(
                label,
                "color",
                text_color
            )

    # --------------------------------------------------
    # TEMPERATURE COLORS
    # --------------------------------------------------

    def set_temperature_main_controls_visual(self, enabled):

        if enabled:
            text_color = "white"
            background_color = "#33383D"
        else:
            text_color = "#33383D"
            background_color = "#131517"

        spinboxes = [
            self.ui.Temp_SpinBox,
            self.ui.TempKp_DoubleSpinBox,
            self.ui.TempKi_DoubleSpinBox,
            self.ui.TempKd_DoubleSpinBox,
        ]

        labels = [
            self.ui.TempText_Label,
            self.ui.TempKpText_Label,
            self.ui.TempKiText_Label,
            self.ui.TempKdText_Label,
        ]

        for spinbox in spinboxes:

            set_stylesheet_property(
                spinbox,
                "color",
                text_color
            )

            set_stylesheet_property(
                spinbox,
                "background-color",
                background_color
            )

        for label in labels:

            set_stylesheet_property(
                label,
                "color",
                text_color
            )

    def set_temperature_pwm_controls_visual(self, enabled):

        if enabled:
            text_color = "white"
            background_color = "#33383D"
        else:
            text_color = "#33383D"
            background_color = "#131517"

        set_stylesheet_property(
            self.ui.TempPWMText_Label,
            "color",
            text_color
        )

        set_stylesheet_property(
            self.ui.TempPWM_SpinBox,
            "color",
            text_color
        )

        set_stylesheet_property(
            self.ui.TempPWM_SpinBox,
            "background-color",
            background_color
        )


    def set_spooler_available(self, available):

        self.ui.SpoolerOpen_RadioButton.setEnabled(available)
        self.ui.SpoolerClosed_RadioButton.setEnabled(available)

        self.ui.SpoolerPlay_PushButton.setEnabled(available)
        self.ui.SpoolerPWMPlay_PushButton.setEnabled(available)

        if not available:

            self.set_label_image(
                self.ui.SpoolerOpen_Label,
                "OpenLoop_Inactive.png"
            )

            self.set_label_image(
                self.ui.SpoolerClosed_Label,
                "ClosedLoop_Inactive.png"
            )

            self.set_label_image(
                self.ui.SpoolerPlay_Label,
                "InactivePlayButton.png"
            )

            self.set_label_image(
                self.ui.SpoolerPWMPlay_Label,
                "InactivePlayButton.png"
            )

            self.set_spooler_main_controls_visual(False)
            self.set_spooler_pwm_controls_visual(False)
    
    def set_spooler_spinboxes_enabled(self):

        self.ui.Spooler_DoubleSpinBox.setEnabled(True)
        self.ui.SpoolerKp_DoubleSpinBox.setEnabled(True)
        self.ui.SpoolerKi_DoubleSpinBox.setEnabled(True)
        self.ui.SpoolerKd_DoubleSpinBox.setEnabled(True)
        self.ui.SpoolerPWM_SpinBox.setEnabled(True)

    def update_spooler_visuals(self):

        blockers = [
            QSignalBlocker(self.ui.SpoolerOpen_RadioButton),
            QSignalBlocker(self.ui.SpoolerClosed_RadioButton),
        ]

        self.ui.SpoolerOpen_RadioButton.setChecked(
            self.state.spooler_mode == SpoolerMode.OPEN_LOOP
        )

        self.ui.SpoolerClosed_RadioButton.setChecked(
            self.state.spooler_mode == SpoolerMode.CLOSED_LOOP
        )

        if self.state.spooler_mode == SpoolerMode.OPEN_LOOP:

            self.set_label_image(
                self.ui.SpoolerOpen_Label,
                "OpenLoop_Active.png"
            )

            self.set_label_image(
                self.ui.SpoolerClosed_Label,
                "ClosedLoop_Inactive.png"
            )

            self.ui.SpoolerPlay_PushButton.setEnabled(False)

            self.set_label_image(
                self.ui.SpoolerPlay_Label,
                "InactivePlayButton.png"
            )

            self.ui.SpoolerPWMPlay_PushButton.setEnabled(True)

            self.update_spooler_pwm_visual()

            self.set_spooler_main_controls_visual(False)
            self.set_spooler_pwm_controls_visual(True)

        else:

            self.set_label_image(
                self.ui.SpoolerOpen_Label,
                "OpenLoop_Inactive.png"
            )

            self.set_label_image(
                self.ui.SpoolerClosed_Label,
                "ClosedLoop_Active.png"
            )

            self.ui.SpoolerPlay_PushButton.setEnabled(True)

            self.update_spooler_control_visual()

            self.ui.SpoolerPWMPlay_PushButton.setEnabled(False)

            self.set_label_image(
                self.ui.SpoolerPWMPlay_Label,
                "InactivePlayButton.png"
            )

            self.set_spooler_main_controls_visual(True)
            self.set_spooler_pwm_controls_visual(False)
            
            self.set_spooler_spinboxes_enabled()
            

    
    
    def set_spooler_main_controls_visual(self, enabled):

        if enabled:
            text_color = "white"
            background_color = "#33383D"
        else:
            text_color = "#33383D"
            background_color = "#131517"

        spinboxes = [
            self.ui.Spooler_DoubleSpinBox,
            self.ui.SpoolerKp_DoubleSpinBox,
            self.ui.SpoolerKi_DoubleSpinBox,
            self.ui.SpoolerKd_DoubleSpinBox,
        ]

        labels = [
            self.ui.SpoolerText_Label,
            self.ui.SpoolerKpText_Label,
            self.ui.SpoolerKiText_Label,
            self.ui.SpoolerKdText_Label,
        ]

        for spinbox in spinboxes:

            set_stylesheet_property(
                spinbox,
                "color",
                text_color
            )

            set_stylesheet_property(
                spinbox,
                "background-color",
                background_color
            )

        for label in labels:

            set_stylesheet_property(
                label,
                "color",
                text_color
            )

    def set_spooler_pwm_controls_visual(self, enabled):

        if enabled:
            text_color = "white"
            background_color = "#33383D"
        else:
            text_color = "#33383D"
            background_color = "#131517"

        set_stylesheet_property(
            self.ui.SpoolerPWMText_Label,
            "color",
            text_color
        )

        set_stylesheet_property(
            self.ui.SpoolerPWM_SpinBox,
            "color",
            text_color
        )

        set_stylesheet_property(
            self.ui.SpoolerPWM_SpinBox,
            "background-color",
            background_color
        )

    # --------------------------------------------------
    # HELPERS
    # --------------------------------------------------

    def set_label_image(self, label, image_name):

        set_stylesheet_image(
            label,
            image_name
        )

    # --------------------------------------------------
    # INITIAL STATE
    # --------------------------------------------------


    def update_all_visuals(self):

        self.update_extruder_motor_visual()
        self.update_fans_visual()
        self.update_diameter_visuals()

        self.update_temperature_visuals()
        self.update_spooler_visuals()
        
        self.update_data_manager_snapshot()


    def _on_system_ready_changed(self, ready):

        if ready:
            self.system_was_ready = True
            return

        # Only react to an actual disconnection.
        if not self.system_was_ready:
            return

        self.system_was_ready = False
        
        # Stop logging first because the hardware operation
        # has been interrupted by the disconnection.
        self.data_manager.stop_experiment()

        # Stop all hardware/control loops first.
        self.stop_all_controls()

        # Then restore the complete GUI to its default state.
        self.reset_state()
               

        dialog = PleaseConnectDialog(self.parent_window)
        dialog.exec()
    
    
    
    def _on_status_received(self, status):

        # --------------------------------------------------
        # TARGETS
        # --------------------------------------------------

        self.target_rpm = status["target_rpm"]

        # During diameter closed-loop control, target RPM is
        # generated dynamically by the diameter PID on the ESP32.
        if self.state.diameter_control_active:

            with QSignalBlocker(self.ui.Spooler_DoubleSpinBox):
                self.ui.Spooler_DoubleSpinBox.setValue(
                    self.target_rpm
                )

        self.target_diameter = status["target_diameter"]
        self.target_temperature = status["target_temperature"]

        # --------------------------------------------------
        # ACTUAL MEASUREMENTS
        # --------------------------------------------------

        self.actual_rpm = status["rpm"]
        self.actual_diameter = status["diameter"]
        self.actual_temperature = status["temperature"]

        # --------------------------------------------------
        # ACTUATOR OUTPUTS
        # --------------------------------------------------

        self.heat_duty = status["heat_duty"]
        self.motor_duty = status["motor_duty"]
        self.fan_duty = status["fan_duty"]

        # --------------------------------------------------
        # CONTROLLER STATES
        # --------------------------------------------------

        self.temperature_control_active = (
            status["temperature_control_active"]
        )

        self.motor_control_active = (
            status["motor_control_active"]
        )

        self.diameter_control_active = (
            status["diameter_control_active"]
        )

        # --------------------------------------------------
        # COMMUNICATION STATE
        # --------------------------------------------------

        self.communication_fault = (
            status["communication_fault"]
        )
    
    
    def _configuration_changed(self, value):
        self.configuration_dirty = True
        self.update_data_manager_snapshot()
    
    
    def _sync_active_configuration(self):

        if not self.configuration_dirty:
            return

        if not self.system_status.SystemReady:
            return

        # Consume the dirty flag.
        self.configuration_dirty = False

        

        # --------------------------------------------------
        # EXTRUDER
        # --------------------------------------------------

        if self.state.extruder_motor_active:

            rpm = self.ui.Extruder_DoubleSpinBox.value()

            self.command_manager.set_extruder(
                active=True,
                rpm=rpm,
            )

        # --------------------------------------------------
        # FANS
        # --------------------------------------------------

        if self.state.fans_active:

            duty_percent = self.ui.Fans_SpinBox.value()

            self.command_manager.set_fan(
                active=True,
                duty_percent=duty_percent,
            )

        # --------------------------------------------------
        # TEMPERATURE
        # --------------------------------------------------

        if self.state.temperature_mode == TemperatureMode.OPEN_LOOP:

            # Open-loop temperature control uses the heater PWM.
            if self.state.temperature_pwm_active:

                duty_percent = self.ui.TempPWM_SpinBox.value()

                duty = round(
                    (duty_percent / 100.0) * 255.0
                )

                self.command_manager.set_heater(
                    active=True,
                    duty=duty,
                )

        else:

            # Closed-loop temperature control uses the
            # temperature PID.
            if self.state.temperature_play_active:

                target_temp = self.ui.Temp_SpinBox.value()
                kp = self.ui.TempKp_DoubleSpinBox.value()
                ki = self.ui.TempKi_DoubleSpinBox.value()
                kd = self.ui.TempKd_DoubleSpinBox.value()

                self.command_manager.set_temperature_pid(
                    active=True,
                    target_temp=target_temp,
                    kp=kp,
                    ki=ki,
                    kd=kd,
                )

        # --------------------------------------------------
        # SPOOLER
        # --------------------------------------------------

        if self.state.diameter_control_active:

            # Diameter closed-loop owns target RPM.
            #
            # Do NOT send SET_MOTOR_PID here because the
            # diameter PID on the ESP32 is responsible for
            # continuously updating targetRPM.

            pass

        elif self.state.spooler_mode == SpoolerMode.OPEN_LOOP:

            # Open-loop spooler uses direct PWM.
            if self.state.spooler_pwm_active:

                duty_percent = (
                    self.ui.SpoolerPWM_SpinBox.value()
                )

                duty = round(
                    (duty_percent / 100.0) * 255.0
                )

                self.command_manager.set_spooler(
                    active=True,
                    duty=duty,
                )

        else:

            # Normal closed-loop spooler uses the motor PID.
            if self.state.spooler_play_active:

                target_rpm = (
                    self.ui.Spooler_DoubleSpinBox.value()
                )

                kp = self.ui.SpoolerKp_DoubleSpinBox.value()
                ki = self.ui.SpoolerKi_DoubleSpinBox.value()
                kd = self.ui.SpoolerKd_DoubleSpinBox.value()

                self.command_manager.set_motor_pid(
                    active=True,
                    target_rpm=target_rpm,
                    kp=kp,
                    ki=ki,
                    kd=kd,
                )

        # --------------------------------------------------
        # DIAMETER
        # --------------------------------------------------

        if self.state.diameter_mode == DiameterMode.CLOSED_LOOP:

            if self.state.diameter_control_active:

                target_diameter = (
                    self.ui.Diameter_DoubleSpinBox.value()
                )

                kp = (
                    self.ui.DiameterKp_DoubleSpinBox.value()
                )

                ki = (
                    self.ui.DiameterKi_DoubleSpinBox.value()
                )

                kd = (
                    self.ui.DiameterKd_DoubleSpinBox.value()
                )

                self.command_manager.set_diameter_pid(
                    active=True,
                    target_diameter=target_diameter,
                    kp=kp,
                    ki=ki,
                    kd=kd,
                )
        
    
    def connect_configuration_signals(self):

        for widget in self.configuration_widgets:
            widget.valueChanged.connect(
                self._configuration_changed
            )
    
    def stop_all_controls(self):
        """
        Stop every active actuator/control loop.

        The GUI state is reset only after the ESP32 receives
        the global STOP_ALL command.
        """

        self.data_manager.stop_experiment()
        
        self.command_manager.stop_all()

        self.state.extruder_motor_active = False
        self.state.fans_active = False

        self.state.diameter_control_active = False

        self.state.temperature_play_active = False
        self.state.temperature_pwm_active = False

        self.state.spooler_play_active = False
        self.state.spooler_pwm_active = False

        # Diameter control may have made the RPM spinbox
        # read-only. Restore normal user interaction.
        self.ui.Spooler_DoubleSpinBox.setReadOnly(False)

        # Restore the user's manual spooler RPM.
        with QSignalBlocker(self.ui.Spooler_DoubleSpinBox):
            self.ui.Spooler_DoubleSpinBox.setValue(
                self.manual_spooler_rpm
            )

        # There is no pending configuration to synchronize
        # after STOP_ALL.
        self.configuration_dirty = False

        self.update_all_visuals()

    
    def reset_state(self):

        self.state = MainPageState()

        # Restore normal Spooler interaction.
        self.set_spooler_available(True)

        self.ui.Spooler_DoubleSpinBox.setReadOnly(False)

        with QSignalBlocker(self.ui.Spooler_DoubleSpinBox):
            self.ui.Spooler_DoubleSpinBox.setValue(
                self.manual_spooler_rpm
            )

        self.configuration_dirty = False

        self.update_all_visuals()

    
    
    def system_is_ready(self):

        if self.system_status.SystemReady:
            return True

        dialog = PleaseConnectDialog(
            self.parent_window
        )

        dialog.exec()

        return False


    def _update_camera_diameter(self):

        if not self.system_status.SystemReady:
            return

        diameter_mm = self.camera_controller.get_diameter_mm()

        if diameter_mm <= 0.0:
            return

        # --------------------------------------------------
        # Keep the latest camera measurement in the GUI.
        # --------------------------------------------------

        self.actual_diameter = diameter_mm

        # --------------------------------------------------
        # Send the camera measurement to the ESP32.
        #
        # The ESP32 needs this value as the process variable
        # for the diameter PID.
        # --------------------------------------------------

        if self.state.diameter_control_active:

            self.command_manager.set_diameter_control(
                diameter_mm
            )

        # --------------------------------------------------
        # Keep DataManager's snapshot synchronized with the
        # latest camera measurement.
        # --------------------------------------------------

        self.update_data_manager_snapshot()
        
        
        
        
        
    
    # --------------------------------------------------
    # DATA LOGGING
    # --------------------------------------------------

   
    def any_operation_active(self):
        """
        Return True when at least one real operation is active.

        Selecting a mode does not count as an active experiment.
        Only actual play/control operations count.
        """

        return (
            self.state.extruder_motor_active
            or self.state.fans_active
            or self.state.diameter_control_active
            or self.state.temperature_play_active
            or self.state.temperature_pwm_active
            or self.state.spooler_play_active
            or self.state.spooler_pwm_active
        )

   
    
    def update_experiment_logging_state(self):
        """
        Start or stop the current experiment according to
        the actual GUI operation state.
        """

        # Always keep the DataManager's GUI snapshot current.
        self.update_data_manager_snapshot()

        operation_active = self.any_operation_active()

        if operation_active:

            if not self.data_manager.is_experiment_active():

                # A genuinely new experiment is beginning.
                self._clear_graphs()

                self.data_manager.start_experiment()

        else:

            if self.data_manager.is_experiment_active():
                self.data_manager.stop_experiment()
        
    
    
    
    def update_data_manager_snapshot(self):

        snapshot = {
            # Configuration
            "extruder_target_rpm":
                self.ui.Extruder_DoubleSpinBox.value(),

            "fan_duty_percent":
                self.ui.Fans_SpinBox.value(),

            "temperature_target":
                self.ui.Temp_SpinBox.value(),

            "temperature_pwm_percent":
                self.ui.TempPWM_SpinBox.value(),

            "temperature_kp":
                self.ui.TempKp_DoubleSpinBox.value(),

            "temperature_ki":
                self.ui.TempKi_DoubleSpinBox.value(),

            "temperature_kd":
                self.ui.TempKd_DoubleSpinBox.value(),

            "spooler_target_rpm":
                self.ui.Spooler_DoubleSpinBox.value(),

            "spooler_pwm_percent":
                self.ui.SpoolerPWM_SpinBox.value(),

            "spooler_kp":
                self.ui.SpoolerKp_DoubleSpinBox.value(),

            "spooler_ki":
                self.ui.SpoolerKi_DoubleSpinBox.value(),

            "spooler_kd":
                self.ui.SpoolerKd_DoubleSpinBox.value(),

            "diameter_target":
                self.ui.Diameter_DoubleSpinBox.value(),

            "diameter_kp":
                self.ui.DiameterKp_DoubleSpinBox.value(),

            "diameter_ki":
                self.ui.DiameterKi_DoubleSpinBox.value(),

            "diameter_kd":
                self.ui.DiameterKd_DoubleSpinBox.value(),

            # GUI state
            "extruder_active":
                self.state.extruder_motor_active,

            "fans_active":
                self.state.fans_active,

            "diameter_mode":
                self.state.diameter_mode.name,

            "diameter_control_active":
                self.state.diameter_control_active,

            "camera_diameter_mm":
                self.actual_diameter,

            "temperature_mode":
                self.state.temperature_mode.name,

            "temperature_play_active":
                self.state.temperature_play_active,

            "temperature_pwm_active":
                self.state.temperature_pwm_active,

            "spooler_mode":
                self.state.spooler_mode.name,

            "spooler_play_active":
                self.state.spooler_play_active,

            "spooler_pwm_active":
                self.state.spooler_pwm_active,
        }

        self.data_manager.update_gui_snapshot(snapshot)
        
    
    def save_csv(self):

        if not self.data_manager.has_data():
            CSVFailedDialog(
                self.parent_window
            ).exec()

            return

        file_path, _ = QFileDialog.getSaveFileName(
            self.parent_window,
            "Save Experiment Data",
            "",
            "CSV Files (*.csv)",
        )

        if not file_path:
            CSVFailedDialog(
                self.parent_window
            ).exec()

            return

        if not file_path.lower().endswith(".csv"):
            file_path += ".csv"

        success = self.data_manager.export_csv(
            file_path
        )

        if success:
            CSVSavedDialog(
                self.parent_window
            ).exec()

        else:
            CSVFailedDialog(
                self.parent_window
            ).exec()


   
    def _setup_graphs(self):

        self.diameter_graph = ExperimentGraph(
            self.ui.DiameterGraph_Widget,
            y_label="Diameter (mm)",
            target_color="#750014",
            actual_color="#FF0000",
        )

        self.temperature_graph = ExperimentGraph(
            self.ui.TempGraph_Widget,
            y_label="Temperature (°C)",
            target_color="#0835B4",
            actual_color="#00A2E8",
        )

        self.spooler_graph = ExperimentGraph(
            self.ui.SpoolerGraph_Widget,
            y_label="RPM",
            target_color="#9900FF",
            actual_color="#FF00FF",
        )

        self.diameter_graph.setGeometry(
            0,
            0,
            self.ui.DiameterGraph_Widget.width(),
            self.ui.DiameterGraph_Widget.height(),
        )

        self.temperature_graph.setGeometry(
            0,
            0,
            self.ui.TempGraph_Widget.width(),
            self.ui.TempGraph_Widget.height(),
        )

        self.spooler_graph.setGeometry(
            0,
            0,
            self.ui.SpoolerGraph_Widget.width(),
            self.ui.SpoolerGraph_Widget.height(),
        )

        self.diameter_graph.show()
        self.temperature_graph.show()
        self.spooler_graph.show()


    def _setup_graph_timer(self):

        self.graph_timer = QTimer(self)
        self.graph_timer.setInterval(500)
        self.graph_timer.timeout.connect(
            self._update_graphs
        )
        self.graph_timer.start()

    def _clear_graphs(self):

        self.diameter_graph.clear()
        self.temperature_graph.clear()
        self.spooler_graph.clear()

        self.graph_experiment_id = None

    def _update_graphs(self):

        samples = self.data_manager.get_graph_samples(
            max_points=4000
        )

        if not samples:
            return

        experiment_id = samples[0].experiment_id

        # --------------------------------------------------
        # NEW EXPERIMENT
        # --------------------------------------------------

        if self.graph_experiment_id != experiment_id:

            self.graph_experiment_id = experiment_id

            # The samples already belong to the new experiment,
            # so we simply start displaying them.
            #
            # No old experiment data should remain because the
            # experiment ID has changed.

        # --------------------------------------------------
        # PREPARE GRAPH DATA
        # --------------------------------------------------

        time_s = [
            sample.timestamp_s
            for sample in samples
        ]

        # ESP32 telemetry is authoritative for graph setpoints.
        diameter_target = [
            sample.diameter_target
            for sample in samples
        ]

        diameter_actual = [
            sample.actual_diameter_mm
            for sample in samples
        ]

        temperature_target = [
            sample.temperature_target
            for sample in samples
        ]

        temperature_actual = [
            sample.actual_temperature_C
            for sample in samples
        ]

        spooler_target = [
            sample.spooler_target_rpm
            for sample in samples
        ]

        spooler_actual = [
            sample.actual_rpm
            for sample in samples
        ]

        # --------------------------------------------------
        # UPDATE GRAPHS
        # --------------------------------------------------

        self.diameter_graph.update_data(
            time_s,
            diameter_target,
            diameter_actual,
        )

        self.temperature_graph.update_data(
            time_s,
            temperature_target,
            temperature_actual,
        )

        self.spooler_graph.update_data(
            time_s,
            spooler_target,
            spooler_actual,
        )
