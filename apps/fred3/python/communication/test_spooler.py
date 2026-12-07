
import time

from .serial_manager import SerialManager
from .protocol import PacketType


def main():
    print("Starting FrED spooler test...")

    manager = SerialManager()

    if not manager.open_port():
        print("Could not connect to ESP32.")
        return

    manager.start()

    print("ESP32 connected.")

    try:
        # ---------------------------------------------------------
        # SPOOLER ON - 25%
        # ---------------------------------------------------------

        payload = bytes([
            1,      # active
            64      # PWM duty ≈ 25%
        ])

        print("Spooler ON - 25%")

        manager.send(
            PacketType.SET_SPOOLER,
            payload
        )

        time.sleep(5)

        # ---------------------------------------------------------
        # STOP ALL
        # ---------------------------------------------------------

        print("STOP_ALL")

        manager.send(
            PacketType.STOP_ALL,
            b""
        )

        time.sleep(1)

    finally:
        manager.stop()


if __name__ == "__main__":
    main()
