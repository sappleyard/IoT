#!/usr/bin/env python3
"""Numbers: the propagation fit with air absorption fixed, one L1 per arrival stream (Section V).

The free fit of summary.py gives a negative alpha, because the two arrival streams sit at
nearly fixed distances and the farther one is louder. So alpha is fixed at the ISO 9613-1
value and L1 is fitted to each stream on its own. Same passes as summary.py: fixed-wing, risen
at least HEARD_RISE_DB above background, within the range where 90% of passes are heard, with
the background energy subtracted.

    python3 analysis/propagation_fit.py

Needs the training copy of the database (model/data/noise.db, from model/database.py).
"""

import sqlite3
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from summary import DB, HEARD_RISE_DB, complete_range, fit_propagation, load, pass_levels  # noqa

ALPHA = 1.9           # dB/km, ISO 9613-1 at 500 Hz, 10 C, 70% relative humidity
STREAM_SPLIT_KM = 1.2  # passes nearer than this are the near stream


def main():
    mics, passes, _, _ = load(sqlite3.connect(DB))
    for name, mic in mics.items():
        p = pass_levels(mic, passes)
        slant, lamax, bg, heli = p.T
        fixed = heli == 0
        slant, lamax, bg = slant[fixed], lamax[fixed], bg[fixed]
        l1_free, alpha_free, rms_free, n_free, max_km = fit_propagation(slant, lamax, bg)
        heard = (lamax - bg >= HEARD_RISE_DB) & (slant < max_km)
        r = slant[heard]
        aircraft = 10 * np.log10(10 ** (lamax[heard] / 10) - 10 ** (bg[heard] / 10))
        y = aircraft + 20 * np.log10(r) + ALPHA * (r - 1)      # L1 for each pass
        near = r < STREAM_SPLIT_KM
        l1 = {s: y[m].mean() for s, m in (("near", near), ("far", ~near))}
        resid = np.where(near, y - l1["near"], y - l1["far"])
        rms = np.sqrt(np.mean(resid ** 2))
        r_near, r_far = np.median(r[near]), np.median(r[~near])
        spreading = 20 * np.log10(r_far / r_near)
        louder = aircraft[~near].mean() - aircraft[near].mean()
        print(f"Mic {name}: free fit L1 {l1_free:.1f} dB(A), alpha {alpha_free:.1f} dB/km, "
              f"rms {rms_free:.1f} dB, {n_free} passes within {max_km:.1f} km")
        print(f"  alpha fixed at {ALPHA} dB/km: L1 near stream {l1['near']:.1f} dB(A) "
              f"({near.sum()} passes), far stream {l1['far']:.1f} dB(A) ({(~near).sum()} passes), "
              f"rms {rms:.1f} dB")
        print(f"  spreading alone would make the far stream {spreading:.1f} dB quieter; "
              f"it is {louder:.1f} dB louder on average")


if __name__ == "__main__":
    main()
