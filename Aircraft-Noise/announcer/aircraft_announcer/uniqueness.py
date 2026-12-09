"""How unusual a heard aircraft is. Version 2 only announces unusual ones.

Each heard flight is described by its airline, aircraft model, the end of its route that is not
Heathrow and, when the model is unknown, its ADS-B category. Each feature is scored against the
heard history, weighted by recency so a flight 60 days ago counts half:

    share(v)  = sum over values u of min(weight(u), weight(v)) / total weight
    excess(v) = -log2 (weight(v) / total weight) - entropy of the feature, if > 0
    bits(v)   = 0.3 * -log2 share(v)  +  0.7 * excess(v)

share is like a p-value and excess is how much more surprising the value is than usual for
that feature. The flight's score is its rarest feature plus half of what the airline and model
pair adds. Scores are ranked among the last 14 days of heard flights, and the top
UNIQUE_TOP_PERCENT are announced with a lead-in from the feature that made them rare.

"""

import bisect
import math
import re
import time
from collections import deque

from .config import ALWAYS_UNIQUE, HOME_AIRPORT, UNIQUE_MIN_HISTORY, UNIQUE_TOP_PERCENT
from .speech import spoken_model

WINDOW_DAYS = 14         # days of recent flights the percentile is taken among
HALF_LIFE_DAYS = 60      # a flight this many days old counts half as much as one today
PAIR_WEIGHT = 0.5        # share of a rare airline and model pair's extra rarity that counts
SURPRISAL_SHARE = 0.7    # bits = 0.3 share + 0.7 excess
RESCORE_S = 600          # how often the recent flights are re-ranked

# ADS-B emitter categories, merged where the difference cannot be heard
CATEGORIES = {"A1": "light aircraft", "A2": "small aircraft", "A3": "airliner", "A4": "airliner",
              "A5": "heavy", "A6": "fast jet", "A7": "helicopter", "B1": "glider",
              "B2": "balloon", "B4": "microlight", "B6": "drone"}
FEATURES = ("airline", "model", "place", "category")
PAIR = "airline+model"
# The pair is the reason only when it adds at least this much over its rarer half
PAIR_REASON_BITS = 1.0
EPOCH = 1.7e9            # start time for the growing weights

def features(d):
    """The scored features of a flight. Unknown values are left out, as unknown is not rare."""
    origin, destination = d.get("origin"), d.get("destination")
    model = d.get("model") or d.get("aircraft_model")
    f = {"airline": d.get("airline"),
         # "Atr 72" and "ATR 72" are the same model
         "model": re.sub(r"\s+", " ", model).strip().lower() if model else None,
         "place": destination if origin == HOME_AIRPORT else origin,
         # the category stands in for the model only when the model is unknown
         "category": None if model else CATEGORIES.get(d.get("category"))}
    f = {k: v for k, v in f.items() if v}
    if "airline" in f and "model" in f:
        f[PAIR] = f"{f['airline']} | {f['model']}"
    return f


class Counts:
    """Recency-weighted counts of one feature's values.
    
        Newer flights get larger weights instead of older ones decaying. Only ratios are used, so
        this is the same and adding a flight changes one number instead of every count.
    """

    def __init__(self, half_life_s):
        self.half_life_s = half_life_s
        self.weight = {}           # summed weight per value
        self.count = {}            # flight count per value
        self.last = {}             # when each value was last heard
        self.total = 0.0
        self.sorted = None         # sorted weights and running sums, rebuilt when needed

    def add(self, value, t):
        """Counts one flight. Returns (earlier flights with this value, when last heard)."""
        before = (self.count.get(value, 0), self.last.get(value))
        w = self.weight_at(t)
        self.weight[value] = self.weight.get(value, 0.0) + w
        self.count[value] = before[0] + 1
        self.last[value] = t
        self.total += w
        self.sorted = None
        return before

    def weight_at(self, t):
        return 2 ** ((t - EPOCH) / self.half_life_s)

    def bits(self, value, bump=0.0):
        """How rare a value is, in bits. bump adds extra weight to this value, used to score an
                earlier flight as if it were heard now.
        """
        if value not in self.weight or not self.total:
            return 0.0
        if self.sorted is None:
            weights = sorted(self.weight.values())
            sums, run = [], 0.0
            for w in weights:
                run += w
                sums.append(run)
            # the feature's entropy, its average surprise
            entropy = math.log2(run) - sum(w * math.log2(w) for w in weights) / run
            self.sorted = (weights, sums, entropy)
        weights, sums, entropy = self.sorted
        w = self.weight[value] + bump
        i = bisect.bisect_right(weights, w)
        # every value counts up to this one's weight, so values seen equally often are not
        # ranked by how recently they were heard
        tail = (sums[i - 1] if i else 0.0) + w * (len(weights) - i) + bump
        total = self.total + bump
        rare = -math.log2(min(1.0, tail / total))
        # surprise beyond the feature's average, so features with many values do not win
        # just by having many
        surprise = -math.log2(w / total) - entropy
        return (1 - SURPRISAL_SHARE) * rare + SURPRISAL_SHARE * max(0.0, surprise)


class Uniqueness:
    """The heard history's counts and the recent flights the percentile is taken among."""

    def __init__(self, rows=()):
        half_life = HALF_LIFE_DAYS * 86400
        self.counts = {k: Counts(half_life) for k in (*FEATURES, PAIR)}
        self.flights = 0
        self.recent = deque()          # (ts, features) of recent flights
        self.recent_scores = []        # their sorted scores
        self.rescored = 0.0
        for row in rows:
            self.add(row["ts"], features(row))

    @classmethod
    def from_db(cls, db):
        """Counts from every heard row, oldest first."""
        names = ("ts", "airline", "origin", "destination", "aircraft_model", "category")
        rows = db.execute(f"SELECT {', '.join(names)} FROM heard ORDER BY ts")
        return cls(dict(zip(names, row)) for row in rows)

    def add(self, ts, f):
        seen = {k: self.counts[k].add(v, ts) for k, v in f.items()}
        self.flights += 1
        self.recent.append((ts, f))
        while self.recent and self.recent[0][0] < ts - WINDOW_DAYS * 86400:
            self.recent.popleft()
        return seen

    def raw_score(self, f, bump=0.0):
        """(score in bits, reason feature, bits per feature) against the current counts."""
        bits = {k: self.counts[k].bits(v, bump) for k, v in f.items() if k != PAIR}
        if not bits:
            return 0.0, None, bits
        reason = max(bits, key=bits.get)
        score = bits[reason]
        if PAIR in f:
            # the pair counts only for what it adds over its rarer half
            pair = self.counts[PAIR].bits(f[PAIR], bump)
            extra = pair - max(bits["airline"], bits["model"])
            if extra > 0:
                score += PAIR_WEIGHT * extra
            if pair >= bits[reason] + PAIR_REASON_BITS:
                reason = PAIR
            bits[PAIR] = pair
        return score, reason, bits

    def score(self, d, ts=None):
        """Adds a heard flight to the history and says how unusual it is. Returns its score,
                percentile, whether to announce it, the reason and the lead-in words.
        """
        ts = time.time() if ts is None else ts
        f = features(d)
        seen = self.add(ts, f)
        score, why, bits = self.raw_score(f)
        if ts - self.rescored >= RESCORE_S:
            # Rank against what earlier flights would score if heard now, since scores shift
            # as the history grows.
            now = self.counts["airline"].weight_at(ts)
            self.recent_scores = sorted(
                self.raw_score(g, now - self.counts["airline"].weight_at(t))[0]
                for t, g in self.recent)
            self.rescored = ts
        ranked = self.recent_scores
        below = bisect.bisect_left(ranked, score)
        level = bisect.bisect_right(ranked, score) - below
        percentile = 100 * (below + level / 2) / len(ranked) if ranked else 0.0
        unique = (self.flights > UNIQUE_MIN_HISTORY and why is not None
                  and percentile >= 100 - UNIQUE_TOP_PERCENT)
        reason = None
        if why:
            before, last = seen[why]
            reason = (f"{why} {f[why]} ({before} before"
                      + (f", last {(ts - last) / 86400:.0f} days ago)" if last else ")"))
        phrase = lead_in(why, d, seen[why], ts) if why else None
        model = f.get("model", "")
        special = next((words for key, words in ALWAYS_UNIQUE.items() if key in model), None)
        if special:
            unique, phrase, reason = True, special, f"always: {model}"
        return {"uniqueness": round(score, 2), "percentile": round(percentile, 1),
                "unique": unique, "always": bool(special), "reason": reason,
                "lead_in": phrase}


NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def lead_in(why, d, seen, ts):
    """A few words before the sentence, from what made the flight rare."""
    before, last = seen
    if before == 0:
        return "First time heard:"
    days = (ts - last) / 86400 if last else 0
    if days < 3:
        return "A rare visitor:"
    weeks = round(days / 7)
    gap = (f"{NUMBERS[weeks]} weeks" if days >= 14 and weeks < len(NUMBERS)
           else f"{NUMBERS[round(days)]} days" if round(days) < len(NUMBERS) else "months")
    model = d.get("model") or d.get("aircraft_model")
    what = {"model": spoken_model(model) if model else None,
            "airline": re.sub(r"\s*\([^)]*\)", "", d.get("airline") or "") + " flight",
            "category": CATEGORIES.get(d.get("category")),
            "place": f"flight {'to' if d.get('origin') == HOME_AIRPORT else 'from'} "
                     f"{d.get('destination') if d.get('origin') == HOME_AIRPORT else d.get('origin')}",
            PAIR: f"{d.get('airline')} {spoken_model(model) if model else ''}".strip()}.get(why)
    return f"The first {what} in {gap}:" if what else "A rare visitor:"
