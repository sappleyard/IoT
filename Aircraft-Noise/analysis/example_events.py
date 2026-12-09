#!/usr/bin/env python3
"""Figure: two example events, 90 s each, on the same mic (main text).

Top: a real approach from the log, a fixed-wing pass close overhead, with its ADS-B slant
distance on the right axis and a line at t_arr = closest approach + r/c. Bottom: a loud road
event of similar peak LAmax with no airborne aircraft within NEAR_KM slant for QUIET_S either
side while ADS-B was logging (summary.py's quiet rule, with 5 km for its 15 km: near Heathrow
some aircraft is nearly always within 15 km by day). Each: LAeq,1s and LAmax lines, and the seven
octave bands as a heat strip (time x band, colour = band level in dB).

The events are picked automatically (see pick_aircraft, pick_road; both on the same mic) from
the training copy of the database (model/data/noise.db); --at-road chooses another road event.

    python3 analysis/example_events.py
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import summary                                       # noqa: E402
from summary import DB, HELICOPTER, QUIET_S, SPEED_OF_SOUND, load, local_hours, window  # noqa
summary.QUIET_KM = 5                                 # load() and quiet_mask() read it

FIGURES = HERE / "figures"
HALF_S = 45                  # 90 s windows
MAX_SLANT_KM = 1.2           # "close overhead"
NEAR_KM = 5                  # the road event has no aircraft this close
PEAK_MATCH_DB = 3            # and a peak LAmax within this of the aircraft's
ISOLATED_S = 60              # the aircraft example has no other pass this close in time
PEAK_NEAR_S = 5              # and its loudest second this close to t_arr
SMOOTH_S = 9                 # the aircraft's hump is judged on LAeq smoothed over this
SPIKE_DB = 6                 # and its LAmax may not spike more than this above the hump
ROAD_MAX_S = 15              # the road event's run above background + 6 dB is this short
DAY_HOURS = range(9, 20)


def background(m, t):
    """The median LAeq of 120-30 s before t."""
    k, j = window(m["ts"], t - 120, t - 30)
    return np.median(m["laeq"][k:j]) if j - k > 30 else np.nan


def complete(m, t):
    i, j = window(m["ts"], t - HALF_S, t + HALF_S)
    return j - i >= 2 * HALF_S - 2


def smooth(v, n=SMOOTH_S):
    return np.convolve(v, np.ones(n) / n, mode="same")


def pick_aircraft(db, mics):
    """A clean close fixed-wing pass on either mic: daytime, complete data, no other pass within
    ISOLATED_S, the SMOOTH_S-s mean LAeq peaking within PEAK_NEAR_S of t_arr, and LAmax spiking
    at most SPIKE_DB above that smooth hump (no road noise on top). Of those, the largest
    smoothed rise above background first: a list of (mic, peak, hex, callsign, closest, slant,
    t_arr)."""
    rows = db.execute("SELECT hex, callsign, closest_ts, closest_slant_km, category FROM passes "
                      "ORDER BY closest_ts").fetchall()
    closest = np.array([r[2] for r in rows])
    found = []
    for k, (hex_, callsign, ts, slant, category) in enumerate(rows):
        t_arr = ts + slant * 1000 / SPEED_OF_SOUND
        if slant >= MAX_SLANT_KM or category == HELICOPTER:
            continue
        if time.localtime(t_arr).tm_hour not in DAY_HOURS:
            continue
        if np.abs(np.delete(closest, k) - ts).min() < ISOLATED_S:
            continue
        for name, m in mics.items():
            if not complete(m, t_arr):
                continue
            i, j = window(m["ts"], t_arr - HALF_S, t_arr + HALF_S)
            hump = smooth(m["laeq"][i:j])
            at = np.argmax(hump[SMOOTH_S:-SMOOTH_S]) + SMOOTH_S
            if abs(m["ts"][i + at] - t_arr) > PEAK_NEAR_S:
                continue
            if m["lamax"][i:j].max() - hump.max() > SPIKE_DB:
                continue
            rise = hump[at] - background(m, t_arr)
            found.append((rise, name, m["lamax"][i:j].max(), hex_, callsign, ts, slant, t_arr))
    found.sort(reverse=True)
    print(f"{len(found)} clean close passes")
    return [f[1:] for f in found]


def pick_road(m, near_times, coverage, target_peak):
    """A daytime peak with no aircraft near (the quiet rule) whose LAmax is closest to target."""
    quiet = summary.quiet_mask(m["ts"], near_times, coverage)
    day = np.isin(local_hours(m["ts"]), list(DAY_HOURS))
    cand = np.flatnonzero(quiet & day & (np.abs(m["lamax"] - target_peak) < PEAK_MATCH_DB))
    # a local maximum of its own 20 s, with the whole 90 s quiet and complete
    best, best_score = None, -1
    for c in cand[::3]:
        t = m["ts"][c]
        i, j = window(m["ts"], t - 10, t + 10)
        if m["lamax"][i:j].max() > m["lamax"][c]:
            continue
        k, n = window(m["ts"], t - HALF_S, t + HALF_S)
        if n - k < 2 * HALF_S - 2 or not quiet[k:n].all():
            continue
        # one dominant, short event: how far the peak stands above the rest of the 90 s
        loud = m["lamax"][k:n] > background(m, t) + 6
        if np.abs(m["ts"][k:n][loud] - t).max() > ROAD_MAX_S:
            continue
        rest = np.abs(m["ts"][k:n] - t) > 8
        score = m["lamax"][c] - m["lamax"][k:n][rest].max()
        if score > best_score:
            best, best_score = t, score
    return best


def slant_track(db, hex_, t0, t1, meta):
    rx_alt = float(meta.get("receiver_alt_m", 0))
    geoid_ft = float(meta.get("geoid_m", 0)) / 0.3048
    rows = np.array(db.execute(
        "SELECT ts, dist_km, coalesce(alt_geom_ft - ?, alt_baro_ft) FROM aircraft_positions "
        "WHERE hex = ? AND ts BETWEEN ? AND ? ORDER BY ts", (geoid_ft, hex_, t0, t1)).fetchall(),
        dtype=float).reshape(-1, 3)
    return rows[:, 0], np.hypot(rows[:, 1], (rows[:, 2] * 0.3048 - rx_alt) / 1000)


def draw(ax_line, ax_strip, m, centre, title, vmin, vmax):
    i, j = window(m["ts"], centre - HALF_S, centre + HALF_S)
    t = m["ts"][i:j] - centre
    ax_line.plot(t, m["laeq"][i:j], color="#1f77b4", lw=1, label="LAeq,1 s")
    ax_line.plot(t, m["lamax"][i:j], color="#ff7f0e", lw=1, label="LAmax")
    bg = background(m, centre)
    ax_line.axhline(bg, color="#999999", lw=0.6, ls=":", label=f"background {bg:.0f} dB(A)")
    ax_line.set_ylabel("dB(A)", fontsize=6.5)
    ax_line.set_title(title, fontsize=7, loc="left")
    edges = np.r_[t - 0.5, t[-1] + 0.5]
    mesh = ax_strip.pcolormesh(edges, np.arange(8) - 0.5, m["bands"][i:j].T, cmap="magma",
                               vmin=vmin, vmax=vmax, shading="flat")
    ax_strip.set_yticks(range(7), ["63", "125", "250", "500", "1k", "2k", "4k"], fontsize=5)
    ax_strip.set_ylabel("band (Hz)", fontsize=6)
    rise = m["lamax"][i:j].max() - bg
    # the contiguous run above background + 6 dB around the peak
    loud = m["lamax"][i:j] > bg + 6
    at = int(np.argmax(m["lamax"][i:j]))
    lo, hi = at, at
    while lo > 0 and loud[lo - 1]:
        lo -= 1
    while hi < len(loud) - 1 and loud[hi + 1]:
        hi += 1
    width = t[hi] - t[lo] + 1
    return mesh, m["lamax"][i:j].max(), rise, width


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--at-road", type=float, help="unix time of the road event's peak")
    args = parser.parse_args()
    db = sqlite3.connect(DB)
    mics, _, coverage, near_times = load(db)
    meta = dict(db.execute("SELECT key, value FROM meta").fetchall())

    # the clearest aircraft that has a road event of matching peak on the same mic
    for mic, peak, hex_, callsign, closest, slant, t_arr in pick_aircraft(db, mics)[:40]:
        m = mics[mic]
        road = args.at_road or pick_road(m, near_times, coverage, peak)
        if road:
            break
    i, j = window(m["ts"], t_arr - HALF_S, t_arr + HALF_S)
    k, n = window(m["ts"], road - HALF_S, road + HALF_S)
    bands = np.r_[m["bands"][i:j].ravel(), m["bands"][k:n].ravel()]
    vmin, vmax = np.percentile(bands, [2, 99.5])

    fig = plt.figure(figsize=(7.2, 4.45))
    g = fig.add_gridspec(7, 1, height_ratios=[2.2, 0.9, 0.35, 2.2, 0.9, 1.0, 0.1], hspace=0.08)
    a1, s1 = fig.add_subplot(g[0]), fig.add_subplot(g[1])
    a2, s2 = fig.add_subplot(g[3]), fig.add_subplot(g[4])
    for ax in (s1, a2, s2):
        ax.sharex(a1)

    when = time.strftime("%-d %b %H:%M", time.localtime(t_arr))
    _, apeak, arise, awidth = draw(a1, s1, m, t_arr,
                                   f"(a) aircraft: {callsign.strip()} closest {slant * 1000:.0f} m, "
                                   f"mic {mic}, {when}", vmin, vmax)
    ts, sl = slant_track(db, hex_, t_arr - HALF_S - 10, t_arr + HALF_S + 10, meta)
    right = a1.twinx()
    right.plot(ts - t_arr, sl, color="#2ca02c", lw=1, ls="--", label="ADS-B slant distance")
    right.set_ylabel("slant (km)", fontsize=6.5, color="#2ca02c")
    right.set_ylim(0, max(4, sl.max() if len(sl) else 4))
    right.tick_params(labelsize=6, colors="#2ca02c")
    lag = t_arr - closest
    for ax in (a1, s1):
        ax.axvline(0, color="black", lw=0.8)
        ax.axvline(-lag, color="#2ca02c", lw=0.8, ls="--")

    when = time.strftime("%-d %b %H:%M", time.localtime(road))
    mesh, rpeak, rrise, rwidth = draw(a2, s2, m, road,
                                      f"(b) road event, no aircraft within {NEAR_KM} km for {QUIET_S} s either side, "
                                      f"mic {mic}, {when}", vmin, vmax)
    for ax in (a1, a2):
        ax.set_ylim(min(a1.get_ylim()[0], a2.get_ylim()[0]), max(apeak, rpeak) + 6)
    y0 = a1.get_ylim()[0] + 1
    a1.text(-lag - 0.5, y0, "closest\napproach", fontsize=5.3, ha="right", va="bottom",
            color="#2ca02c")
    a1.text(0.5, y0, f"t_arr\n(+ r/c = {lag:.1f} s)", fontsize=5.3, ha="left", va="bottom")
    h1, l1 = a1.get_legend_handles_labels()
    h2, l2 = right.get_legend_handles_labels()
    a1.legend(h1 + h2, l1 + l2, fontsize=5.3, frameon=False, loc="upper left", ncol=2)
    a2.legend(fontsize=5.3, frameon=False, loc="upper left", ncol=3)
    a1.text(0.99, 0.95, f"peak {apeak:.0f} dB(A), +{arise:.0f} dB, {awidth:.0f} s above +6 dB",
            transform=a1.transAxes, ha="right", va="top", fontsize=5.8)
    a2.text(0.99, 0.95, f"peak {rpeak:.0f} dB(A), +{rrise:.0f} dB, {rwidth:.0f} s above +6 dB",
            transform=a2.transAxes, ha="right", va="top", fontsize=5.8)
    s2.set_xlabel("time from t_arr (a) or from the peak (b), s", fontsize=6.5)
    s2.set_xlim(-HALF_S, HALF_S)
    for ax in (a1, s1, a2):
        ax.tick_params(labelbottom=False)
    for ax in (a1, s1, a2, s2):
        ax.tick_params(labelsize=6)
    holder = fig.add_subplot(g[6])                   # colour bar along the bottom, centred
    holder.set_axis_off()
    cax = holder.inset_axes([0.3, 0, 0.4, 1])
    bar = fig.colorbar(mesh, cax=cax, orientation="horizontal")
    bar.set_label("band level (dB)", fontsize=6)
    bar.ax.tick_params(labelsize=5.5)

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"example_events.{ext}", dpi=300, bbox_inches="tight")
    print(f"aircraft {callsign} {time.ctime(t_arr)} slant {slant:.2f} km lag {lag:.1f} s; "
          f"peak {apeak:.1f}/{arise:.1f}/{awidth:.0f}s; road {time.ctime(road)} "
          f"peak {rpeak:.1f}/{rrise:.1f}/{rwidth:.0f}s")


if __name__ == "__main__":
    main()
