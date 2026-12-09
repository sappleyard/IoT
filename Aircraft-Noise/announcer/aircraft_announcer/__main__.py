"""The announcer service. Every second it asks the model whether the mics hear an aircraft.
If they do, it finds which aircraft it is and may announce it on the Sonos.

    python -m aircraft_announcer                 # run the service
    python -m aircraft_announcer --dry-run       # log what it would say without speaking
    python -m aircraft_announcer --say "Hello"   # speak one sentence now

Version 1 announces every heard aircraft and version 2 only unusual ones.
Every heard aircraft is logged in announcer.db with its score and what was said.

"""

import argparse
import logging
import queue
import sqlite3
import threading
import time
from collections import Counter

import numpy as np

from . import config as C
from .detector import Detector, latest_windows, open_levels
from .flights import Lookups, Tracker
from .sonos import ClipServer, Speaker
from .speech import Voice, sentence
from .uniqueness import Uniqueness

log = logging.getLogger("announcer")

SCHEMA = """
CREATE TABLE IF NOT EXISTS heard (
    ts             REAL NOT NULL,   -- unix time of the window the model fired on (its last second)
    hex            TEXT NOT NULL,   -- ICAO address of the matched aircraft
    callsign       TEXT,
    slant_km       REAL,            -- distance when the heard sound was sent
    alt_ft         INTEGER,         -- above sea level
    probability    REAL,            -- the model's highest probability over the mics
    mics           TEXT,            -- which mics heard it, e.g. 'A,B'
    model          TEXT,            -- the model that heard it
    airline        TEXT,
    origin         TEXT,
    destination    TEXT,
    aircraft_model TEXT,
    text           TEXT,            -- the announcement (said, or would have been)
    status         TEXT NOT NULL,   -- announced / not unique (v2) / quiet hours / paused /
                                    -- dry run / speaker failed
    category       TEXT,            -- ADS-B emitter category, e.g. A5 (heavy), A7 (helicopter)
    uniqueness     REAL,            -- how rare, in bits (uniqueness.py)
    percentile     REAL,            -- of that, among the recent heard flights (0-100)
    reason         TEXT             -- the feature that made it rare, e.g. 'model boeing 747 (2 before)'
);
CREATE INDEX IF NOT EXISTS heard_ts ON heard (ts);
"""


def version():
    """1 (every heard aircraft) or 2 (only unusual ones), from the version file or config."""
    try:
        return int(C.VERSION_FILE.read_text().strip())
    except (OSError, ValueError):
        return C.VERSION


def quiet_hours(t):
    hour = time.localtime(t).tm_hour
    if C.QUIET_FROM_HOUR > C.QUIET_UNTIL_HOUR:      # quiet hours can run across midnight
        return hour >= C.QUIET_FROM_HOUR or hour < C.QUIET_UNTIL_HOUR
    return C.QUIET_FROM_HOUR <= hour < C.QUIET_UNTIL_HOUR


class Announcer(threading.Thread):
    """Handles heard aircraft one at a time: look up, build the sentence, speak and log.
        Runs in its own thread so detection never misses a second.
    """

    def __init__(self, model_name, dry_run):
        super().__init__(daemon=True)
        self.jobs = queue.Queue()
        self.model_name = model_name
        self.dry_run = dry_run
        self.next_free = 0.0      # the detection loop waits for this before queueing another
        self.working = False      # busy with a job
        self.stats = Counter()
        self.clips_dir = C.CACHE_DIR / "clips"
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.voice = None if dry_run else Voice()
        self.speaker = None if dry_run else Speaker(C.SPEAKER, ClipServer(self.clips_dir, C.HTTP_PORT))

    def busy(self, now):
        return self.working or not self.jobs.empty() or now < self.next_free

    def run(self):
        db = sqlite3.connect(C.ANNOUNCER_DB, timeout=30)
        db.executescript(SCHEMA)
        lookups = Lookups(db)
        uniqueness = Uniqueness.from_db(db)
        log.info("v%d; uniqueness history: %d heard aircraft (v2 announces the top %g%%)",
                 version(), uniqueness.flights, C.UNIQUE_TOP_PERCENT)
        while True:
            heard, silent = self.jobs.get()    # reason not to speak, or None
            self.working = True
            score = {}
            try:
                d = lookups.details(heard)
                text = sentence(d)
                score = uniqueness.score(d, heard["ts"])
                v2 = version() == 2
                status = ("not unique" if v2 and not score["unique"]
                          else silent or ("dry run" if self.dry_run else None))
                if v2 and score["unique"]:
                    text = f"{score['lead_in']} {text}"
                if status is None:
                    started = time.time()
                    if v2:      # version 1 has no gap, so each clip cuts off the one before
                        self.next_free = started + C.MIN_GAP_S
                    clip = self.clips_dir / f"{time.time_ns()}.wav"
                    self.voice.to_wav(text, clip)
                    played = self.speaker.play(clip, C.VOLUME, restore=v2)
                    status = "announced" if played else "speaker failed"
                    if played:
                        log.info("speech started %.1f s after detection", played - heard["ts"])
                    for old in sorted(self.clips_dir.glob("*.wav"))[:-10]:
                        old.unlink()
                    if v2:
                        self.next_free = max(self.next_free, time.time())
                log.info("v%d %s (%.1f bits, %.0f%%, %s): %s", 2 if v2 else 1, status,
                         score["uniqueness"], score["percentile"], score["reason"], text)
            except Exception:   # one bad lookup or clip must not stop the announcer
                log.exception("announcing %s failed", heard)
                d, text, status = heard, None, "failed"
            self.stats[status] += 1
            db.execute("INSERT INTO heard (ts, hex, callsign, slant_km, alt_ft, probability, "
                       "mics, model, airline, origin, destination, aircraft_model, text, status, "
                       "category, uniqueness, percentile, reason) VALUES (:ts, :hex, :callsign, "
                       ":slant_km, :alt_ft, :probability, :mics, :model, :airline, :origin, "
                       ":destination, :aircraft_model, :text, :status, :category, :uniqueness, "
                       ":percentile, :reason)",
                       {"airline": None, "origin": None, "destination": None, "category": None,
                        **d, "uniqueness": score.get("uniqueness"),
                        "percentile": score.get("percentile"), "reason": score.get("reason"),
                        "aircraft_model": d.get("model"), "model": self.model_name,
                        "text": text, "status": status, "alt_ft": d.get("alt_ft")})
            db.commit()
            self.working = False


def run(dry_run, model):
    detector = Detector(model)
    scores = detector.meta.get("scores", {})
    log.info("model %s (threshold %.3f%s)", model, detector.threshold,
             "".join(f", {k} {v}" for k, v in scores.items()))
    log.info("quiet hours %02d:00-%02d:00, at least %d s between announcements, volume %d%s",
             C.QUIET_FROM_HOUR, C.QUIET_UNTIL_HOUR, C.MIN_GAP_S, C.VOLUME,
             " (dry run: nothing is spoken)" if dry_run else "")
    if C.PAUSE_FILE.exists():
        log.info("paused: nothing will be spoken while %s exists (heard aircraft are still logged)",
                 C.PAUSE_FILE)
    tracker = Tracker()
    announcer = Announcer(model, dry_run)
    announcer.start()
    levels = open_levels()
    handled = {}              # when each aircraft was last queued, so it is announced once per pass
    stats = Counter()
    next_summary = time.time() + C.SUMMARY_EVERY_S

    while True:
        tick = time.time()
        tracker.poll()
        try:
            wins = latest_windows(levels)
        except sqlite3.Error as e:
            log.warning("reading levels: %s", e)
            wins = {}
        stats["judged"] += bool(wins)
        if wins:
            mics = sorted(wins)
            probs = detector.probability(np.stack([wins[m][1] for m in mics]))
            fired = [m for m, p in zip(mics, probs) if p >= detector.threshold]
            if fired:
                stats["heard"] += 1
                t = max(wins[m][0] for m in fired)
                match = tracker.match(t)
                if match is None:
                    stats["no aircraft matched"] += 1
                elif tick - handled.get(match["hex"], 0) > C.REANNOUNCE_AFTER_S:
                    silent = ("paused" if C.PAUSE_FILE.exists()
                              else "quiet hours" if quiet_hours(tick) else None)
                    if silent or version() == 1 or not announcer.busy(tick):
                        handled[match["hex"]] = tick
                        announcer.jobs.put(({**match, "ts": t, "mics": ",".join(fired),
                                             "probability": float(max(probs))}, silent))
                    # still speaking the previous one, so try again next second

        if tick >= next_summary:
            log.info("last %d min: %d s judged, %d s heard (%d s with no aircraft to match); "
                     "%s; tracking %d aircraft", C.SUMMARY_EVERY_S // 60, stats["judged"],
                     stats["heard"], stats["no aircraft matched"],
                     ", ".join(f"{v} {k}" for k, v in announcer.stats.items()) or "none heard",
                     len(tracker.tracks))
            stats.clear()
            announcer.stats.clear()
            next_summary = tick + C.SUMMARY_EVERY_S
            handled = {h: ts for h, ts in handled.items() if tick - ts < C.REANNOUNCE_AFTER_S}
        time.sleep(max(0.0, 1.0 - (time.time() - tick)))


def say(text):
    clips = C.CACHE_DIR / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    clip = clips / "say.wav"
    Voice().to_wav(text, clip)
    speaker = Speaker(C.SPEAKER, ClipServer(clips, C.HTTP_PORT))
    print("played" if speaker.play(clip, C.VOLUME) else "not played (see the warning above)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="don't speak, just log")
    parser.add_argument("--say", metavar="TEXT", help="speak TEXT on the Sonos now and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.say:
        say(args.say)
    else:
        run(args.dry_run, C.MODEL)


if __name__ == "__main__":
    main()
