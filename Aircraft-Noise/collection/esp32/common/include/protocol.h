// The packet each node sends to the bridge every second. Shared by both firmwares.
#pragma once

#include <stdint.h>

#define RADIO_CHANNEL 1   // radio channel used by all boards

// The MAC addresses of the bridge and the nodes. Only these boards can talk to each other.
static const uint8_t BRIDGE_MAC[6] = {0x28, 0x05, 0xA5, 0x34, 0x6B, 0x38};
#define NUM_NODES 2
static const uint8_t NODE_MACS[NUM_NODES][6] = {
    {0x28, 0x05, 0xA5, 0x35, 0xB6, 0x50},   // node A (mic A)
    {0x28, 0x05, 0xA5, 0x35, 0xE0, 0xEC},   // node B (mic B)
};

#define PROTOCOL_VERSION 2
#define NUM_BANDS 7       // octave bands from 63 Hz to 4 kHz

#define FLAG_MIC_FAULT 0x01   // the mic is dead or disconnected

// One second of sound from one node, as levels only. No audio leaves the node.
// Levels are uncalibrated. The Pi adds each mic's calibration offset.
typedef struct __attribute__((packed)) {
    uint8_t  version;          // PROTOCOL_VERSION
    uint8_t  flags;            // FLAG_*
    uint16_t seq;              // counts up each second, so gaps are lost packets
    uint32_t uptime_ms;        // time since start, so a drop means a restart
    float    laeq;             // A-weighted level over the second, dB(A)
    float    lamax;            // loudest 125 ms of the second, dB(A)
    float    bands[NUM_BANDS]; // unweighted level in each octave band, dB
} LevelsPacket;

_Static_assert(sizeof(LevelsPacket) == 44, "LevelsPacket layout changed: bump PROTOCOL_VERSION");
