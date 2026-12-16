"""
EducationalFrED serial communication manager.

Responsibilities:
    - Discover the ESP32 serial port
    - Open/close the serial connection
    - Send protocol packets
    - Receive and decode protocol packets
    - Run RX communication in a dedicated thread

This module does NOT know anything about:
    - motors
    - heaters
    - fans
    - PID controllers
    - GUI widgets

Those belong in higher-level communication/control layers.
"""

from __future__ import annotations

import threading
import time

import struct

from PySide6.QtCore import QObject, Signal

import serial
from serial.tools import list_ports

# --- twin --- STATUS hook (fault filters + copy for the session recorder)
from python.twin import hooks as twin_hooks
# --- twin end ---

from .protocol import (
    Packet,
    PacketDecoder,
    PacketType,
    encode_packet,
)


class SerialManager(QObject):


    status_received = Signal(dict)

    ESP32_VENDOR_ID = 0x10C4


    ESP32_PRODUCT_ID = 0xEA60

    BAUDRATE = 115200

    RX_TIMEOUT = 0.05
    RECONNECT_INTERVAL = 0.5
    
    HEARTBEAT_INTERVAL = 0.2

    def __init__(self):
        super().__init__()

        self.serial_port = None

        self.running = False
        self.connected = False

        self.rx_thread = None
        self.reconnect_thread = None
        
        self.heartbeat_thread = None

        self.decoder = PacketDecoder()

        self.sequence = 0

        self.lock = threading.Lock()
        
        self.pending_acks = {}
        self.ack_lock = threading.Lock()
        # --- twin --- packet types the ESP32 has acknowledged / rejected (tells whether its firmware has the fault layer)
        self.acked_types = set()
        self.nacked_types = set()
        # --- twin end ---
        
        self.data_manager = None

    # ------------------------------------------------------------------
    # Port discovery
    # ------------------------------------------------------------------

    def find_esp32_port(self):
        """
        Find the ESP32 USB-UART device using VID/PID.

        Returns:
            str | None
        """

        ports = list_ports.comports()

        for port in ports:

            if port.vid is None or port.pid is None:
                continue

            if (
                port.vid == self.ESP32_VENDOR_ID
                and port.pid == self.ESP32_PRODUCT_ID
            ):
                return port.device

        return None

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    # --- twin --- renamed from connect(): a method called connect shadows QObject.connect, and PySide6 6.8
    # (Debian Trixie) calls self.connect when one of this object's signals is connected.
    def open_port(self):
        """
        Find and open the ESP32 serial port.

        Returns:
            bool
        """

        if self.connected:
            return True

        port = self.find_esp32_port()

        if port is None:
            #print("[SERIAL] ESP32 not found.")
            return False

        try:
            self.serial_port = serial.Serial(
                port=port,
                baudrate=self.BAUDRATE,
                timeout=self.RX_TIMEOUT,
                write_timeout=0.5,
            )

            self.decoder.reset()

            self.connected = True

            #print(f"[SERIAL] Connected to ESP32: {port}")

            return True

        except (serial.SerialException, OSError) as error:

            #print(f"[SERIAL] Connection failed: {error}")

            self.serial_port = None
            self.connected = False

            return False

    # ------------------------------------------------------------------
    # Start communication
    # ------------------------------------------------------------------

    def start(self):
        """
        Start the communication manager.

        The communication manager must start even if the ESP32
        is not currently connected. The reconnect thread will
        continue searching for the ESP32 in the background.
        """

        if self.running:
            return True

        self.running = True

        # Try an immediate connection.
        # Failure is not fatal; the reconnect thread will retry.
        self.open_port()  # --- twin --- was self.connect()

        self.rx_thread = threading.Thread(
            target=self._receive_loop,
            name="FrED-Serial-RX",
            daemon=True,
        )

        self.reconnect_thread = threading.Thread(
            target=self._reconnect_loop,
            name="FrED-Serial-Reconnect",
            daemon=True,
        )

        self.heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            name="FrED-Serial-Heartbeat",
            daemon=True,
        )

        self.rx_thread.start()
        self.reconnect_thread.start()
        self.heartbeat_thread.start()

        #print("[SERIAL] Communication manager started.")

        return True
    
    # ------------------------------------------------------------------
    # Sequence numbers
    # ------------------------------------------------------------------

    def next_sequence(self):
        with self.lock:

            sequence = self.sequence

            self.sequence = (self.sequence + 1) & 0xFF

            return sequence

    # ------------------------------------------------------------------
    # TX
    # ------------------------------------------------------------------

    def send(self, packet_type, payload=b""):
        """
        Encode and transmit one protocol packet.

        Returns:
            sequence number, or None if transmission failed.
        """

        if not self.connected or self.serial_port is None:
            #print("[SERIAL] Cannot send: not connected.")
            return None

        sequence = self.next_sequence()

        frame = encode_packet(
            packet_type=packet_type,
            sequence=sequence,
            payload=payload,
        )
        
        with self.ack_lock:
            self.pending_acks[sequence] = {
                "packet_type": packet_type,
                "timestamp": time.monotonic(),
            }

        try:

            with self.lock:
                self.serial_port.write(frame)
                self.serial_port.flush()

            #print("[SERIAL TX]"," ".join(f"{byte:02X}" for byte in frame))

            return sequence

        except (serial.SerialException, OSError) as error:

            with self.ack_lock:
                self.pending_acks.pop(sequence, None)

            #print(f"[SERIAL] TX failed: {error}")

            self.connected = False

            return None
    

    
    # ------------------------------------------------------------------
    # Heartbeat
    # ------------------------------------------------------------------

    def _heartbeat_loop(self):

        while self.running:

            if self.connected and self.serial_port is not None:

                self.send(
                    PacketType.HEARTBEAT
                )

            time.sleep(self.HEARTBEAT_INTERVAL)

    
    
    # ------------------------------------------------------------------
    # RX
    # ------------------------------------------------------------------

    def _reconnect_loop(self):
        while self.running:

            if not self.connected:
                self.open_port()  # --- twin --- was self.connect()

            time.sleep(self.RECONNECT_INTERVAL)
    
    
    def _receive_loop(self):

        while self.running:

            if not self.connected or self.serial_port is None:
                time.sleep(0.05)
                continue

            try:

                data = self.serial_port.read(
                    self.serial_port.in_waiting or 1
                )

                if not data:
                    continue

                packets = self.decoder.feed(data)

                for packet in packets:
                    self._handle_packet(packet)

            except (
                serial.SerialException,
                OSError,
            ) as error:
                #print(f"[SERIAL] RX failed: {error}")

                try:
                    self.serial_port.close()
                except (serial.SerialException, OSError, AttributeError):
                    pass

                self.serial_port = None
                self.connected = False

                continue

    # ------------------------------------------------------------------
    # Packet handling
    # ------------------------------------------------------------------

    
    def set_data_manager(self, data_manager):
        self.data_manager = data_manager
    
    def _handle_packet(self, packet):
        #print(f"[SERIAL RX] "f"TYPE=0x{packet.packet_type:02X} "f"SEQ={packet.sequence} "f"LEN={len(packet.payload)} "f"PAYLOAD={packet.payload.hex().upper()}")
        
        
        if packet.packet_type == PacketType.ACK:
            self._handle_ack(packet)

        elif packet.packet_type == PacketType.NACK:
            self._handle_nack(packet)

        elif packet.packet_type == PacketType.STATUS:
            self._handle_status(packet)

        else:
            pass

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------


    def _handle_ack(self, packet):
        if len(packet.payload) != 1:
            #print("[SERIAL] Invalid ACK payload.")
            return

        acknowledged_type = packet.payload[0]
        self.acked_types.add(acknowledged_type)  # --- twin ---

        with self.ack_lock:
            pending = self.pending_acks.pop(packet.sequence, None)

        if pending is None:
            #print(f"[SERIAL ACK] Unexpected ACK " f"SEQ={packet.sequence}")
            return

        #print(f"[SERIAL ACK] " f"SEQ={packet.sequence} " f"TYPE=0x{acknowledged_type:02X}")


    def _handle_nack(self, packet):
        if len(packet.payload) != 2:
            #print("[SERIAL] Invalid NACK payload.")
            return

        rejected_type = packet.payload[0]
        reason = packet.payload[1]
        self.nacked_types.add(rejected_type)  # --- twin ---

        with self.ack_lock:
            self.pending_acks.pop(packet.sequence, None)

        #print(f"[SERIAL NACK] "f"SEQ={packet.sequence} "f"TYPE=0x{rejected_type:02X} "f"REASON=0x{reason:02X}")

    
    def _handle_status(self, packet):
        if len(packet.payload) != 28:
            #print("[SERIAL STATUS] "f"Invalid payload length: "f"{len(packet.payload)}")
            return

        target_rpm = (
            struct.unpack_from(
                "<I",
                packet.payload,
                0
            )[0] / 1000.0
        )

        rpm = (
            struct.unpack_from(
                "<I",
                packet.payload,
                4
            )[0] / 1000.0
        )

        diameter = (
            struct.unpack_from(
                "<I",
                packet.payload,
                8
            )[0] / 10000.0
        )

        target_diameter = (
            struct.unpack_from(
                "<I",
                packet.payload,
                12
            )[0] / 10000.0
        )

        temperature = (
            struct.unpack_from(
                "<I",
                packet.payload,
                16
            )[0] / 100.0
        )

        target_temperature = (
            struct.unpack_from(
                "<I",
                packet.payload,
                20
            )[0] / 100.0
        )

        heat_duty = packet.payload[24]
        motor_duty = packet.payload[25]
        fan_duty = packet.payload[26]

        flags = packet.payload[27]

        status = {
            "target_rpm": target_rpm,
            "rpm": rpm,

            "diameter": diameter,
            "target_diameter": target_diameter,

            "temperature": temperature,
            "target_temperature": target_temperature,

            "heat_duty": heat_duty,
            "motor_duty": motor_duty,
            "fan_duty": fan_duty,

            "extruder_active":
                bool(flags & (1 << 0)),

            "temperature_control_active":
                bool(flags & (1 << 1)),

            "motor_control_active":
                bool(flags & (1 << 2)),

            "diameter_control_active":
                bool(flags & (1 << 3)),

            "communication_fault":
                bool(flags & (1 << 4)),

            # --- twin --- the firmware's fault layer is playing a fault (always False on the stock firmware)
            "fault_layer_active":
                bool(flags & (1 << 5)),
        }
        
        # --------------------------------------------------------------
        # Record telemetry before handing the status to the GUI.
        #
        # This executes in the SerialManager RX thread, so GUI rendering
        # cannot delay experiment data acquisition.
        # --------------------------------------------------------------

        # --- twin --- fault filters (what the controller "sees") and a copy for the session recorder.
        # Without an active fault the dict is returned unchanged.
        status = twin_hooks.on_status(self, status)
        # --- twin end ---

        if self.data_manager is not None:
            self.data_manager.record_status(
                status,
                timestamp_ns=time.monotonic_ns(),
            )

        # Existing GUI signal path remains unchanged.
        self.status_received.emit(status)
    
    
    
    
    
    
    def stop(self):

        self.running = False

        if self.rx_thread is not None:

            self.rx_thread.join(timeout=1.0)

            self.rx_thread = None

        if self.reconnect_thread is not None:
            self.reconnect_thread.join(timeout=1.0)
            self.reconnect_thread = None
        
        if self.heartbeat_thread is not None:

            self.heartbeat_thread.join(timeout=1.0)

            self.heartbeat_thread = None

        if self.serial_port is not None:

            try:
                self.serial_port.close()

            
            except (serial.SerialException, OSError):
                pass

        self.serial_port = None
        self.connected = False

        #print("[SERIAL] Communication manager stopped.")
