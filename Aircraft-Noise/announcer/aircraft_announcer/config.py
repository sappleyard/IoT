"""Settings for the announcer."""

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent

# The detection model, a NAME.onnx and NAME.json pair in announcer/models/.
MODEL = "cnn-heli4-2026-11-05"
MODELS_DIR = HERE.parent / "models"

# Announcements
QUIET_FROM_HOUR = 20       # no announcements from 20:00
QUIET_UNTIL_HOUR = 9       # until 09:00, heard aircraft are still logged
MIN_GAP_S = 30             # version 2: minimum time between announcements
VOLUME = 25                # Sonos volume, 0 to 100
SPEAKER = None             # Sonos IP address, or None to find one on the network
HTTP_PORT = 8765           # port the Sonos fetches each clip from
VOICE = "en_GB-alan-medium"   # Piper voice

# Version 1 announces every heard aircraft straight away.
# Version 2 announces only the top UNIQUE_TOP_PERCENT by uniqueness score, at least MIN_GAP_S
# apart, with a lead-in such as "First time heard", and restores what was playing afterwards.
# Models in ALWAYS_UNIQUE are always announced. The version file overrides VERSION.
VERSION = 2
UNIQUE_TOP_PERCENT = 3.0
UNIQUE_MIN_HISTORY = 500   # nothing is unique until this many aircraft have been heard
# Always announced, each with its own lead-in. Matched within the model name.
ALWAYS_UNIQUE = {"a380": "G.O.A.T.", "747": "G.O.A.T."}
HOME_AIRPORT = "London Heathrow"   # the end of a route that does not make a flight unusual

# Matching a heard sound to an aircraft
SPEED_OF_SOUND = 343.0     # speed of sound in m/s
# The model fires from about 5 s before to 15 s after an aircraft's sound arrives,
# so look for an aircraft whose sound arrived in this span.
ARRIVAL_BEFORE_S = 20
ARRIVAL_AFTER_S = 5
# Aircraft further away than this cannot be the one heard. Night allows more distance as
# aircraft stand out further from the quieter background.
MATCH_MAX_KM_DAY = 3.0
MATCH_MAX_KM_NIGHT = 8.0
NIGHT_HOURS = (23, 7)      # night hours, as used in training
REANNOUNCE_AFTER_S = 1200  # announce the same aircraft again only after 20 minutes
TRACK_HISTORY_S = 90       # how long each aircraft's positions are kept for matching

# Inputs shared with the collection services
DATA_DIR = Path(os.environ.get("AIRCRAFT_NOISE_DATA", Path.home() / "aircraft-noise-data"))
NOISE_DB = DATA_DIR / "noise.db"            # read only
ANNOUNCER_DB = DATA_DIR / "announcer.db"    # heard aircraft and the lookup cache
# While this file exists nothing is spoken. Heard aircraft are still logged.
PAUSE_FILE = DATA_DIR / "ANNOUNCER_PAUSED"
VERSION_FILE = DATA_DIR / "ANNOUNCER_VERSION"   # contains 1 or 2 and overrides VERSION
CACHE_DIR = DATA_DIR / "announcer-cache"    # route files, voice and spoken clips
AIRCRAFT_JSON = "/run/readsb/aircraft.json"
# The receiver location, from the collection code's location.json.
LOCATION_FILE = Path(os.environ.get("AIRCRAFT_NOISE_LOCATION",
                                    Path.home() / "aircraft-noise" / "location.json"))
STALE_LEVELS_S = 10        # mic levels older than this mean the mics or bridge are down

# Flight information
# Routes, airports and airline names from the VRS standing data, downloaded when first
# needed and refreshed weekly.
VRS_URL = "https://raw.githubusercontent.com/vradarserver/standing-data/main"
VRS_REFRESH_S = 7 * 86400
# Aircraft model by ICAO address from adsbdb, cached.
ADSBDB_URL = "https://api.adsbdb.com/v0"
ADSBDB_REFRESH_S = 30 * 86400
HTTP_TIMEOUT_S = 5

SUMMARY_EVERY_S = 600      # how often to log a health line
