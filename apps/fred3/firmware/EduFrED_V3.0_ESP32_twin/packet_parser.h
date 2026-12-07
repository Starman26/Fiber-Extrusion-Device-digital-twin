#ifndef FRED_PACKET_PARSER_H
#define FRED_PACKET_PARSER_H

#include <Arduino.h>
#include "protocol.h"


class PacketParser
{
public:

    enum State
    {
        WAIT_HEADER_1,
        WAIT_HEADER_2,
        WAIT_TYPE,
        WAIT_SEQUENCE,
        WAIT_LENGTH,
        WAIT_PAYLOAD,
        WAIT_CRC_LOW,
        WAIT_CRC_HIGH
    };

    PacketParser()
    {
        reset();
    }


    void reset()
    {
        state = WAIT_HEADER_1;

        packet.type = 0;
        packet.sequence = 0;
        packet.length = 0;

        payloadIndex = 0;

        crcLow = 0;
        crcHigh = 0;
    }


    bool processByte(uint8_t byte)
    {
        switch (state)
        {
            case WAIT_HEADER_1:

                if (byte == PACKET_START_1)
                {
                    state = WAIT_HEADER_2;
                }

                break;


            case WAIT_HEADER_2:

                if (byte == PACKET_START_2)
                {
                    state = WAIT_TYPE;
                }
                else if (byte == PACKET_START_1)
                {
                    // This byte could be the first byte of a
                    // new header.
                    state = WAIT_HEADER_2;
                }
                else
                {
                    state = WAIT_HEADER_1;
                }

                break;


            case WAIT_TYPE:

                packet.type = byte;
                state = WAIT_SEQUENCE;

                break;


            case WAIT_SEQUENCE:

                packet.sequence = byte;
                state = WAIT_LENGTH;

                break;


            case WAIT_LENGTH:

                packet.length = byte;

                if (packet.length > MAX_PAYLOAD_SIZE)
                {
                    reset();
                    break;
                }

                payloadIndex = 0;

                if (packet.length == 0)
                {
                    state = WAIT_CRC_LOW;
                }
                else
                {
                    state = WAIT_PAYLOAD;
                }

                break;


            case WAIT_PAYLOAD:

                packet.payload[payloadIndex++] = byte;

                if (payloadIndex >= packet.length)
                {
                    state = WAIT_CRC_LOW;
                }

                break;


            case WAIT_CRC_LOW:

                crcLow = byte;
                state = WAIT_CRC_HIGH;

                break;


            case WAIT_CRC_HIGH:

                crcHigh = byte;

                if (validateCRC())
                {
                    state = WAIT_HEADER_1;
                    return true;
                }

                reset();

                break;
        }

        return false;
    }


    const FredPacket &getPacket() const
    {
        return packet;
    }


private:

    State state;

    FredPacket packet;

    uint8_t payloadIndex;

    uint8_t crcLow;
    uint8_t crcHigh;


    bool validateCRC()
    {
        uint16_t receivedCRC =
            (uint16_t)crcLow |
            ((uint16_t)crcHigh << 8);

        uint8_t body[MAX_PAYLOAD_SIZE + 3];

        body[0] = packet.type;
        body[1] = packet.sequence;
        body[2] = packet.length;

        for (uint8_t i = 0; i < packet.length; i++)
        {
            body[3 + i] = packet.payload[i];
        }

        uint16_t calculatedCRC = crc16(
            body,
            3 + packet.length
        );

        return receivedCRC == calculatedCRC;
    }
};

#endif