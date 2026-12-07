import time

from python.communication.protocol import PacketType
from python.communication.serial_manager import SerialManager


def main():
    manager = SerialManager()

    print("Starting FrED fan test...")

    if not manager.start():
        print("Could not connect to ESP32.")
        return

    print("ESP32 connected.")

    try:
        # ----------------------------------------------------
        # Fan ON at 25%
        # ----------------------------------------------------
        print("Fan ON - 25%")

        manager.send(
            PacketType.SET_FAN,
            bytes([1, 64])
        )

        time.sleep(3.0)

        # ----------------------------------------------------
        # Fan OFF
        # ----------------------------------------------------
        print("Fan OFF")

        manager.send(
            PacketType.SET_FAN,
            bytes([0, 64])
        )

        time.sleep(1.0)

        # ----------------------------------------------------
        # Fan ON at 50%
        # ----------------------------------------------------
        print("Fan ON - 50%")

        manager.send(
            PacketType.SET_FAN,
            bytes([1, 128])
        )

        time.sleep(3.0)

        # ----------------------------------------------------
        # STOP EVERYTHING
        # ----------------------------------------------------
        print("STOP_ALL")

        manager.send(PacketType.STOP_ALL)

        time.sleep(1.0)

    except KeyboardInterrupt:
        print("\nStopping test...")

    finally:
        manager.stop()


if __name__ == "__main__":
    main()
