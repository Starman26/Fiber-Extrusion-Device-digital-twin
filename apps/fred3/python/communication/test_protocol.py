
from python.communication.protocol import (
    Packet,
    PacketDecoder,
    PacketType,
    encode_packet,
)


def main():
    # ---------------------------------------------------------------
    # Build a heartbeat packet
    # ---------------------------------------------------------------

    packet = encode_packet(
        PacketType.HEARTBEAT,
        sequence=1,
        payload=b"",
    )

    print("Encoded packet:")
    print(" ".join(f"{byte:02X}" for byte in packet))

    # ---------------------------------------------------------------
    # Decode it
    # ---------------------------------------------------------------

    decoder = PacketDecoder()
    packets = decoder.feed(packet)

    assert len(packets) == 1

    decoded = packets[0]

    assert decoded.packet_type == PacketType.HEARTBEAT
    assert decoded.sequence == 1
    assert decoded.payload == b""

    print("\nDecoded packet:")
    print(f"Type     : 0x{decoded.packet_type:02X}")
    print(f"Sequence : {decoded.sequence}")
    print(f"Payload  : {decoded.payload}")

    print("\nPROTOCOL TEST PASSED")


if __name__ == "__main__":
    main()
