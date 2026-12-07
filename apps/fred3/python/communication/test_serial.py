import time

from python.communication.protocol import PacketType
from python.communication.serial_manager import SerialManager


def main():

    manager = SerialManager()

    print("Starting FrED serial communication test...")

    if not manager.start():
        print("Could not connect to ESP32.")
        return

    print("ESP32 connected.")
    print("Sending heartbeat packets...")

    try:

        while True:

            manager.send(PacketType.HEARTBEAT)

            time.sleep(0.1)

    except KeyboardInterrupt:

        print("\nStopping test...")

    finally:

        manager.stop()


if __name__ == "__main__":
    main()
