#!/usr/bin/env python3
"""Writes the published dataset into dataset/data/, with no exact times and no location.

    python3 dataset/export_dataset.py --db PATH/noise.db

Needs the Mac's model/data/windows.npz, a copy of the Pi's database with the archived days merged
back (model/database.py does both), and the analysis/data/ caches. Writes:

  windows.npz            the labelled training windows with no times, chunks in random order
  detector_cv.npz        each window's cross-validation scores, in the same order
  hourly.csv             per UTC hour: passes, landing direction, coverage and LAeq per mic
  backtest.csv           per day: the forecast backtest
  announcements.csv      per local day: heard passes and announcements
  health.json            per hour: seconds received from each mic, and node restarts
  switching.json         the fitted switching curve and the hourly labels it was fitted on
"""

import argparse
import csv
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "data"
CACHE = ROOT / "analysis" / "data"
sys.path[:0] = [str(ROOT / "model"), str(ROOT / "analysis"), str(ROOT / "website" / "forecast")]

FIRST_HOUR = datetime(2026, 10, 22, 22, tzinfo=timezone.utc)   # first whole hour logged
END = datetime(2026, 11, 19, tzinfo=timezone.utc)             # end of 18 November
# Slant distances are kept only as the middle of these bins, which covers every bin the
# report uses.
SLANT_EDGES = np.array([0, 1, 1.2, 2, 5, 20])
SEED = 1
BAND_HZ = (63, 125, 250, 500, 1000, 2000, 4000)


def export_windows():
    import train
    d = train.prepare(dict(np.load(train.DATA)))
    rng = np.random.default_rng(SEED)

    slant = np.full(len(d["y"]), np.nan, np.float32)
    known = ~np.isnan(d["slant"])
    b = np.digitize(d["slant"][known], SLANT_EDGES) - 1
    slant[known] = ((SLANT_EDGES[b] + SLANT_EDGES[b + 1]) / 2).astype(np.float32)

    # Pass and chunk numbers are renumbered at random so they say nothing about order.
    _, pass_inv = np.unique(d["pass_id"], return_inverse=True)
    pass_id = rng.permutation(pass_inv.max() + 1)[pass_inv].astype(np.int32)
    pass_id[d["y"] == 0] = -1
    _, chunk_inv = np.unique(d["chunk"], return_inverse=True)
    chunk = rng.permutation(chunk_inv.max() + 1)[chunk_inv].astype(np.int32)
    # Whole chunks go in random order, so the file says nothing about which came first.
    order = np.lexsort((np.arange(len(chunk)), chunk))

    out = {"x": d["x"], "y": d["y"], "mic": d["mic"], "heli": d["heli"], "pass_id": pass_id,
           "slant": slant, "audibility": d["audibility"].astype(np.float32),
           "hour": d["hour"].astype(np.int8), "chunk": chunk, "kind": d["kind"].astype(np.int8),
           "fold": d["fold"].astype(np.int8), "guarded": d["guarded"]}
    np.savez_compressed(OUT / "windows.npz", mic_names=d["mic_names"], channels=d["channels"],
                        **{k: v[order] for k, v in out.items()})

    cv = dict(np.load(CACHE / "detector_cv.npz"))
    np.savez_compressed(OUT / "detector_cv.npz",
                        **{k: (v[order] if v.shape == d["y"].shape else v) for k, v in cv.items()})
    print(f"windows: {len(order)}")


def energy_mean(levels):
    return 10 * np.log10(np.mean(10 ** (levels / 10)))


HOURLY_COLUMNS = ["hour_utc", "passes", "westbound", "helicopters", "direction",
                  "logger_coverage", "laeq_a", "seconds_a", "laeq_b", "seconds_b"]


def hourly_rows(db_path, start=FIRST_HOUR, end=END):
    """One row per UTC hour, as in hourly.csv."""
    import model
    start, end = start.timestamp(), end.timestamp()
    hist = model.history(db_path, end)
    keep = hist["ts"] >= start
    direction = np.array(["west", "east", "unknown"])[model.labels(hist)]

    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    heli = dict(db.execute("SELECT CAST(closest_ts / 3600 AS INT) * 3600, COUNT(*) FROM passes "
                           "WHERE category = 'A7' AND closest_ts >= ? AND closest_ts < ? "
                           "GROUP BY 1", (start, end)).fetchall())
    level = {}
    for mic in ("A", "B"):
        rows = np.array(db.execute(
            "SELECT ts, laeq + cal_db FROM levels WHERE mic = ? AND ts >= ? AND ts < ? "
            "AND flags = 0 AND laeq IS NOT NULL AND cal_db IS NOT NULL", (mic, start, end)
        ).fetchall(), dtype=float).reshape(-1, 2)
        hour = (rows[:, 0] // 3600 * 3600).astype(np.int64)
        for h in np.unique(hour):
            m = hour == h
            level[mic, int(h)] = (energy_mean(rows[m, 1]), int(m.sum()))

    out = []
    for i in np.flatnonzero(keep):
        ts = int(hist["ts"][i])
        row = [datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:00Z"),
               int(hist["passes"][i]), int(hist["west"][i]), heli.get(ts, 0), direction[i],
               round(float(hist["covered"][i]), 3)]
        for mic in ("A", "B"):
            lv, n = level.get((mic, ts), (None, 0))
            row += ["" if lv is None else round(lv, 2), n]
        out.append(dict(zip(HOURLY_COLUMNS, row)))
    return out


def export_hourly(db_path):
    rows = hourly_rows(db_path)
    with open(OUT / "hourly.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HOURLY_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"hourly: {len(rows)} hours")


def export_backtest():
    rows = json.loads((CACHE / "backtest.json").read_text())["rows"]
    with open(OUT / "backtest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def export_announcements():
    import announcement_load
    days = {d.isoformat(): c for d, c in announcement_load.daily().items()}
    with open(OUT / "announcements.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date_local", "heard_passes", "outside_quiet_hours", "announced_rare",
                    "announced_a380_747"])
        for day in sorted(days):
            w.writerow([day, *days[day]])


def export_health():
    for name in ("health.json", "switching.json"):
        shutil.copy(CACHE / name, OUT / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True, help="copy of the Pi's noise.db")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    export_windows()
    export_hourly(args.db)
    export_backtest()
    export_announcements()
    export_health()
    total = sum(p.stat().st_size for p in OUT.iterdir())
    print(f"dataset/data: {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
