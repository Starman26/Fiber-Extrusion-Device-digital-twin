
import time

from .serial_manager import SerialManager
from .protocol import PacketType


def main():
    #print("Starting FrED extruder test...")

    manager = SerialManager()

    if not manager.open_port():
        #print("Could not connect to ESP32.")
        return

    manager.start()

    #print("ESP32 connected.")

    try:
        # ---------------------------------------------------------
        # EXTRUDER ON
        # ---------------------------------------------------------
        #
        # active = 1
        # RPM = 0.35
        # RPM * 1000 = 350
        #
        # 350 = 0x0000015E
        # Little endian = 5E 01 00 00
        #
        payload = bytes([
            1,          # active
            0x10,       # RPM scaled, byte 0
            0x27,       # RPM scaled, byte 1
            0x00,       # RPM scaled, byte 2
            0x00        # RPM scaled, byte 3
        ])

        #print("Extruder ON - 0.35 RPM")

        manager.send(
            PacketType.SET_EXTRUDER,
            payload
        )

        # Let it run briefly.
        time.sleep(5)

        # ---------------------------------------------------------
        # STOP ALL
        # ---------------------------------------------------------
        #print("STOP_ALL")

        manager.send(
            PacketType.STOP_ALL,
            b""
        )

        # Give the ESP32 time to process the command.
        time.sleep(1)

    finally:
        manager.stop()


if __name__ == "__main__":
    main()
