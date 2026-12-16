import struct

from .protocol import PacketType, fault_payload
from .serial_manager import SerialManager

# --- twin --- every command passes through the fault filters and is kept for the session recorder
from python.twin import hooks as twin_hooks
# --- twin end ---


class CommandManager:
    """
    High-level command interface between the GUI and the ESP32.

    GUI/page controllers should use this class instead of interacting
    directly with SerialManager or constructing protocol packets.
    """

    def __init__(self, serial_manager: SerialManager):
        self.serial_manager = serial_manager

    # ------------------------------------------------------------------
    # Basic actuator commands
    # ------------------------------------------------------------------

    
    @twin_hooks.command  # --- twin ---
    def set_fan(self, active: bool, duty_percent: float):
        """
        Set fan active state and PWM duty.

        GUI unit:
            duty_percent = 0-100 %

        ESP32 protocol:
            duty = 0-255
        """

        if not 0.0 <= duty_percent <= 100.0:
            raise ValueError(
                f"Fan duty must be between 0 and 100%, got {duty_percent}"
            )

        duty = round((duty_percent / 100.0) * 255.0)

        payload = struct.pack(
            "<BB",
            int(active),
            duty,
        )

        return self.serial_manager.send(
            PacketType.SET_FAN,
            payload,
        )



    @twin_hooks.command  # --- twin ---
    def set_extruder(self, active: bool, rpm: float):
        """
        Set extruder active state and speed.

        ESP32 protocol:
            active       : uint8
            rpm * 1000   : uint32
        """
        rpm_scaled = self._scale_uint32(rpm, 1000.0)

        payload = struct.pack(
            "<BI",
            int(active),
            rpm_scaled,
        )

        return self.serial_manager.send(
            PacketType.SET_EXTRUDER,
            payload,
        )

    @twin_hooks.command  # --- twin ---
    def set_heater(self, active: bool, duty: int):
        """
        Set heater open-loop active state and PWM duty.

        duty: 0-255
        """
        duty = self._validate_uint8(duty)

        payload = struct.pack(
            "<BB",
            int(active),
            duty,
        )

        return self.serial_manager.send(
            PacketType.SET_HEATER,
            payload,
        )

    @twin_hooks.command  # --- twin ---
    def set_spooler(self, active: bool, duty: int):
        """
        Set spooler open-loop active state and PWM duty.

        duty: 0-255
        """
        duty = self._validate_uint8(duty)

        payload = struct.pack(
            "<BB",
            int(active),
            duty,
        )

        return self.serial_manager.send(
            PacketType.SET_SPOOLER,
            payload,
        )

    # ------------------------------------------------------------------
    # PID configuration
    # ------------------------------------------------------------------

    @twin_hooks.command  # --- twin ---
    def set_temperature_pid(
        self,
        active: bool,
        target_temp: float,
        kp: float,
        ki: float,
        kd: float,
    ):
        """
        Configure temperature PID.

        ESP32 protocol scaling:
            target_temp × 100
            Kp × 1000
            Ki × 1000
            Kd × 1000
        """

        target_scaled = self._scale_uint32(target_temp, 100.0)
        kp_scaled = self._scale_uint32(kp, 1000.0)
        ki_scaled = self._scale_uint32(ki, 1000.0)
        kd_scaled = self._scale_uint32(kd, 1000.0)

        payload = struct.pack(
            "<BIIII",
            int(active),
            target_scaled,
            kp_scaled,
            ki_scaled,
            kd_scaled,
        )

        return self.serial_manager.send(
            PacketType.SET_TEMPERATURE_PID,
            payload,
        )

    @twin_hooks.command  # --- twin ---
    def set_motor_pid(
        self,
        active: bool,
        target_rpm: float,
        kp: float,
        ki: float,
        kd: float,
    ):
        """
        Configure spooler motor PID.

        ESP32 protocol scaling:
            target_rpm × 1000
            Kp × 1000
            Ki × 1000
            Kd × 1000
        """

        target_scaled = self._scale_uint32(target_rpm, 1000.0)
        kp_scaled = self._scale_uint32(kp, 1000.0)
        ki_scaled = self._scale_uint32(ki, 1000.0)
        kd_scaled = self._scale_uint32(kd, 1000.0)

        payload = struct.pack(
            "<BIIII",
            int(active),
            target_scaled,
            kp_scaled,
            ki_scaled,
            kd_scaled,
        )

        return self.serial_manager.send(
            PacketType.SET_MOTOR_PID,
            payload,
        )

    @twin_hooks.command  # --- twin ---
    def set_diameter_pid(
        self,
        active: bool,
        target_diameter: float,
        kp: float,
        ki: float,
        kd: float,
    ):
        """
        Configure diameter PID.

        ESP32 protocol scaling:
            target_diameter × 10000
            Kp × 1000
            Ki × 1000
            Kd × 1000
        """

        target_scaled = self._scale_uint32(target_diameter, 10000.0)
        kp_scaled = self._scale_uint32(kp, 1000.0)
        ki_scaled = self._scale_uint32(ki, 1000.0)
        kd_scaled = self._scale_uint32(kd, 1000.0)

        payload = struct.pack(
            "<BIIII",
            int(active),
            target_scaled,
            kp_scaled,
            ki_scaled,
            kd_scaled,
        )

        return self.serial_manager.send(
            PacketType.SET_DIAMETER_PID,
            payload,
        )


    @twin_hooks.command  # --- twin ---
    def set_diameter_control(self, diameter: float):
        """
        Send the current camera-measured diameter to the ESP32.

        ESP32 protocol:
            diameter × 10000
            uint32
        """

        diameter_scaled = self._scale_uint32(
            diameter,
            10000.0
        )

        payload = struct.pack(
            "<I",
            diameter_scaled,
        )

        return self.serial_manager.send(
            PacketType.SET_DIAMETER_CONTROL,
            payload,
        )

    # --- twin --- fault layer of the _twin firmware (PACKET_SET_FAULT). Not a GUI command: python/twin/faults.py only.
    def set_fault(self, active: bool, heater: float = 1.0, motor: float = 1.0, motor_offset: int = 0,
                  encoder_keep: float = 1.0, encoder_glitch: float = 0.0, temp_offset: float = 0.0,
                  feed: float = 1.0, fan: float = 1.0, surge_period: float = 0.0, surge_low: float = 1.0,
                  surge_high: float = 1.0, max_s: float = 300.0):
        """
        Play (active) or clear a fault inside the ESP32. Factors are 0-1 (surge_high 1-2), motor_offset in PWM counts,
        temp_offset in C (0-20), surge_period and max_s in seconds. The firmware rejects anything out of range.
        """
        payload = fault_payload(active, heater, motor, motor_offset, encoder_keep, encoder_glitch, temp_offset,
                                feed, fan, surge_period, surge_low, surge_high, max_s)
        return self.serial_manager.send(
            PacketType.SET_FAULT,
            payload,
        )
    # --- twin end ---

    # ------------------------------------------------------------------
    # Safety
    # ------------------------------------------------------------------

    
    
    
    @twin_hooks.command  # --- twin ---
    def stop_all(self):
        """
        Immediately request the ESP32 to enter its safe state.
        """
        return self.serial_manager.send(
            PacketType.STOP_ALL,
            b"",
        )

    # ------------------------------------------------------------------
    # Validation / scaling helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_uint8(value: int) -> int:
        value = int(value)

        if not 0 <= value <= 255:
            raise ValueError(
                f"Value must be in range 0-255, got {value}"
            )

        return value

    @staticmethod
    def _scale_uint32(value: float, scale: float) -> int:
        scaled = int(round(float(value) * scale))

        if not 0 <= scaled <= 0xFFFFFFFF:
            raise ValueError(
                f"Scaled value does not fit uint32: {value}"
            )

        return scaled
