// The INMP441 microphone, reduced to a few levels per second.
#pragma once

#include <stdbool.h>

#include "esp_err.h"
#include "protocol.h"

typedef struct {
    float laeq;              // A-weighted level over the second, dB(A)
    float lamax;             // loudest 125 ms, dB(A)
    float bands[NUM_BANDS];  // unweighted octave-band levels, dB
    bool fault;              // mic dead or disconnected
} mic_levels_t;

esp_err_t mic_init(void);

// Listens for one second and measures it. Levels are uncalibrated.
esp_err_t mic_measure_second(mic_levels_t *out);
