#!/usr/bin/env python3
"""Fails if the published dataset could give away where the mics are.

    python3 dataset/test_privacy.py

Checks every file in dataset/data/:
  - no column, key or array is named like a latitude, longitude, distance or altitude
  - no text file holds the receiver's coordinates, read from the git-ignored location.json
    (or HOME_LAT and HOME_LON), so the coordinates are never written in this file
  - no text file holds a time finer than the hour
"""

import json
import os
import re
import sys
import zipfile
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
LOCATION = Path(__file__).resolve().parent.parent / "collection" / "pi" / "location.json"
BAD_NAME = re.compile(r"lat|lon|lng|dist|alt|receiver|geoid", re.I)
FINE_TIME = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d|T\d\d:(?!00Z)\d\d")


def home():
    if "HOME_LAT" in os.environ:
        return float(os.environ["HOME_LAT"]), float(os.environ["HOME_LON"])
    if LOCATION.exists():
        loc = json.loads(LOCATION.read_text())
        return float(loc["lat"]), float(loc["lon"])
    return None


def names(path):
    """Every column, key or array name in a file."""
    if path.suffix == ".npz":
        with zipfile.ZipFile(path) as z:
            return [n.removesuffix(".npy") for n in z.namelist()]
    text = path.read_text()
    if path.suffix == ".csv":
        return text.splitlines()[0].split(",")
    if path.suffix == ".json":
        found = []

        def walk(v):
            if isinstance(v, dict):
                found.extend(v)
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(json.loads(text))
        return found
    return []


def main():
    problems = []
    coords = home()
    if coords is None:
        print("No location.json or HOME_LAT and HOME_LON here, so coordinates were not checked")
    for path in sorted(DATA.iterdir()):
        for name in names(path):
            if BAD_NAME.search(str(name)):
                problems.append(f"{path.name}: named like a location: {name}")
        if path.suffix in (".csv", ".json", ".txt", ".md"):
            text = path.read_text()
            if coords:
                for value in coords:
                    for dp in (3, 4):
                        s = f"{abs(value):.{dp}f}"
                        if s in text:
                            problems.append(f"{path.name}: holds a home coordinate ({dp} dp)")
            if FINE_TIME.search(text):
                problems.append(f"{path.name}: holds a time finer than the hour")
    for p in problems:
        print("FAIL", p)
    if problems:
        sys.exit(1)
    print(f"OK: {len(list(DATA.iterdir()))} files")


if __name__ == "__main__":
    main()
