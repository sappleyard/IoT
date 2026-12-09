#!/usr/bin/env python3
"""Figure: forecast backtest, day-ahead (main text; R11).

For each past day D, the forecast as it would have been made at 01:00 on D-1: the chain fitted
on hours before then only, started from the direction known then, run on wind as it was
forecast then (Open-Meteo's previous runs of three models, with perturbed copies standing in
for an ensemble, as the removed website/forecast/backtest.py did). Nothing comes from after
the forecast was made, except the climatology baseline (the mean of all full days), which has
seen the answers and so is flattered.

(a) measured daily passes against the forecast mean, its 10-90% band, and the persistence
    (last full day) and climatology baselines; switch days marked
(b) error per day (forecast mean - measured, % of measured), switch days vs steady days. The
    green band is R11's test: the smaller of forecast and measured is at least 75% of the larger,
    which is an error from -25% to +33%

    python3 analysis/forecast_backtest.py           # run on model/data/noise.db, then plot
    python3 analysis/forecast_backtest.py --local   # plot analysis/data/backtest.json
    python3 analysis/forecast_backtest.py --source dataset   # plot dataset/data/backtest.csv

--until sets where the history ends (UTC), 18 November 16:00 by default as in the report.
Needs a database copy from model/database.py, which merges back the days the Pi has pruned.
"""

import argparse
import csv
import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates                    # noqa: E402
import matplotlib.pyplot as plt                      # noqa: E402
from matplotlib.patches import Patch                 # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
CACHE = HERE / "data" / "backtest.json"
DATASET = HERE.parent / "dataset" / "data"
FIGURES = HERE / "figures"
DB = HERE.parent / "model" / "data" / "noise.db"     # from model/database.py
FORECAST = HERE.parent / "website" / "forecast"
UNTIL = "2026-11-18 16:00"
R11 = 0.75        # smallest accuracy that counts as correct

# Run in a separate python3 with argv: database, end time, website/forecast folder.
REMOTE = r'''
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[3])
import numpy as np, model, weather

MODELS = ("ecmwf_ifs025", "gfs_seamless", "gem_seamless")
RUNS, COPIES = 2000, 10
WIND_ERROR_KT = (0.5, 0.5)              # sd of added wind error: 0.5 kt + 0.5 kt per day ahead
WIND_ERROR_HOURS = 12
ISSUE_HOUR = 1

def previous_runs(start_ts, end_ts):
    """{model: lead x hours}: row n-1 is the forecast for that hour from the run n days before."""
    names = ",".join(f"wind_speed_10m_previous_day{n},wind_direction_10m_previous_day{n}"
                     for n in range(1, 4))
    out = {}
    for m in MODELS:
        data = weather.get(weather.PREVIOUS, models=m, hourly=names, timeformat="unixtime",
                           wind_speed_unit="kn",
                           start_date=time.strftime("%Y-%m-%d", time.gmtime(start_ts)),
                           end_date=time.strftime("%Y-%m-%d", time.gmtime(end_ts)))["hourly"]
        hours = np.array(data["time"], dtype=np.int64)
        out[m] = np.array([weather.tailwind(weather._array(data[f"wind_speed_10m_previous_day{n}"]),
                                            weather._array(data[f"wind_direction_10m_previous_day{n}"]))
                           for n in range(1, 4)])
    return hours, out

now = int(sys.argv[2]) // model.HOUR_S * model.HOUR_S
hist = model.history(sys.argv[1], now)
label = model.labels(hist)
grid = np.arange(hist["ts"][0], now + model.LOOKAHEAD_H * model.HOUR_S, model.HOUR_S)
hours, tail = weather.analysis(int(grid[0]), int(grid[-1]) + model.HOUR_S)
tail = model.fill(np.interp(grid, hours, tail, left=np.nan, right=np.nan))
tail = model.lookahead(tail)[:len(hist["ts"])]
prev_hours, prev = previous_runs(int(hist["ts"][0]), now)

dates = model.local_date(hist["ts"])
full_days = sorted(set(dates))[1:-1]
actual = {d: int(hist["passes"][dates == d].sum()) for d in full_days}
# a switch day: its labelled daytime hours include both directions, or it starts the other way
# from how the day before ended
first_last = {}
for d in full_days:
    lab = label[(dates == d) & (label >= 0)]
    first_last[d] = (int(lab[0]), int(lab[-1]), bool((lab == 0).any() and (lab == 1).any())) \
        if len(lab) else None
switch = {}
for i, d in enumerate(full_days):
    f = first_last[d]
    before = first_last.get(full_days[i - 1]) if i else None
    switch[d] = bool(f and (f[2] or (before and before[1] != f[0])))

rng = np.random.default_rng(1)
rows = []
for i in range(2, len(full_days)):
    target, issue_date = full_days[i], full_days[i - 1]
    midnight = int(hist["ts"][dates == issue_date][0])
    issue = midnight + ISSUE_HOUR * model.HOUR_S
    past = hist["ts"] < issue
    sub = {k: v[past] for k, v in hist.items()}
    params, cov, gamma, _ = model.fit_chain(label[past], tail[past])
    means = model.count_means(sub, gamma)
    spread = model.day_spread(sub, gamma, means)
    _, _, _, start = model.forward_backward(params, label[past], tail[past])
    future = hist["ts"][(hist["ts"] >= issue) & np.isin(dates, [issue_date, target])]
    fdates = model.local_date(future)
    lead = (fdates == target).astype(int)       # 0: the issue day, 1: the target day
    members = []
    rho = np.exp(-1 / WIND_ERROR_HOURS)
    for runs in prev.values():
        series = np.array([np.interp(future[k], prev_hours, runs[lead[k]]) for k in range(len(future))])
        sd = WIND_ERROR_KT[0] + WIND_ERROR_KT[1] * lead
        for _ in range(COPIES):
            noise = np.empty(len(future))
            noise[0] = rng.normal()
            for t in range(1, len(future)):
                noise[t] = rho * noise[t - 1] + np.sqrt(1 - rho ** 2) * rng.normal()
            members.append(series + sd * noise)
    members = model.lookahead(members)
    per_hour, _ = model.simulate(params, cov, start, members, means, spread, future, RUNS, rng)
    days, totals = model.daily(future, per_hour)
    t = totals[:, days.index(target)]
    rows.append({"date": target, "actual": actual[target], "mean": float(t.mean()),
                 "p10": float(np.percentile(t, 10)), "p90": float(np.percentile(t, 90)),
                 "persistence": actual[full_days[i - 2]], "switch": switch[target]})
    print(target, rows[-1], file=sys.stderr)
json.dump({"rows": rows, "actual": actual, "switch": switch}, sys.stdout)
'''


def run_local(script, db, until):
    """Runs script on a copy of the database, with history up to until (UTC)."""
    end = datetime.strptime(until, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
    out = subprocess.run([sys.executable, "-", str(db), f"{end:.0f}", str(FORECAST)],
                         input=script.encode(), capture_output=True)
    if out.returncode:
        raise SystemExit(out.stderr.decode()[-3000:])
    return out.stdout


def from_dataset():
    """The backtest rows, and the measured passes on each full local day for climatology."""
    with open(DATASET / "backtest.csv") as f:
        rows = [{"date": r["date"], "actual": int(r["actual"]), "mean": float(r["mean"]),
                 "p10": float(r["p10"]), "p90": float(r["p90"]),
                 "persistence": int(r["persistence"]), "switch": r["switch"] == "True"}
                for r in csv.DictReader(f)]
    actual = {}
    with open(DATASET / "hourly.csv") as f:
        for r in csv.DictReader(f):
            t = datetime.strptime(r["hour_utc"], "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)
            day = t.astimezone().date().isoformat()
            actual[day] = actual.get(day, 0) + int(r["passes"])
    days = sorted(actual)[1:-1]       # the first and last days are partial
    return {"rows": rows, "actual": {d: actual[d] for d in days if d <= rows[-1]["date"]}}


def accurate(forecast, actual):
    """The smaller of forecast and measured as a share of the larger is at least R11."""
    return np.minimum(forecast, actual) / np.maximum(np.maximum(forecast, actual), 1) >= R11


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--source", choices=("dataset", "db"), default="db")
    parser.add_argument("--db", type=Path, default=DB,
                        help="copy of the database with archived days merged (%(default)s)")
    parser.add_argument("--until", default=UNTIL, help="end of the history, UTC (%(default)s)")
    args = parser.parse_args()
    if args.source == "dataset":
        data = from_dataset()
    else:
        if not args.local:
            CACHE.parent.mkdir(exist_ok=True)
            CACHE.write_bytes(run_local(REMOTE, args.db, args.until))
        data = json.loads(CACHE.read_text())
    rows = data["rows"]
    day = [date.fromisoformat(r["date"]) for r in rows]
    actual, mean, p10, p90, pers = (np.array([r[k] for r in rows], float)
                                    for k in ("actual", "mean", "p10", "p90", "persistence"))
    switch = np.array([r["switch"] for r in rows])
    clim = np.mean(list(data["actual"].values()))

    def mae(f):
        return np.mean(np.abs(f - actual))

    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.2, 2.9), gridspec_kw={"width_ratios": [3, 1],
                                                                        "wspace": 0.3})
    ax.fill_between(day, p10, p90, color="#1f77b4", alpha=0.2, lw=0, step=None,
                    label="forecast 10–90%")
    ax.plot(day, mean, color="#1f77b4", lw=1.2, label=f"forecast mean (MAE {mae(mean):.0f})")
    ax.plot(day, pers, color="#999999", lw=0.7, ls="--",
            label=f"persistence (MAE {mae(pers):.0f})")
    ax.axhline(clim, color="#999999", lw=0.7, ls=":",
               label=f"climatology (MAE {mae(clim):.0f})")
    ax.scatter(day, actual, s=10, color="black", zorder=3, label="measured")
    for d, s in zip(day, switch):
        if s:
            ax.axvspan(mdates.date2num(d) - 0.5, mdates.date2num(d) + 0.5, color="#ffbb78",
                       alpha=0.35, lw=0, zorder=0)
    ax.set_ylabel("passes per day (within 5 km)", fontsize=7)
    ax.set_ylim(0, max(actual.max(), p90.max()) * 1.35)
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%-d %b"))
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Patch(color="#ffbb78", alpha=0.35))
    labels.append("direction switched")
    ax.legend(handles, labels, fontsize=5.5, frameon=False, ncol=3, loc="upper left")
    ax.text(0.0, -0.17, "(a)", transform=ax.transAxes, fontsize=7, weight="bold")

    err = 100 * (mean - actual) / np.maximum(actual, 1)
    groups = [err[~switch], err[switch]]
    bx.axhspan(100 * (R11 - 1), 100 * (1 / R11 - 1), color="#2ca02c", alpha=0.15, lw=0)
    bx.boxplot(groups, widths=0.5, showfliers=False, medianprops={"color": "black"})
    top = 160            # clip the y axis here; points above are marked with their value
    for k, g in enumerate(groups, 1):
        jitter = np.full(len(g), k) + np.random.default_rng(k).uniform(-0.12, 0.12, len(g))
        inside_ = g <= top
        bx.scatter(jitter[inside_], g[inside_], s=6, color="#1f77b4", zorder=3)
        if (~inside_).any():
            bx.plot(jitter[~inside_], np.full((~inside_).sum(), top), "^", ms=3,
                    color="#1f77b4", zorder=3, clip_on=False)
            bx.text(k - 0.2, top, ", ".join(f"{v:+.0f}%" for v in sorted(g[~inside_])),
                    fontsize=5, va="center", ha="right")
    bx.set_ylim(-100, top + 8)
    bx.set_xticks([1, 2], [f"steady\n({len(groups[0])} days)", f"switch\n({len(groups[1])} days)"])
    bx.set_ylabel("forecast error (% of measured)", fontsize=7)
    ok, ok_pers = accurate(mean, actual), accurate(pers, actual)
    inside = [ok[~switch].mean(), ok[switch].mean()]
    bx.set_title(f"green: at least {R11:.0%} accurate (R11)\nsteady {inside[0]:.0%}, "
                 f"switch {inside[1]:.0%}", fontsize=6)
    bx.text(0.0, -0.17, "(b)", transform=bx.transAxes, fontsize=7, weight="bold")
    for a in (ax, bx):
        a.tick_params(labelsize=6)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"forecast_backtest.{ext}", dpi=300, bbox_inches="tight")
    print(f"{len(rows)} days; MAE model {mae(mean):.0f}, persistence {mae(pers):.0f}, "
          f"climatology {mae(clim):.0f}")
    print(f"at least {R11:.0%} accurate: forecast steady {inside[0]:.0%} ({len(groups[0])} days), "
          f"switch {inside[1]:.0%} ({len(groups[1])} days); persistence steady "
          f"{ok_pers[~switch].mean():.0%}, switch {ok_pers[switch].mean():.0%}")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
