#!/usr/bin/env python3
"""Writes outlook.json: expected passes for each of the next 10 days, the confidence and why.

Each simulated day is west (westerly nearly all day), east (easterly nearly all day) or switch.
The outlook names the most likely kind:
  passes      the median count of the runs of that kind
  confidence  the share of runs of that kind, as a percentage
  reason      a short phrase from REASONS
It also gives wind and weather, and keeps each past day's forecast as history so the site can
score it. Weather is requested for Heathrow only.

    forecast.py OUT.json

"""

import argparse
import json
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np

import model
import weather

DB = Path.home() / "aircraft-noise-data" / "noise.db"
DAYS = 10
RUNS = 4000
DAYTIME = range(7, 22)          # local hours the wind and weather summary covers
SETTLED_SHARE = 0.8             # a day is west or east if at least this share of its
                                # daytime hours are
UNSURE = 60                     # below this confidence (%) the reason says why it is unsure
SPREAD_KT = 4.0                 # ensemble spread in tailwind (knots) above which
                                # the weather itself is unsure
REASONS = {"west": "Westerly wind, arrivals overhead",
           "east": "Easterly wind, arrivals over Windsor",
           "switch": "Wind direction change mid day",
           "edge": "Marginal wind, runway direction uncertain",
           "far": "Far ahead, forecast uncertain"}
SEED = 1                        # fixed seed so reruns give the same numbers
KEPT = ("date", "passes", "confidence", "kind")     # fields kept in history


def history(out):
    """The previous outlook's history plus its forecast for the following day."""
    try:
        old = json.loads(Path(out).read_text())
    except (OSError, ValueError):
        return []
    past = {h["date"]: h for h in old.get("history", [])}
    if not old.get("generated"):
        return list(past.values())
    ahead = (date.fromisoformat(old["generated"]) + timedelta(days=1)).isoformat()
    for day in old.get("days", []):
        if day["date"] == ahead and ahead not in past:
            past[ahead] = {k: day[k] for k in KEPT}
    return [past[d] for d in sorted(past)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out")
    args = parser.parse_args()

    now = int(time.time()) // model.HOUR_S * model.HOUR_S     # start of the current hour
    hist = model.history(DB, now)
    label = model.labels(hist)
    # Fetch a little past now, as each hour's wind looks a few hours ahead.
    grid = np.arange(hist["ts"][0], now + model.LOOKAHEAD_H * model.HOUR_S, model.HOUR_S)
    hours, tail = weather.analysis(int(grid[0]), int(grid[-1]) + model.HOUR_S)
    tail = model.fill(np.interp(grid, hours, tail, left=np.nan, right=np.nan))
    tail = model.lookahead(tail)[:len(hist["ts"])]
    params, cov, gamma, _ = model.fit_chain(label, tail)
    means = model.count_means(hist, gamma)
    spread = model.day_spread(hist, gamma, means)
    # The current state from the labels and wind so far.
    _, _, _, start = model.forward_backward(params, label, tail)

    midnight = model.today_start(now)
    end = model.today_start(midnight + (DAYS + 0.5) * 86400)  # local midnight after day 10
    ens_hours, ens_tail = weather.ensemble(DAYS + 2)
    future = np.arange(now, end, model.HOUR_S, dtype=np.int64)
    tails = model.lookahead([np.interp(future, ens_hours, m, right=np.nan) for m in ens_tail])
    rng = np.random.default_rng(SEED)
    per_hour, path = model.simulate(params, cov, start, tails, means, spread, future, RUNS, rng)
    today = model.local_date([now])[0]
    so_far = int(hist["passes"][hist["ts"] >= midnight].sum())
    dates, totals = model.daily(future, per_hour, (today, so_far))

    det_hours, speed, direction, code = weather.deterministic(DAYS + 1)
    det_dates = model.local_date(det_hours)
    daytime = np.isin(model.local_hour(det_hours), DAYTIME)
    # Today's past hours count with the direction the model thinks they had.
    past = (hist["ts"] >= midnight) & np.isin(model.local_hour(hist["ts"]), model.LABEL_HOURS)
    past_west = int((gamma[past, model.WEST] > 0.5).sum())
    future_dates = model.local_date(future)
    labelled = np.isin(model.local_hour(future), model.LABEL_HOURS)
    days = []
    for i, date in enumerate(dates[:DAYS]):
        pick = (det_dates == date) & daytime
        wind, words = weather.summary(speed[pick], direction[pick], code[pick])
        hours = (future_dates == date) & labelled
        west = (path[:, hours] == model.WEST).sum(axis=1)
        n = hours.sum()
        if date == today:
            west, n = west + past_west, n + past.sum()
        share = west / max(n, 1)
        kind = np.where(share >= SETTLED_SHARE, "west",
                        np.where(share <= 1 - SETTLED_SHARE, "east", "switch"))
        kinds, counts = np.unique(kind, return_counts=True)
        top = kinds[counts.argmax()]
        confidence = int(round(100 * counts.max() / len(kind)))
        # how much the ensemble disagrees about the day's wind
        disagree = np.nanstd(np.nanmean(tails[:, hours], axis=1)) if n else 0.0
        reason = (("far" if disagree > SPREAD_KT else "edge") if confidence < UNSURE
                  else str(top))
        days.append({"date": date, "passes": int(round(np.median(totals[kind == top, i]))),
                     "confidence": confidence, "reason": REASONS[reason], "kind": str(top),
                     "wind": wind, "weather": words})
        print(f"  {date}: {top} {confidence}% (ensemble sd {disagree:.1f} kt) -> {reason}")

    Path(args.out).write_text(json.dumps({"generated": today, "days": days,
                                          "history": history(args.out)}) + "\n")
    state = "west" if start[model.WEST] > 0.5 else "east"
    print(f"Outlook for {dates[0]}..{dates[DAYS - 1]}: now {state} "
          f"(P west {start[model.WEST]:.2f}); " + ", ".join(str(d["passes"]) for d in days))


if __name__ == "__main__":
    main()
