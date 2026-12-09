#!/usr/bin/env python3
"""Figure: announcement load per day: heard passes -> outside quiet hours -> announced.

From the announcer's log (announcer.db, table heard). Per complete local day:
  1. heard passes (a flight's rows within PASS_GAP_S of each other are one pass)
  2. of those, outside quiet hours (QUIET_FROM_HOUR to QUIET_UNTIL_HOUR, local)
  3. announced as rare (status 'announced', not a G.O.A.T. override)
  4. announced as A380 / 747 overrides (G.O.A.T.)
Announcing (v2) went live on 13 Nov; before that the announcer logged but was paused.

    python3 analysis/announcement_load.py           # copy announcer.db from the Pi, then plot
    python3 analysis/announcement_load.py --local   # use analysis/data/announcer.db
    python3 analysis/announcement_load.py --source dataset   # use dataset/data/announcements.csv
"""

import argparse
import csv
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
DB = HERE / "data" / "announcer.db"
FIGURES = HERE / "figures"
sys.path.insert(0, str(HERE.parent / "announcer"))
from aircraft_announcer.config import QUIET_FROM_HOUR, QUIET_UNTIL_HOUR   # noqa: E402

PASS_GAP_S = 600
DATASET = HERE.parent / "dataset" / "data" / "announcements.csv"
FIRST = date(2026, 11, 7)            # first complete day logged with the current model
UNTIL = date(2026, 11, 18)           # the report's last day is the day before
LIVE = date(2026, 11, 13)            # announcements switched on (v2)
SERIES = [("heard passes", "#c6dbef"), ("outside quiet hours", "#6baed6"),
          ("announced: rare", "#2171b5"), ("announced: A380 / 747", "#08306b")]


def load():
    rows = sqlite3.connect(DB).execute(
        "SELECT ts, hex, status, coalesce(text, '') FROM heard ORDER BY hex, ts").fetchall()
    passes, last = [], {}
    for ts, hex_, status, text in rows:
        new = ts - last.get(hex_, -1e12) > PASS_GAP_S
        last[hex_] = ts
        if new:
            passes.append([ts, False, False])
        if status == "announced":       # the pass's announcement, whichever row carried it
            passes[-1][1] = True
            passes[-1][2] = text.startswith("G.O.A.T.")
    return passes


def daily():
    """Per local day: heard passes, outside quiet hours, announced rare, announced A380 / 747."""
    days = {}
    for ts, announced, goat in load():
        t = datetime.fromtimestamp(ts)
        c = days.setdefault(t.date(), [0, 0, 0, 0])
        c[0] += 1
        c[1] += not (t.hour >= QUIET_FROM_HOUR or t.hour < QUIET_UNTIL_HOUR)
        c[2] += announced and not goat
        c[3] += announced and goat
    return days


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--source", choices=("dataset", "db"), default="db")
    parser.add_argument("--until", type=date.fromisoformat, default=UNTIL,
                        help="first day left out (%(default)s)")
    args = parser.parse_args()
    if args.source == "db" and not args.local:
        DB.parent.mkdir(exist_ok=True)
        subprocess.run(["scp", "-q", "sebpi@sebpi:aircraft-noise-data/announcer.db", str(DB)],
                       check=True)

    days = daily() if args.source == "db" else {
        date.fromisoformat(r[0]): [int(v) for v in r[1:]]
        for r in list(csv.reader(open(DATASET)))[1:]}
    days = {d: c for d, c in days.items() if FIRST <= d < args.until}
    dates = sorted(days)
    counts = np.array([days[d] for d in dates], dtype=float)

    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    x = np.arange(len(dates))
    w = 0.2
    for k, (label, colour) in enumerate(SERIES):
        y = counts[:, k].copy()
        if k >= 2:
            y[[d < LIVE for d in dates]] = np.nan          # not announcing yet
        ax.bar(x + (k - 1.5) * w, y, w, color=colour, label=label, edgecolor="none")
    ax.set_yscale("log")
    ax.set_ylim(0.8, 30000)
    ax.set_yticks([1, 10, 100, 1000])
    ax.set_yticklabels(["1", "10", "100", "1000"])
    ax.set_xticks(x, [d.strftime("%a\n%-d %b") for d in dates], fontsize=6.5)
    ax.tick_params(axis="y", labelsize=7)
    ax.set_ylabel("per day (log scale)", fontsize=7.5)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)

    paused = sum(d < LIVE for d in dates)
    if paused:
        ax.axvspan(-0.5, paused - 0.5, color="#eeeeee", lw=0, zorder=0)
        ax.text((paused - 1) / 2, 1.0, "logging only, announcements not yet on", ha="center",
                va="bottom", fontsize=6.5, color="#555555")

    quiet = [i for i, d in enumerate(dates) if counts[i, 0] < 50]
    if quiet:
        ax.text(np.mean(quiet), 30, "easterly\noperations", ha="center", fontsize=6.5,
                color="#555555")

    # the typical busy day once live: median of each stage over the live days
    live = np.array([d >= LIVE for d in dates])
    busy = live & (counts[:, 0] >= 400)
    med = np.median(counts[busy], axis=0)
    rare, goat = round(med[2]), round(med[3])
    total = rare + goat
    ax.text(0.995, 0.86, f"typical busy day ({busy.sum()} days from {LIVE:%-d %b}): {med[0]:.0f} heard → "
            f"{med[1]:.0f} outside quiet hours → {total:.0f} announced "
            f"({rare} rare + {goat} A380/747),\n"
            f"about {total / (QUIET_FROM_HOUR - QUIET_UNTIL_HOUR):.1f} an hour across "
            f"{QUIET_FROM_HOUR - QUIET_UNTIL_HOUR} announcing hours "
            f"({QUIET_UNTIL_HOUR:02d}:00–{QUIET_FROM_HOUR:02d}:00)",
            transform=ax.transAxes, ha="right", va="top", fontsize=6.5)
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.0), fontsize=6.5, frameon=False, ncol=4)

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"announcement_load.{ext}", dpi=300, bbox_inches="tight")
    for d, c in zip(dates, counts):
        print(d, *map(int, c))
    print(f"typical busy day: {med}")


if __name__ == "__main__":
    main()
