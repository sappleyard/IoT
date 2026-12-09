#!/usr/bin/env python3
"""Figure and table: noise exposure by landing direction (Section II-D).

From the hourly LAeq of each mic, per local day (Europe/London):
  LAeq,16h  07:00 to 23:00
  LAeq,8h   23:00 to 07:00 the next morning
  Lden      day 07 to 19, evening 19 to 23 plus 5 dB, night 23 to 07 plus 10 dB
Days are westerly (W) or easterly (E) when at least 80% of their labelled daytime hours share
a direction, and switch days otherwise, as in the forecast.

(a) median hourly LAeq by hour of day on W and E days, with the interquartile range shaded
(b) hourly LAeq against passes in the hour, day (07 to 23) and night, with Pearson r

    python3 analysis/noise_exposure.py --source dataset           # from dataset/data/hourly.csv
    python3 analysis/noise_exposure.py --db PATH/noise.db         # from a database copy
"""

import argparse
import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from matplotlib.ticker import MultipleLocator        # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
ROOT = HERE.parent
DATASET = ROOT / "dataset" / "data" / "hourly.csv"
DB = ROOT / "model" / "data" / "noise.db"
FIGURES = HERE / "figures"
LONDON = ZoneInfo("Europe/London")
MICS = ("A", "B")
FIGURE_MIC = "B"           # the mic with levels for the whole period
MIN_SECONDS = 3240         # an hour needs 90% of its seconds
MIN_SHARE = 0.9            # a period needs 90% of its hours
SETTLED = 0.8              # share of labelled hours that makes a W or E day
MIN_LABELLED = 8           # fewer labelled daytime hours and the day has no class
COLOURS = {"W": "#d62728", "E": "#1f77b4"}


def load(source, db):
    if source == "dataset":
        with open(DATASET) as f:
            return list(csv.DictReader(f))
    sys.path[:0] = [str(ROOT / "dataset"), str(ROOT / "website" / "forecast")]
    import export_dataset
    return [{k: str(v) for k, v in r.items()} for r in export_dataset.hourly_rows(db)]


def energy_mean(levels):
    levels = np.asarray(levels, float)
    return 10 * np.log10(np.mean(10 ** (levels / 10))) if len(levels) else np.nan


def table(rows):
    """Hours as local datetimes, with each mic's LAeq (NaN when under MIN_SECONDS)."""
    out = []
    for r in rows:
        t = datetime.strptime(r["hour_utc"], "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)
        lv = {m: float(r[f"laeq_{m.lower()}"]) if r[f"laeq_{m.lower()}"] and
              int(r[f"seconds_{m.lower()}"]) >= MIN_SECONDS else np.nan for m in MICS}
        out.append({"t": t.astimezone(LONDON), "passes": int(r["passes"]),
                    "direction": r["direction"], **lv})
    return out


def day_classes(hours):
    """W, E or switch for each local date, from its labelled daytime hours."""
    labels = {}
    for h in hours:
        if h["direction"] in ("west", "east"):
            labels.setdefault(h["t"].date(), []).append(h["direction"] == "west")
    out = {}
    for d, lab in labels.items():
        if len(lab) >= MIN_LABELLED:
            west = np.mean(lab)
            out[d] = "W" if west >= SETTLED else "E" if west <= 1 - SETTLED else "switch"
    return out


def period(by_hour, start, n, mic):
    """Energy mean over n hours from start, or NaN with under MIN_SHARE of them."""
    levels = [by_hour[start + timedelta(hours=k)][mic] for k in range(n)
              if start + timedelta(hours=k) in by_hour]
    levels = [v for v in levels if not np.isnan(v)]
    return energy_mean(levels) if len(levels) >= MIN_SHARE * n else np.nan


def daily(hours, classes):
    """Per day and mic: LAeq,16h, LAeq,8h and Lden."""
    by_hour = {h["t"].replace(tzinfo=None): h for h in hours}
    out = []
    for d, kind in sorted(classes.items()):
        at = datetime(d.year, d.month, d.day)
        for mic in MICS:
            ld = period(by_hour, at + timedelta(hours=7), 12, mic)
            le = period(by_hour, at + timedelta(hours=19), 4, mic)
            ln = period(by_hour, at + timedelta(hours=23), 8, mic)
            l16 = period(by_hour, at + timedelta(hours=7), 16, mic)
            lden = 10 * np.log10((12 * 10 ** (ld / 10) + 4 * 10 ** ((le + 5) / 10)
                                  + 8 * 10 ** ((ln + 10) / 10)) / 24)
            out.append({"date": d, "class": kind, "mic": mic, "l16": l16, "l8": ln, "lden": lden})
    return out


def pearson(x, y):
    return float(np.corrcoef(x, y)[0, 1])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=("dataset", "db"), default="dataset")
    parser.add_argument("--db", type=Path, default=DB)
    args = parser.parse_args()
    hours = table(load(args.source, args.db))
    classes = day_classes(hours)
    days = daily(hours, classes)

    print(f"{hours[0]['t']:%d %b %H:%M} to {hours[-1]['t']:%d %b %H:%M} local; days by class: "
          + ", ".join(f"{k} {sum(v == k for v in classes.values())}" for k in ("W", "E", "switch")))
    print("\nPer mic and day class: days with a value, then median [min, max] in dB(A)")
    print(f"{'mic':<4}{'class':<8}{'LAeq,16h':>28}{'LAeq,8h':>28}{'Lden':>28}")
    for mic in MICS:
        for kind in ("W", "E", "switch"):
            parts = []
            for key in ("l16", "l8", "lden"):
                v = np.array([r[key] for r in days if r["mic"] == mic and r["class"] == kind])
                v = v[~np.isnan(v)]
                parts.append(f"{len(v):>3} days {np.median(v):5.1f} [{v.min():.1f}, {v.max():.1f}]"
                             if len(v) else f"{'none':>24}")
            print(f"{mic:<4}{kind:<8}" + "".join(f"{p:>28}" for p in parts))
    for mic in MICS:
        w = np.array([r["lden"] for r in days if r["mic"] == mic and r["class"] == "W"])
        e = np.array([r["lden"] for r in days if r["mic"] == mic and r["class"] == "E"])
        w, e = w[~np.isnan(w)], e[~np.isnan(e)]
        if len(w) and len(e):
            print(f"mic {mic}: median Lden W - E = {np.median(w) - np.median(e):.1f} dB")

    print("\nHourly LAeq against passes in the hour (Pearson r, Spearman rho, hours)")
    corr = {}
    for mic in MICS:
        for name, test in (("day", lambda h: 7 <= h < 23), ("night", lambda h: not 7 <= h < 23)):
            sel = [h for h in hours if test(h["t"].hour) and not np.isnan(h[mic])]
            x = np.array([h["passes"] for h in sel], float)
            y = np.array([h[mic] for h in sel])
            rho = pearson(np.argsort(np.argsort(x)), np.argsort(np.argsort(y)))
            corr[mic, name] = (x, y, pearson(x, y))
            print(f"mic {mic} {name:<6} r {pearson(x, y):.2f}, rho {rho:.2f}, {len(sel)} hours")

    # Figure: mic FIGURE_MIC
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(3.5, 1.9), gridspec_kw={"wspace": 0.42})
    print(f"\nDiurnal profile, mic {FIGURE_MIC}: median hourly LAeq [IQR] on W and E days")
    for kind in ("W", "E"):
        prof = np.full((24, 3), np.nan)
        for hod in range(24):
            v = np.array([h[FIGURE_MIC] for h in hours if h["t"].hour == hod
                          and classes.get(h["t"].date()) == kind])
            v = v[~np.isnan(v)]
            if len(v) >= 3:
                prof[hod] = np.percentile(v, [25, 50, 75])
        n = sum(v == kind for v in classes.values())
        label = {"W": "W", "E": "E"}[kind]
        ax.fill_between(range(24), prof[:, 0], prof[:, 2], color=COLOURS[kind], alpha=0.2, lw=0,
                        step="mid")
        ax.step(range(24), prof[:, 1], where="mid", color=COLOURS[kind], lw=1.2,
                label=f"{label} days ({n})")
        day = prof[7:23, 1]
        print(f"{kind}: 07-23 median of hourly medians {np.median(day):.1f} dB, "
              f"night 23-07 {np.median(np.r_[prof[23:, 1], prof[:7, 1]]):.1f} dB; "
              f"peak hour {int(np.nanargmax(prof[:, 1])):02d}:00 at {np.nanmax(prof[:, 1]):.1f} dB")
    ax.set_xlim(-0.5, 23.5)
    ax.yaxis.set_major_locator(MultipleLocator(5))
    ax.set_xticks(range(0, 24, 6), [f"{h:02d}" for h in range(0, 24, 6)])
    ax.set_xlabel("hour of day (local)", fontsize=6)
    ax.set_ylabel(f"hourly LAeq, mic {FIGURE_MIC} (dB(A))", fontsize=6)
    ax.legend(fontsize=5, frameon=False, loc="upper left", handlelength=1.2)
    ax.text(0.98, 0.03, "median and IQR", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=5, color="#555555")

    for name, colour in (("day", "#ff7f0e"), ("night", "#4d4d4d")):
        x, y, r = corr[FIGURE_MIC, name]
        jitter = np.random.default_rng(0).uniform(-0.3, 0.3, len(x))
        bx.scatter(x + jitter, y, s=4, alpha=0.5, color=colour, lw=0,
                   label=f"{name}, r = {r:.2f}")
    bx.set_xlabel("passes in the hour", fontsize=6)
    bx.set_ylabel("")
    bx.legend(fontsize=5, frameon=False, loc="upper left", markerscale=2, handletextpad=0.2)
    for a, tag in ((ax, "a"), (bx, "b")):
        a.tick_params(labelsize=5.5)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        a.text(-0.02, 1.04, f"({tag})", transform=a.transAxes, fontsize=6.5, weight="bold")
    FIGURES.mkdir(exist_ok=True)
    fig.savefig(FIGURES / "noise_exposure.pdf", dpi=300, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'noise_exposure.pdf'}")


if __name__ == "__main__":
    main()
