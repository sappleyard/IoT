"""Settings for the Pi services."""

import json
import os
from pathlib import Path

# Data is kept outside the code folder.
DATA_DIR = Path(os.environ.get("AIRCRAFT_NOISE_DATA", Path.home() / "aircraft-noise-data"))
DB_PATH = DATA_DIR / "noise.db"

# While this file exists both services pause and release the serial port.
PAUSE_FILE = DATA_DIR / "PAUSED"

# The receiver location, read from location.json, which is kept out of git.
# geoid_m converts GPS altitudes to height above sea level.
LOCATION_FILE = Path(__file__).resolve().parent.parent / "location.json"


def home_location():
    """(lat, lon, alt_m, geoid_m) from LOCATION_FILE."""
    try:
        loc = json.loads(LOCATION_FILE.read_text())
        return loc["lat"], loc["lon"], loc.get("alt_m", 0.0), loc.get("geoid_m", 0.0)
    except (OSError, ValueError, KeyError) as e:
        raise SystemExit(f'Need {LOCATION_FILE} like '
                         f'{{"lat": 51.5, "lon": -0.1, "alt_m": 8, "geoid_m": 46}} ({e})')


# ADS-B logger
AIRCRAFT_JSON = "/run/readsb/aircraft.json"   # written by readsb every second
MAX_RANGE_KM = 60          # ignore aircraft further away than this
STALE_AFTER_S = 5          # data older than this means readsb has stopped
PASS_RADIUS_KM = 5         # an aircraft within this slant range makes a pass
PASS_END_S = 60            # a pass ends once the aircraft has been out of range this long
# Very low and very slow aircraft count as on the ground, as the ground flag is not always set.
GROUND_MAX_ALT_FT = 100
GROUND_MAX_SPEED_KT = 30

# Archive
# Archive bucket and keys, kept outside the code folder and git.
ARCHIVE_CONFIG = Path.home() / ".config" / "aircraft-noise" / "r2.json"
KEEP_DAYS = 30             # days of levels and positions kept on the Pi
ARCHIVE_AFTER_S = 3600     # a UTC day counts as finished this long after midnight

# Bridge link
SERIAL_BAUD = 115200
SUMMARY_EVERY_S = 600      # how often to log a health line per mic
BRIDGE_SILENT_S = 180      # warn if the bridge heartbeat stops for this long

BANDS_HZ = [63, 125, 250, 500, 1000, 2000, 4000]   # octave band centres, as the nodes send them

# The mics, keyed by their node's MAC address. cal_db is added to each mic's levels.
MICS = {
    "28:05:A5:35:B6:50": {"name": "A", "cal_db": -6.0},
    "28:05:A5:35:E0:EC": {"name": "B", "cal_db": -6.0},
}
