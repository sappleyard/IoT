"""The model input: one mic's last WINDOW_S seconds of levels, minus that mic's background.

Used by both training and the live announcer, so the two always match.

A window is 9 channels (LAeq, LAmax and 7 octave bands) by WINDOW_S seconds. The background is
the median of each channel over the BG_MINUTES whole minutes before the window starts, so every
value is in dB above the usual level. An exported model records these settings, and the
detector refuses a model trained on different ones.

"""

import warnings

import numpy as np

BANDS_HZ = [63, 125, 250, 500, 1000, 2000, 4000]
CHANNELS = ["laeq", "lamax"] + [f"band_{hz}" for hz in BANDS_HZ]
WINDOW_S = 30      # seconds in each window, past only so it can run live
FILL_GAP_S = 2     # gaps of up to 2 s are filled with the last value
BG_MINUTES = 3     # background is the median of the 3 whole minutes before the window

# How far back a window's input reaches, including the background minutes.
HISTORY_S = WINDOW_S + 60 * (BG_MINUTES + 1)


def settings():
    """The feature settings, as saved with an exported model."""
    return {"channels": CHANNELS, "window_s": WINDOW_S, "fill_gap_s": FILL_GAP_S,
            "bg_minutes": BG_MINUTES}


def to_grid(rows):
    """Puts one mic's rows on a whole-second grid starting on a minute: (t0, values[n, 9]).
        Missing and mic-fault seconds are NaN.
    """
    ts, values, flags = rows[:, 0], rows[:, 1:-1], rows[:, -1]
    t0 = int(ts.min() // 60 * 60)
    n = int((ts.max() - t0) // 60 + 1) * 60
    grid = np.full((n, len(CHANNELS)), np.nan, dtype=np.float32)
    idx = np.round(ts - t0).astype(int)
    keep = idx < n
    grid[idx[keep]] = values[keep]
    # Fill short gaps with the last value so one lost packet does not spoil every window.
    # Longer gaps and mic faults stay NaN.
    received = ~np.isnan(grid[:, 0])
    last = np.maximum.accumulate(np.where(received, np.arange(n), -1))
    fill = ~received & (last >= 0) & (np.arange(n) - last <= FILL_GAP_S)
    grid[fill] = grid[last[fill]]
    grid[idx[(flags > 0) & keep]] = np.nan
    return t0, grid


def minute_background(grid):
    """Background per minute: the median of each channel over the previous BG_MINUTES.
        NaN where fewer than half those seconds were received.
    """
    minutes = grid.reshape(-1, 60, grid.shape[1])
    m = len(minutes)
    bg = np.full((m, grid.shape[1]), np.nan, dtype=np.float32)
    if m <= BG_MINUTES:
        return bg
    stacked = np.concatenate([minutes[i:m - BG_MINUTES + i] for i in range(BG_MINUTES)], axis=1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)   # all-NaN minutes
        med = np.nanmedian(stacked, axis=1)
    enough = (~np.isnan(stacked[:, :, 0])).sum(axis=1) >= BG_MINUTES * 30
    med[~enough] = np.nan
    bg[BG_MINUTES:] = med
    return bg


def windows(grid, bg, ends):
    """The windows ending at the given seconds, with background subtracted: (N, 9, WINDOW_S).
        A window with any NaN cannot be judged.
    """
    starts = np.asarray(ends) - WINDOW_S + 1
    x = grid[starts[:, None] + np.arange(WINDOW_S)].transpose(0, 2, 1)
    return x - bg[starts // 60][:, :, None]
