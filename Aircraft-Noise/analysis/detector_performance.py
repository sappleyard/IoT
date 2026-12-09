#!/usr/bin/env python3
"""Figure: detector performance on the held-out folds (main text).

(a) ROC curves of the three detectors (threshold, boosting, CNN) over model/train.py's 7-fold
    cross-validation: the mean curve, the fold-to-fold spread (min-max of the folds) shaded, and
    each detector's operating point (its threshold, chosen on the validation fold) marked
(b) mean octave spectrum, dB above background at the loudest second of the last 10 s, of true
    aircraft windows, the threshold's false positives and the CNN's false positives
(c) passes detected (any window over the threshold) by class and slant-distance bin

The CV is model/train.py --cv exactly (same windows, folds, guards, seed, helicopter weight),
rerun here to keep each fold's test scores. It trains the CNN 7 times (about an hour).

    ../.venv/bin/python analysis/detector_performance.py           # run the CV, then plot
    ../.venv/bin/python analysis/detector_performance.py --local   # plot the saved scores
    python3 analysis/detector_performance.py --source dataset --local   # from dataset/data/
"""

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
CACHE = HERE / "data" / "detector_cv.npz"
DATASET = HERE.parent / "dataset" / "data"
FIGURES = HERE / "figures"
sys.path.insert(0, str(HERE.parent / "model"))
NAMES = ("threshold", "boosting", "cnn")
LABELS = {"threshold": "threshold (LAmax rise)", "boosting": "boosted trees", "cnn": "CNN"}
COLOURS = {"threshold": "#7f7f7f", "boosting": "#2ca02c", "cnn": "#d62728"}
BANDS = ["63", "125", "250", "500", "1k", "2k", "4k"]
DIST_BINS = [(0, 1.2), (1.2, 2), (2, 20)]     # nearly every pass is one of the two arrival
                                               # streams, ~1.1 and ~1.3 km slant
DIST_LABELS = ["< 1.2", "1.2–2", "> 2"]
MIN_PASSES = 20                                # fewer: the bar is drawn hatched, "too few"


def run_cv(data, cache):
    import torch                                                  # noqa: F401  (train needs it)
    import train
    from sklearn.ensemble import HistGradientBoostingClassifier

    d = train.prepare(dict(np.load(data)))
    x, y = d["x"], d["y"]
    out = {"fold_of": np.full(len(y), -1), **{f"{n}_score": np.full(len(y), np.nan) for n in NAMES},
           **{f"{n}_thr": np.zeros(train.FOLDS) for n in NAMES}}
    for test_fold in range(train.FOLDS):
        tr, va, te, _ = train.sets(d, test_fold)
        print(f"fold {test_fold + 1}/{train.FOLDS}: {tr.sum()} train, {te.sum()} test", flush=True)
        out["fold_of"][te] = test_fold
        w_tr = np.where((d["heli"][tr] == 1) & (y[tr] == 1), train.HELI_WEIGHT, 1.0)

        s_va, s_te = train.threshold_scores(x[va]), train.threshold_scores(x[te])
        out["threshold_thr"][test_fold] = train.best_threshold(s_va, y[va])
        out["threshold_score"][te] = s_te

        gb = HistGradientBoostingClassifier(max_iter=200, class_weight="balanced",
                                            random_state=train.SEED)
        gb.fit(train.summary_features(x[tr]), y[tr], sample_weight=w_tr)
        out["boosting_thr"][test_fold] = train.best_threshold(
            gb.predict_proba(train.summary_features(x[va]))[:, 1], y[va])
        out["boosting_score"][te] = gb.predict_proba(train.summary_features(x[te]))[:, 1]

        scale = x[tr].std(axis=(0, 2), keepdims=True)[0] + 1e-6
        xs = (x / scale).astype(np.float32)
        model = train.train_cnn(xs[tr], y[tr], xs[va], y[va], train.EPOCHS, train.SEED, w_tr)
        out["cnn_thr"][test_fold] = train.best_threshold(train.cnn_scores(model, xs[va]), y[va])
        out["cnn_score"][te] = train.cnn_scores(model, xs[te])
        cache.parent.mkdir(exist_ok=True)
        np.savez_compressed(cache, **out)        # after every fold, in case it's stopped
    return out


def roc(score, y):
    """False- and true-positive rates over every threshold."""
    order = np.argsort(-score)
    yy = y[order]
    tp, fp = np.cumsum(yy == 1), np.cumsum(yy == 0)
    return np.r_[0, fp / max(fp[-1], 1)], np.r_[0, tp / max(tp[-1], 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true", help="plot the saved scores")
    parser.add_argument("--source", choices=("dataset", "db"), default="db",
                        help="dataset: the published windows and scores in dataset/data/")
    args = parser.parse_args()
    import train
    data, cache = ((DATASET / "windows.npz", DATASET / "detector_cv.npz") if args.source == "dataset"
                   else (train.DATA, CACHE))
    cv = dict(np.load(cache)) if args.local else run_cv(data, cache)
    d = dict(np.load(data))
    y, folds = d["y"], cv["fold_of"]
    n_folds = int(folds.max()) + 1
    tested = folds >= 0

    fig = plt.figure(figsize=(7.2, 2.7))
    grid = fig.add_gridspec(1, 3, width_ratios=[1.1, 1, 1], wspace=0.38)
    ax, bx, cx = (fig.add_subplot(grid[0, k]) for k in range(3))

    # (a) ROC per fold on a common FPR grid (log x: the quiet seconds are what matter)
    fpr_grid = np.logspace(-4, 0, 300)
    for name in NAMES:
        curves, points = [], []
        for f in range(n_folds):
            m = folds == f
            fpr, tpr = roc(cv[f"{name}_score"][m], y[m])
            curves.append(np.interp(fpr_grid, fpr, tpr))
            pred = cv[f"{name}_score"][m] >= cv[f"{name}_thr"][f]
            points.append((pred[y[m] == 0].mean(), pred[y[m] == 1].mean()))
        curves = np.array(curves)
        ax.fill_between(fpr_grid, curves.min(0), curves.max(0), color=COLOURS[name], alpha=0.2,
                        lw=0)
        ax.plot(fpr_grid, curves.mean(0), color=COLOURS[name], lw=1, label=LABELS[name])
        p = np.array(points)
        ax.errorbar(p[:, 0].mean(), p[:, 1].mean(), xerr=p[:, 0].std(), yerr=p[:, 1].std(),
                    fmt="o", ms=3.5, color=COLOURS[name], mec="black", mew=0.5, lw=0.7,
                    zorder=4)
        print(f"{name}: operating point FPR {p[:, 0].mean():.4f}, TPR {p[:, 1].mean():.3f}")
    ax.set_xscale("log")
    ax.set_xlim(1e-4, 1)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("false-positive rate (quiet seconds)", fontsize=6.5)
    ax.set_ylabel("true-positive rate (aircraft seconds)", fontsize=6.5)
    ax.legend(fontsize=5.5, frameon=False, loc="lower right", bbox_to_anchor=(1, 0.2))
    ax.text(0.98, 0.03, f"{n_folds} held-out folds\nband: fold min–max\ndot: chosen threshold",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=5.3, color="#555555")

    # (b) spectra at the loudest second (LAmax, channel 1) of each window's last 10 s
    last = d["x"][:, :, -10:]
    peak = last[:, 1, :].argmax(axis=1)
    bands = last[np.arange(len(y)), 2:9, peak]          # windows x 7, dB above background
    groups = [("aircraft windows", tested & (y == 1), "black", "-"),
              ("threshold false positives", tested & (y == 0) & (
                  cv["threshold_score"] >= cv["threshold_thr"][np.maximum(folds, 0)]),
               COLOURS["threshold"], "--"),
              ("CNN false positives", tested & (y == 0) & (
                  cv["cnn_score"] >= cv["cnn_thr"][np.maximum(folds, 0)]), COLOURS["cnn"], "-")]
    for label, m, colour, ls in groups:
        mean = bands[m].mean(axis=0)
        sem = bands[m].std(axis=0) / np.sqrt(m.sum())
        bx.errorbar(range(7), mean, yerr=sem, color=colour, ls=ls, marker="o", ms=2.5, lw=1,
                    capsize=1.5, label=f"{label} ({m.sum():,})")
    bx.axhline(0, color="#999999", lw=0.5)
    bx.set_xticks(range(7), BANDS)
    bx.set_xlabel("octave band (Hz)", fontsize=6.5)
    bx.set_ylabel("dB above background", fontsize=6.5)
    bx.legend(fontsize=5.3, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2),
              ncol=1)

    # (c) passes detected, by class and distance (all folds' test passes together)
    width = 0.27
    labels = DIST_LABELS + ["heli"]
    for k, name in enumerate(NAMES):
        pred = cv[f"{name}_score"] >= cv[f"{name}_thr"][np.maximum(folds, 0)]
        pos = tested & (y == 1)
        keys = d["mic"][pos].astype(np.int64) * 10**7 + d["pass_id"][pos]
        uniq, inv = np.unique(keys, return_inverse=True)
        found = np.bincount(inv, weights=pred[pos]) > 0
        slant = np.zeros(len(uniq))
        slant[inv] = d["slant"][pos]
        heli = np.zeros(len(uniq), bool)
        heli[inv] = d["heli"][pos] == 1
        rates, counts = [], []
        for lo, hi in DIST_BINS:
            b = (slant >= lo) & (slant < hi) & ~heli
            rates.append(found[b].mean() if b.any() else np.nan)
            counts.append(b.sum())
        rates.append(found[heli].mean())
        counts.append(heli.sum())
        few = np.array(counts) < MIN_PASSES
        x = np.arange(len(labels)) + (k - 1) * width
        cx.bar(x[~few], 100 * np.array(rates)[~few], width, color=COLOURS[name],
               label=LABELS[name])
        cx.bar(x[few], 100 * np.array(rates)[few], width, color="none",
               edgecolor=COLOURS[name], hatch="////", lw=0.5)
        print(f"{name}: recall by bin", dict(zip(labels, np.round(rates, 3))), counts)
    cx.set_xticks(range(len(labels)), [f"{lab}\n({c:,})" for lab, c in zip(labels, counts)],
                  fontsize=5.5)
    for i, c in enumerate(counts):
        if c < MIN_PASSES:
            cx.text(i, 102, "too few", ha="center", fontsize=5, color="#666666")
    cx.set_ylim(0, 105)
    cx.set_ylabel("passes detected (%)", fontsize=6.5)
    cx.set_xlabel("fixed-wing slant (km), then helicopters;\n(passes in each)", fontsize=6)

    for a, tag in ((ax, "a"), (bx, "b"), (cx, "c")):
        a.tick_params(labelsize=6)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        a.text(-0.02, 1.04, f"({tag})", transform=a.transAxes, fontsize=7, weight="bold")

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"detector_performance.{ext}", dpi=300, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'detector_performance.pdf'}")


if __name__ == "__main__":
    main()
