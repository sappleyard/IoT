#!/usr/bin/env python3
"""Figure: the fitted runway-switching curve (small; could be an inset in the forecast figure).

x: mean forecast tailwind on runway 27 over the next 6 h (kt). y: hourly chance of switching.
Lines: the fitted logistics, west->east and east->west (website/forecast/model.py, fitted by EM
on the whole history), with the prior they started from, dashed. Points: observed switch rates
from consecutive labelled daytime hours, binned by tailwind, with 68% Wilson intervals.

    python3 analysis/switching_curve.py           # fit on model/data/noise.db, then plot
    python3 analysis/switching_curve.py --local   # plot analysis/data/switching.json
    python3 analysis/switching_curve.py --source dataset   # plot dataset/data/switching.json
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
CACHE = HERE / "data" / "switching.json"
DATASET = HERE.parent / "dataset" / "data" / "switching.json"
DB = HERE.parent / "model" / "data" / "noise.db"     # from model/database.py
FORECAST = HERE.parent / "website" / "forecast"
UNTIL = "2026-11-18 16:00"
FIGURES = HERE / "figures"
BIN_KT = 2.0
WE, EW = "#d62728", "#1f77b4"

# The forecast's own fit, plus labelled pairs. Run in a separate python3 with argv: database,
# end time, website/forecast folder.
REMOTE = r'''
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[3])
import numpy as np, model, weather
now = int(sys.argv[2]) // model.HOUR_S * model.HOUR_S
hist = model.history(sys.argv[1], now)
label = model.labels(hist)
grid = np.arange(hist["ts"][0], now + model.LOOKAHEAD_H * model.HOUR_S, model.HOUR_S)
hours, tail = weather.analysis(int(grid[0]), int(grid[-1]) + model.HOUR_S)
tail = model.fill(np.interp(grid, hours, tail, left=np.nan, right=np.nan))
tail = model.lookahead(tail)[:len(hist["ts"])]
params, cov, gamma, _ = model.fit_chain(label, tail)
both = (label[:-1] >= 0) & (label[1:] >= 0)
json.dump({"params": {str(k): v.tolist() for k, v in params.items()},
           "cov": {str(k): v.tolist() for k, v in cov.items()},
           "prior": {str(k): v.tolist() for k, v in model.PRIOR_MEAN.items()},
           "from": label[:-1][both].tolist(), "to": label[1:][both].tolist(),
           "tail": tail[1:][both].tolist(), "hours": int(len(label)),
           "labelled": int((label >= 0).sum())}, sys.stdout)
'''


def run_local(script, db, until):
    """Runs script on a copy of the database, with history up to until (UTC)."""
    end = datetime.strptime(until, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
    out = subprocess.run([sys.executable, "-", str(db), f"{end:.0f}", str(FORECAST)],
                         input=script.encode(), capture_output=True)
    if out.returncode:
        raise SystemExit(out.stderr.decode()[-3000:])
    return out.stdout


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def wilson(k, n, z=1.0):
    """68% Wilson interval for k successes in n."""
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--source", choices=("dataset", "db"), default="db")
    parser.add_argument("--db", type=Path, default=DB,
                        help="copy of the database with archived days merged (%(default)s)")
    parser.add_argument("--until", default=UNTIL, help="end of the history, UTC (%(default)s)")
    args = parser.parse_args()
    if args.source == "db" and not args.local:
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_bytes(run_local(REMOTE, args.db, args.until))
    d = json.loads((DATASET if args.source == "dataset" else CACHE).read_text())
    frm, to, tail = (np.array(d[k]) for k in ("from", "to", "tail"))

    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    x = np.linspace(-15, 15, 300)
    rng = np.random.default_rng(0)
    for state, sign, colour, name in ((0, 1, WE, "west → east"), (1, -1, EW, "east → west")):
        a, b = d["params"][str(state)]
        pa, pb = d["prior"][str(state)]
        # the fit's uncertainty: 10-90% of curves drawn from its covariance
        draws = rng.multivariate_normal([a, b], d["cov"][str(state)], 2000)
        curves = sigmoid(draws[:, :1] + sign * draws[:, 1:] * x)
        ax.fill_between(x, *np.percentile(curves, [10, 90], axis=0), color=colour, alpha=0.15,
                        lw=0)
        ax.plot(x, sigmoid(a + sign * b * x), color=colour, lw=1.2,
                label=f"{name}, fitted")
        ax.plot(x, sigmoid(pa + sign * pb * x), color=colour, lw=0.7, ls=(0, (2, 2)), alpha=0.7)

        # observed: from this state, binned by tailwind
        mine = frm == state
        edges = np.arange(np.floor(tail.min() / BIN_KT) * BIN_KT, tail.max() + BIN_KT, BIN_KT)
        for lo in edges:
            sel = mine & (tail >= lo) & (tail < lo + BIN_KT)
            n = sel.sum()
            if n < 5:
                continue
            k = (to[sel] != state).sum()
            low, high = wilson(k, n)
            xb = lo + BIN_KT / 2 + (0.25 if state else -0.25)
            if k:
                ax.errorbar(xb, k / n, yerr=[[k / n - low], [high - k / n]], fmt="o", ms=2.8,
                            color=colour, lw=0.8, capsize=1.5)
            else:      # none seen: the 68% upper limit
                ax.plot(xb, high, marker="v", ms=3, color=colour, mfc="white", mew=0.7,
                        ls="none")
    ax.set_yscale("log")
    ax.set_ylim(1e-4, 1.5)
    ax.set_xlim(-15, 15)
    ax.axvline(0, color="#999999", lw=0.5)
    ax.set_xlabel("mean forecast tailwind on runway 27, next 6 h (kt)", fontsize=7)
    ax.set_ylabel("hourly chance of switching", fontsize=7)
    ax.tick_params(labelsize=6.5)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.plot([], [], color="grey", lw=0.7, ls=(0, (2, 2)), label="prior (before fitting)")
    ax.plot([], [], marker="o", ms=2.8, color="grey", ls="none", label="observed rate (68%)")
    ax.plot([], [], marker="v", ms=3, color="grey", mfc="white", ls="none",
            label="none seen: upper limit")
    ax.legend(fontsize=5.3, frameon=False, loc="lower left")
    ax.text(0.5, 1.0, f"{len(frm)} labelled hour pairs, {(frm != to).sum()} switches; "
            "bands: the fit's 10–90%", transform=ax.transAxes, ha="center", va="top",
            fontsize=5.5, color="#555555")

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"switching_curve.{ext}", dpi=300, bbox_inches="tight")
    print({k: d["params"][k] for k in d["params"]}, len(frm), "pairs", (frm != to).sum(),
          "switches")


if __name__ == "__main__":
    main()
