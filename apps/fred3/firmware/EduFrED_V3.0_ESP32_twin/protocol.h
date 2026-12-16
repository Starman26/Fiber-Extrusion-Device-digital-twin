#ifndef FRED_PROTOCOL_H
#define FRED_PROTOCOL_H

#include <Arduino.h>

// -----------------------------------------------------------------------------
// Protocol constants
// -----------------------------------------------------------------------------

static const uint8_t PACKET_START_1 = 0xAA;
static const uint8_t PACKET_START_2 = 0x55;

static const uint8_t MAX_PAYLOAD_SIZE = 64;

// Packet types

enum PacketType : uint8_t
{
    PACKET_HEARTBEAT          = 0x01,
    PACKET_ACK                = 0x02,
    PACKET_NACK               = 0x03,

    PACKET_SET_EXTRUDER       = 0x10,
    PACKET_SET_FAN            = 0x11,
    PACKET_SET_HEATER         = 0x12,
    PACKET_SET_TEMPERATURE_PID = 0x13,
    PACKET_SET_SPOOLER        = 0x14,
    PACKET_SET_MOTOR_PID      = 0x15,
    PACKET_SET_DIAMETER_PID   = 0x16,
    PACKET_SET_DIAMETER_CONTROL = 0x17,
    PACKET_SET_FAULT          = 0x18, // fault layer of the _twin firmware (digital-twin study)

    PACKET_STOP_ALL           = 0x20,

    PACKET_STATUS             = 0x30,
    PACKET_FAULT              = 0x31
};

enum NackReason : uint8_t
{
    NACK_UNKNOWN_PACKET = 0x01,
    NACK_INVALID_PAYLOAD = 0x02
};


// -----------------------------------------------------------------------------
// CRC-16/CCITT-FALSE
// -----------------------------------------------------------------------------

uint16_t crc16(const uint8_t *data, size_t length)
{
    uint16_t crc = 0xFFFF;

    for (size_t i = 0; i < length; i++)
    {
        crc ^= ((uint16_t)data[i] << 8);

        for (uint8_t bit = 0; bit < 8; bit++)
        {
            if (crc & 0x8000)
            {
                crc = (uint16_t)((crc << 1) ^ 0x1021);
            }
            else
            {
                crc = (uint16_t)(crc << 1);
            }
        }
    }

    return crc;
}


// -----------------------------------------------------------------------------
// Packet structure
// -----------------------------------------------------------------------------

struct FredPacket
{
    uint8_t type;
    uint8_t sequence;
    uint8_t length;

    uint8_t payload[MAX_PAYLOAD_SIZE];
};


// -----------------------------------------------------------------------------
// Packet encoder
// -----------------------------------------------------------------------------

size_t encodePacket(
    uint8_t type,
    uint8_t sequence,
    const uint8_t *payload,
    uint8_t length,
    uint8_t *output)
{
    if (length > MAX_PAYLOAD_SIZE)
    {
        return 0;
    }

    output[0] = PACKET_START_1;
    output[1] = PACKET_START_2;

    output[2] = type;
    output[3] = sequence;
    output[4] = length;

    for (uint8_t i = 0; i < length; i++)
    {
        output[5 + i] = payload[i];
    }

    uint16_t crc = crc16(
        &output[2],
        3 + length
    );

    output[5 + length] = crc & 0xFF;
    output[6 + length] = (crc >> 8) & 0xFF;

    return 7 + length;
}

#endif