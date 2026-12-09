#!/usr/bin/env python3
"""Makes the report's figures and prints the numbers behind them, into analysis/figures/.

    python3 analysis/figures.py --source dataset   # from the published dataset/data/
    python3 analysis/figures.py --source db        # from model/data/noise.db and the caches

With --source dataset, Figs 2 and 5 are skipped: they need per-second levels and distances,
which are not published. With --source db, Fig 8 plots the saved cross-validation scores. Run
detector_performance.py on its own to retrain (about an hour).
"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent

# (figure, script, arguments for the dataset, arguments for the database or None if it has none)
FIGURES = [
    ("Fig. 2 example events", "example_events.py", None, []),
    ("Fig. 3 forecast backtest", "forecast_backtest.py", ["--source", "dataset"], ["--local"]),
    ("Fig. 5 propagation", "propagation_figures.py", None, []),
    ("Fig. 5 per-stream fit", "propagation_fit.py", None, []),
    ("Fig. 7 deployment health", "deployment_health.py", ["--source", "dataset"], ["--local"]),
    ("Fig. 8 detector performance", "detector_performance.py",
     ["--source", "dataset", "--local"], ["--local"]),
    ("Fig. 9 announcement load", "announcement_load.py", ["--source", "dataset"], ["--local"]),
    ("Fig. 10 switching curve", "switching_curve.py", ["--source", "dataset"], ["--local"]),
    ("Noise exposure", "noise_exposure.py", ["--source", "dataset"], ["--source", "db"]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=("dataset", "db"), default="dataset")
    args = parser.parse_args()
    failed = []
    for name, script, dataset_args, db_args in FIGURES:
        extra = dataset_args if args.source == "dataset" else db_args
        print(f"\n=== {name} ({script})", flush=True)
        if extra is None:
            print("skipped: needs the database")
            continue
        if subprocess.run([sys.executable, str(HERE / script), *extra]).returncode:
            failed.append(name)
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
