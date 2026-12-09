#!/usr/bin/env python3
"""Figure: deployment health over the whole deployment, by day (Appendix E; R1, R2, R5).

Three thin rows from the data itself:
  1. hourly packet loss per node: missing seq numbers within a run of a node's uptime, as a
     share of the packets it should have sent that hour
  2. node restarts, as ticks wherever a node's uptime_ms goes backwards
  3. ADS-B coverage gaps: time outside logger_coverage, shaded
Storm Austen (night of 22-23 Oct 2026, Met Office) and the power-loss test are marked.

    python3 analysis/deployment_health.py           # summarise model/data/noise.db, then plot
    python3 analysis/deployment_health.py --local   # plot the cached analysis/data/health.json
    python3 analysis/deployment_health.py --source dataset   # plot dataset/data/health.json

Only hourly counts, restart times and coverage spans are kept (no levels, no positions).
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates                    # noqa: E402
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
CACHE = HERE / "data" / "health.json"
DATASET = HERE.parent / "dataset" / "data" / "health.json"
DB = HERE.parent / "model" / "data" / "noise.db"     # from model/database.py
FORECAST = HERE.parent / "website" / "forecast"
UNTIL = "2026-11-18 15:32"
FIGURES = HERE / "figures"
COLOURS = {"A": "#1f77b4", "B": "#ff7f0e"}

STORM = ("2026-10-22 18:00", "2026-10-23 12:00")     # Storm Austen, worst overnight 22-23 Oct
POWER_TEST = "2026-11-14 13:25"                      # Pi rebooted 13:27; both nodes reset

# Run in a separate python3 with argv: database, end time. Prints a small JSON summary.
REMOTE = r'''
import json, sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
end = float(sys.argv[2])
out = {"hours": {}, "restarts": [], "coverage": [], "now": None}
for mic in [m for m, in db.execute("SELECT DISTINCT mic FROM levels ORDER BY mic")]:
    hours, prev = {}, None
    for ts, seq, up in db.execute(
            "SELECT ts, seq, uptime_ms FROM levels WHERE mic = ? AND ts < ? ORDER BY ts", (mic, end)):
        h = int(ts // 3600 * 3600)
        got, lost = hours.get(h, (0, 0))
        got += 1
        if prev:
            pseq, pup = prev
            if up is not None and pup is not None and up < pup:
                out["restarts"].append([mic, ts])
            elif seq is not None and pseq is not None and seq > pseq + 1:
                lost += seq - pseq - 1
        hours[h] = (got, lost)
        prev = (seq, up)
    out["hours"][mic] = sorted([h, g, l] for h, (g, l) in hours.items())
out["coverage"] = [[a, min(b, end)] for a, b in db.execute(
    "SELECT start_ts, end_ts FROM logger_coverage WHERE start_ts < ? ORDER BY start_ts", (end,))]
out["now"] = db.execute("SELECT max(ts) FROM levels WHERE ts < ?", (end,)).fetchone()[0]
json.dump(out, sys.stdout)
'''


def run_local(script, db, until):
    """Runs script on a copy of the database, with history up to until (UTC)."""
    end = datetime.strptime(until, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
    out = subprocess.run([sys.executable, "-", str(db), f"{end:.0f}", str(FORECAST)],
                         input=script.encode(), capture_output=True)
    if out.returncode:
        raise SystemExit(out.stderr.decode()[-3000:])
    return out.stdout



def when(ts):
    return [datetime.fromtimestamp(t) for t in np.atleast_1d(ts)]


def gaps(spans, start, end):
    """(from, to) of the time between start and end outside the coverage spans."""
    out, t = [], start
    for a, b in sorted(spans):
        if a > t:
            out.append((t, a))
        t = max(t, b)
    if end > t:
        out.append((t, end))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true", help="use the cached summary")
    parser.add_argument("--source", choices=("dataset", "db"), default="db")
    parser.add_argument("--db", type=Path, default=DB,
                        help="copy of the database with archived days merged (%(default)s)")
    parser.add_argument("--until", default=UNTIL, help="end of the history, UTC (%(default)s)")
    args = parser.parse_args()
    if args.source == "db" and not args.local:
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_bytes(run_local(REMOTE, args.db, args.until))
    data = json.loads((DATASET if args.source == "dataset" else CACHE).read_text())

    start = data["coverage"][0][0]          # when logging began (not the top of its hour)
    end = data["now"]
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(7.2, 3.6), sharex=True,
                                        gridspec_kw={"height_ratios": [2.2, 1, 0.6],
                                                     "hspace": 0.12})

    # 1. hourly packet loss (%), log scale; hours with nothing received are left blank
    totals = {}
    for mic, rows in data["hours"].items():
        h, got, lost = np.array(rows, dtype=float).T
        loss = 100 * lost / (got + lost)
        totals[mic] = 100 * lost.sum() / (got + lost).sum()
        # a gap of more than an hour breaks the line: no data, not zero loss
        full = np.arange(h[0], h[-1] + 3600, 3600)
        series = np.full(len(full), np.nan)
        series[((h - h[0]) // 3600).astype(int)] = np.maximum(loss, 0.005)
        ax1.step(when(full), series, where="post", lw=0.6, color=COLOURS[mic],
                 label=f"node {mic}: {totals[mic]:.2f}% overall")
    ax1.set_yscale("log")
    ax1.set_ylim(0.004, 100)
    ax1.set_yticks([0.01, 0.1, 1, 10, 100])
    ax1.set_yticklabels(["≤0.01", "0.1", "1", "10", "100"])
    ax1.set_ylabel("packet loss\nper hour (%)", fontsize=7)
    ax1.legend(loc="lower right", fontsize=6, frameon=False, ncol=2, bbox_to_anchor=(1, 0.98))
    a_last = data["hours"]["A"][-1][0] + 3600 if "A" in data["hours"] else None
    if a_last and end - a_last > 86400:
        ax1.text(when(a_last + 8 * 3600)[0], 0.006, "node A unplugged", fontsize=6, color=COLOURS["A"],
                 va="bottom")

    # 2. restarts: one tick per uptime reset
    mics = sorted(data["hours"])
    for i, mic in enumerate(mics):
        t = [ts for m, ts in data["restarts"] if m == mic]
        ax2.vlines(when(t), i + 0.1, i + 0.9, color=COLOURS[mic], lw=0.5)
        ax2.text(1.005, (i + 0.5) / len(mics), f"{len(t)}", transform=ax2.transAxes,
                 fontsize=6, va="center", color=COLOURS[mic])
    ax2.set_ylim(0, len(mics))
    ax2.set_yticks([i + 0.5 for i in range(len(mics))])
    ax2.set_yticklabels([f"node {m}" for m in mics], fontsize=6)
    ax2.set_ylabel("restarts", fontsize=7)
    ax2.tick_params(axis="y", length=0)

    # 3. ADS-B coverage gaps, drawn at least an hour wide so a few minutes still show
    holes = gaps(data["coverage"], start, end)
    for a, b in holes:
        ax3.axvspan(*when([a, max(b, a + 3600)]), color="black", lw=0)
    missing = sum(b - a for a, b in holes)
    ax3.set_yticks([])
    ax3.set_ylabel("ADS-B\ngaps", fontsize=7, rotation=0, ha="right", va="center")
    ax3.text(0.3, 0.5, f"{len(holes)} gaps, {missing / 60:.0f} min in "
             f"{(end - start) / 86400:.0f} days ({100 * (1 - missing / (end - start)):.3f}% "
             "covered; marks drawn 1 h wide)", transform=ax3.transAxes, ha="center", va="center",
             fontsize=6)

    # events, across all three rows
    storm = [datetime.fromisoformat(s) for s in STORM]
    test = datetime.fromisoformat(POWER_TEST)
    for ax in (ax1, ax2, ax3):
        ax.axvspan(*storm, color="#999999", alpha=0.25, lw=0)
        ax.axvline(test, color="black", lw=0.7, ls=(0, (3, 2)))
        ax.tick_params(labelsize=6)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    ax1.text(storm[1], 30, " Storm Austen", fontsize=6, va="center")
    ax1.text(test, 30, " power-loss test", fontsize=6, va="center")

    ax3.set_xlim(*when([start, end]))
    ax3.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax3.xaxis.set_minor_locator(mdates.DayLocator())
    ax3.xaxis.set_major_formatter(mdates.DateFormatter("%-d %b"))

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"deployment_health.{ext}", dpi=300, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'deployment_health.pdf'}; loss "
          + ", ".join(f"{m} {v:.3f}%" for m, v in totals.items())
          + f"; restarts {len(data['restarts'])}; ADS-B gaps {len(holes)}, {missing:.0f} s"
          + f" (summary of {time.strftime('%d %b %H:%M', time.localtime(end))})")


if __name__ == "__main__":
    main()
