"""
EducationalFrED binary communication protocol.

Packet format:

    AA 55 TYPE SEQ LEN PAYLOAD CRC_LO CRC_HI

    AA 55      : fixed header
    TYPE       : packet type
    SEQ        : sequence number
    LEN        : payload length
    PAYLOAD    : 0-64 bytes
    CRC16      : CRC-16/CCITT-FALSE over TYPE + SEQ + LEN + PAYLOAD
"""

from __future__ import annotations

from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Protocol constants
# ---------------------------------------------------------------------------

HEADER_1 = 0xAA
HEADER_2 = 0x55

MAX_PAYLOAD_SIZE = 64
FRAME_OVERHEAD = 2 + 1 + 1 + 1 + 2  # header + type + seq + len + CRC


class PacketType:
    HEARTBEAT = 0x01
    ACK = 0x02
    NACK = 0x03

    SET_EXTRUDER = 0x10
    SET_FAN = 0x11
    SET_HEATER = 0x12
    SET_TEMPERATURE_PID = 0x13
    SET_SPOOLER = 0x14
    SET_MOTOR_PID = 0x15
    SET_DIAMETER_PID = 0x16
    SET_DIAMETER_CONTROL = 0x17
    SET_FAULT = 0x18  # --- twin --- fault layer of the _twin firmware

    STOP_ALL = 0x20

    STATUS = 0x30
    FAULT = 0x31


# --- twin ---
import struct


def fault_payload(active, heater=1.0, motor=1.0, motor_offset=0, encoder_keep=1.0, encoder_glitch=0.0, temp_offset=0.0,
                  feed=1.0, fan=1.0, surge_period=0.0, surge_low=1.0, surge_high=1.0, max_s=300.0) -> bytes:
    """The 22 bytes of PACKET_SET_FAULT (layout in the firmware, handleSetFault)."""
    k = lambda v, scale: int(round(float(v) * scale))
    return struct.pack("<BHHBHBHHBHHHH", int(bool(active)), k(heater, 1000), k(motor, 1000), int(motor_offset),
                       k(encoder_keep, 1000), k(encoder_glitch, 1000), k(temp_offset, 10), k(feed, 1000), k(fan, 100),
                       int(round(surge_period)), k(surge_low, 1000), k(surge_high, 1000), max(1, int(round(max_s))))
# --- twin end ---


# ---------------------------------------------------------------------------
# CRC-16/CCITT-FALSE
# ---------------------------------------------------------------------------

def crc16(data: bytes) -> int:
    """
    CRC-16/CCITT-FALSE

    Polynomial : 0x1021
    Initial    : 0xFFFF
    RefIn      : False
    RefOut     : False
    XorOut     : 0x0000
    """
    crc = 0xFFFF

    for byte in data:
        crc ^= byte << 8

        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF

    return crc


# ---------------------------------------------------------------------------
# Packet
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Packet:
    packet_type: int
    sequence: int
    payload: bytes = b""


def encode_packet(packet_type: int, sequence: int, payload: bytes = b"") -> bytes:
    """
    Build a complete wire-format packet.
    """

    if not 0 <= packet_type <= 0xFF:
        raise ValueError("packet_type must be 0-255")

    if not 0 <= sequence <= 0xFF:
        raise ValueError("sequence must be 0-255")

    if len(payload) > MAX_PAYLOAD_SIZE:
        raise ValueError(
            f"Payload too large: {len(payload)} > {MAX_PAYLOAD_SIZE}"
        )

    length = len(payload)

    body = bytes([
        packet_type,
        sequence,
        length,
    ]) + payload

    checksum = crc16(body)

    frame = (
        bytes([HEADER_1, HEADER_2])
        + body
        + checksum.to_bytes(2, byteorder="little")
    )

    return frame


# ---------------------------------------------------------------------------
# Streaming decoder
# ---------------------------------------------------------------------------

class PacketDecoder:
    """
    Incremental byte-stream decoder.

    Feed arbitrary chunks of serial data into feed().
    Complete packets are returned as Packet objects.

    Invalid packets are discarded safely.
    The decoder automatically resynchronizes on AA 55.
    """

    WAIT_HEADER_1 = 0
    WAIT_HEADER_2 = 1
    WAIT_TYPE = 2
    WAIT_SEQUENCE = 3
    WAIT_LENGTH = 4
    WAIT_PAYLOAD = 5
    WAIT_CRC_LOW = 6
    WAIT_CRC_HIGH = 7

    def __init__(self):
        self.reset()

    def reset(self):
        self.state = self.WAIT_HEADER_1

        self.packet_type = 0
        self.sequence = 0
        self.length = 0

        self.payload = bytearray()

        self.crc_low = 0
        self.crc_high = 0

    def feed(self, data: bytes) -> list[Packet]:
        """
        Feed any number of received bytes into the decoder.

        Returns every complete valid packet found.
        """

        packets = []

        for byte in data:
            packet = self._process_byte(byte)

            if packet is not None:
                packets.append(packet)

        return packets

    def _process_byte(self, byte: int) -> Packet | None:

        if self.state == self.WAIT_HEADER_1:

            if byte == HEADER_1:
                self.state = self.WAIT_HEADER_2

            return None

        # ---------------------------------------------------------------
        # Header byte 2
        # ---------------------------------------------------------------

        if self.state == self.WAIT_HEADER_2:

            if byte == HEADER_2:
                self.state = self.WAIT_TYPE

            elif byte == HEADER_1:
                # Stay here because this AA could be the first byte
                # of a new AA 55 header.
                self.state = self.WAIT_HEADER_2

            else:
                self.state = self.WAIT_HEADER_1

            return None

        # ---------------------------------------------------------------
        # Packet type
        # ---------------------------------------------------------------

        if self.state == self.WAIT_TYPE:

            self.packet_type = byte
            self.state = self.WAIT_SEQUENCE
            return None

        # ---------------------------------------------------------------
        # Sequence
        # ---------------------------------------------------------------

        if self.state == self.WAIT_SEQUENCE:

            self.sequence = byte
            self.state = self.WAIT_LENGTH
            return None

        # ---------------------------------------------------------------
        # Payload length
        # ---------------------------------------------------------------

        if self.state == self.WAIT_LENGTH:

            self.length = byte

            if self.length > MAX_PAYLOAD_SIZE:
                self.reset()
                return None

            self.payload.clear()

            if self.length == 0:
                self.state = self.WAIT_CRC_LOW
            else:
                self.state = self.WAIT_PAYLOAD

            return None

        # ---------------------------------------------------------------
        # Payload
        # ---------------------------------------------------------------

        if self.state == self.WAIT_PAYLOAD:

            self.payload.append(byte)

            if len(self.payload) >= self.length:
                self.state = self.WAIT_CRC_LOW

            return None

        # ---------------------------------------------------------------
        # CRC low byte
        # ---------------------------------------------------------------

        if self.state == self.WAIT_CRC_LOW:

            self.crc_low = byte
            self.state = self.WAIT_CRC_HIGH
            return None

        # ---------------------------------------------------------------
        # CRC high byte
        # ---------------------------------------------------------------

        if self.state == self.WAIT_CRC_HIGH:

            self.crc_high = byte

            received_crc = (
                self.crc_low
                | (self.crc_high << 8)
            )

            body = bytes([
                self.packet_type,
                self.sequence,
                self.length,
            ]) + bytes(self.payload)

            calculated_crc = crc16(body)

            packet = None

            if received_crc == calculated_crc:
                packet = Packet(
                    packet_type=self.packet_type,
                    sequence=self.sequence,
                    payload=bytes(self.payload),
                )

            self.reset()

            return packet

        self.reset()
        return None
