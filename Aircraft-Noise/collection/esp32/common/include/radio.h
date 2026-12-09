// ESP-NOW radio between the boards, in long-range mode for better reach through walls.
// Every link is encrypted with the keys in secrets.h.
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

// Callbacks run in the Wi-Fi task, so they must return quickly.
typedef void (*radio_recv_cb_t)(const uint8_t mac[6], const uint8_t *data, int len, int rssi);
typedef void (*radio_sent_cb_t)(bool delivered);

// Starts the radio. Either callback can be NULL.
void radio_init(radio_recv_cb_t on_recv, radio_sent_cb_t on_sent);

// Adds a board as an encrypted peer. Its packets can only be read once it is added.
void radio_add_peer(const uint8_t mac[6]);

// Sends to a peer. Whether it arrived is reported to on_sent.
esp_err_t radio_send(const uint8_t mac[6], const void *data, size_t len);
