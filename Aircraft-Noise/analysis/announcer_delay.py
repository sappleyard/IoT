#!/usr/bin/env python3
"""Numbers: how early detection fires and how soon speech follows (Section V-A).

  1. detection against the sound: each heard row's time (the end of the first window that
     fired) minus the pass's acoustic arrival, t_closest + r / c, matched by ICAO address
  2. speech after detection: the announcer's first version logged each announcement as the
     speaker took the clip, so that log time minus the detection time. The current version
     logs it after the clip has played, which includes the clip itself, and now also logs
     "speech started X s after detection"

    journalctl -u aircraft-announcer -o short-unix --no-pager > journal.txt    # on the Pi
    python3 analysis/announcer_delay.py --db PATH/noise.db --journal journal.txt
"""

import argparse
import re
import sqlite3
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
ANNOUNCER = HERE / "data" / "announcer.db"
SPEED_OF_SOUND = 343.0
MATCH_S = 600
LOG = re.compile(r"([\d.]+) .*INFO (v[12]) announced \(.*?\)\): (.*)$")


def arrival(noise, hex_, ts):
    row = noise.execute("SELECT closest_ts, closest_slant_km FROM passes WHERE hex = ? AND "
                        "closest_ts BETWEEN ? AND ? ORDER BY abs(closest_ts - ?) LIMIT 1",
                        (hex_, ts - MATCH_S, ts + MATCH_S, ts)).fetchone()
    return row[0] + row[1] * 1000 / SPEED_OF_SOUND if row else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True, help="copy of noise.db")
    parser.add_argument("--announcer", type=Path, default=ANNOUNCER)
    parser.add_argument("--journal", type=Path, help="the announcer's journal, short-unix times")
    args = parser.parse_args()
    noise = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    heard = sqlite3.connect(f"file:{args.announcer}?mode=ro", uri=True)

    early = []
    for ts, hex_ in heard.execute("SELECT ts, hex FROM heard ORDER BY ts"):
        t_arr = arrival(noise, hex_, ts)
        if t_arr is not None:
            early.append(t_arr - ts)
    early = np.array(early)
    print(f"detection before the acoustic arrival: median {np.median(early):.1f} s, "
          f"IQR {np.percentile(early, 25):.1f} to {np.percentile(early, 75):.1f} s, "
          f"{len(early)} detections matched to a pass")

    if args.journal:
        delays = {"v1": [], "v2": []}
        for line in args.journal.read_text().splitlines():
            m = LOG.match(line)
            if not m:
                continue
            t_log, version, text = float(m[1]), m[2], m[3]
            row = heard.execute("SELECT ts FROM heard WHERE status = 'announced' AND text = ? "
                                "AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1",
                                (text, t_log - MATCH_S, t_log)).fetchone()
            if row:
                delays[version].append(t_log - row[0])
        for version, label in (("v1", "speech started"), ("v2", "announcement ended")):
            d = np.array(delays[version])
            if len(d):
                print(f"{label} after detection ({version}): median {np.median(d):.1f} s, "
                      f"IQR {np.percentile(d, 25):.1f} to {np.percentile(d, 75):.1f} s, "
                      f"{len(d)} announcements")


if __name__ == "__main__":
    main()
