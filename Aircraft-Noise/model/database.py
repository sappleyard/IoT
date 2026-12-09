"""A copy of the Pi's database on the laptop, for audibility.py and dataset.py.

Saved as model/data/noise.db, which is kept out of git. Days the Pi has pruned are merged back
from the R2 archive, each downloaded once into model/data/archive/.

"""

import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "data" / "noise.db"
ARCHIVE_CACHE = HERE / "data" / "archive"   # days downloaded from R2
HOST = "sebpi@sebpi"


def fetch():
    """Copies the Pi's database safely with VACUUM INTO."""
    DB.parent.mkdir(exist_ok=True)
    script = ("import sqlite3, os\n"
              "os.path.exists('/tmp/noise-copy.db') and os.remove('/tmp/noise-copy.db')\n"
              "sqlite3.connect(os.path.expanduser('~/aircraft-noise-data/noise.db'))"
              ".execute(\"VACUUM INTO '/tmp/noise-copy.db'\")\n")
    subprocess.run(["ssh", HOST, "python3", "-"], input=script.encode(), check=True)
    subprocess.run(["scp", "-q", f"{HOST}:/tmp/noise-copy.db", str(DB)], check=True)
    subprocess.run(["ssh", HOST, "rm", "-f", "/tmp/noise-copy.db"], check=True)
    # Add back the older days the Pi has pruned.
    sys.path.insert(0, str(HERE.parent / "collection" / "pi"))
    from aircraft_noise.archive import merge
    db = sqlite3.connect(DB)
    merge(db, ARCHIVE_CACHE)
    db.close()
