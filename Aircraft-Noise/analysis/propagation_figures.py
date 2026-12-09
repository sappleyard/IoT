#!/usr/bin/env python3
"""Two figures from the same per-pass levels as summary.py (main text):

heard_fraction   fraction of fixed-wing passes heard (LAmax >= HEARD_RISE_DB above background)
                 per 250 m slant-distance bin out to 5 km (bins of MIN_BIN+ passes, 68% Wilson
                 intervals), one line per node, bin counts as faint bars (log), the 90% line, and where each node's fit cutoff falls (summary.py's
                 complete_range: the first 0.5 km step where fewer than 90% are heard)
propagation_fit  (one node per panel, stacked, IEEE column width) background-corrected LAmax against slant distance (log x), one point per heard
                 fixed-wing pass, coloured by size class; the fitted Eq. (4), LAmax = L1 -
                 20 log10 r - alpha (r - 1), per node; beyond the cutoff shaded "excluded from fit"

Size class: the ICAO type from the announcer's lookup cache (analysis/data/announcer.db, aircraft
heard since 3 Nov) where it has one, else the ADS-B emitter category (A5 heavy -> widebody,
A3/A4 -> narrowbody). A380 / 747 can only come from the cache.

    python3 analysis/propagation_figures.py
"""

import json
import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from summary import (DB, HEARD_RISE_DB, HELICOPTER, SPEED_OF_SOUND, complete_range,  # noqa
                     fit_propagation, load, model, window)

FIGURES = HERE / "figures"
LOOKUPS = HERE / "data" / "announcer.db"
BIN_KM = 0.25
MIN_BIN = 10                 # bins with fewer passes are not plotted
MAX_KM = 5.0
NODE_COLOURS = {"A": "#1f77b4", "B": "#ff7f0e"}
CLASSES = [("narrowbody", "#9ecae1", "o"), ("widebody", "#3182bd", "s"),
           ("A380 / 747", "#d62728", "D"), ("other / unknown", "#bbbbbb", ".")]


def size_class(icao_type, category):
    t = (icao_type or "").upper()
    if t == "A388" or t.startswith("B74"):
        return "A380 / 747"
    if t.startswith(("A33", "A34", "A35", "B76", "B77", "B78", "A30")):
        return "widebody"
    if t.startswith(("A31", "A32", "A2", "A22", "B73", "B75", "E1", "E2", "E7", "E9", "CRJ",
                     "BCS", "AT7", "DH8", "B46", "RJ")):
        return "narrowbody"
    if t:
        return "other / unknown"
    return {"A5": "widebody", "A3": "narrowbody", "A4": "narrowbody"}.get(category,
                                                                         "other / unknown")


def icao_types():
    out = {}
    for key, value in sqlite3.connect(LOOKUPS).execute(
            "SELECT key, value FROM lookup_cache WHERE key LIKE 'aircraft/%'"):
        try:
            out[key.split("/", 1)[1].lower()] = (json.loads(value).get("aircraft") or {}).get(
                "icao_type")
        except (ValueError, AttributeError, TypeError):   # a cached "not found" is null
            pass
    return out


def per_pass(m, rows):
    """For each pass: slant, LAmax over t_arr +-10 s, background (median LAeq 120-30 s before)."""
    out = []
    for hex_, closest, slant, category, cls in rows:
        arrival = closest + slant * 1000 / SPEED_OF_SOUND
        i, j = window(m["ts"], arrival - 10, arrival + 10)
        k, n = window(m["ts"], arrival - 120, arrival - 30)
        if j - i >= 10 and n - k >= 30:
            out.append((slant, m["lamax"][i:j].max(), np.median(m["laeq"][k:n]), cls))
    return out


def main():
    db = sqlite3.connect(DB)
    mics, _, _, _ = load(db)
    types = icao_types()
    rows = [(h, t, s, c, size_class(types.get((h or "").lower()), c)) for h, t, s, c in db.execute(
        "SELECT hex, closest_ts, closest_slant_km, category FROM passes ORDER BY closest_ts")
        if c != HELICOPTER]
    data = {}
    for name, m in mics.items():
        p = per_pass(m, rows)
        slant = np.array([r[0] for r in p])
        lamax = np.array([r[1] for r in p])
        bg = np.array([r[2] for r in p])
        cls = np.array([r[3] for r in p])
        heard = lamax - bg >= HEARD_RISE_DB
        l1, alpha, rms, n, cutoff = fit_propagation(slant, lamax, bg)
        data[name] = dict(slant=slant, lamax=lamax, bg=bg, cls=cls, heard=heard, l1=l1,
                          alpha=alpha, rms=rms, n=n, cutoff=cutoff)
        print(f"mic {name}: {len(slant)} fixed-wing passes, cutoff {cutoff:.2f} km, "
              f"L1 {l1:.1f} dB(A), alpha {alpha:.2f} dB/km, rms {rms:.1f} dB, n {n}; classes "
              + ", ".join(f"{c} {(cls == c).sum()}" for c, _, _ in CLASSES))

    heard_fraction(data)
    propagation_fit(data)


def heard_fraction(data):
    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    counts_ax = ax.twinx()
    edges = np.arange(0, MAX_KM + BIN_KM, BIN_KM)
    centres = edges[:-1] + BIN_KM / 2
    offset = {"A": -0.25, "B": 0.25}
    for name, d in data.items():
        idx = np.digitize(d["slant"], edges) - 1
        ok = (idx >= 0) & (idx < len(centres))
        n = np.bincount(idx[ok], minlength=len(centres))
        k = np.bincount(idx[ok], weights=d["heard"][ok], minlength=len(centres))
        enough = n >= MIN_BIN
        frac = np.where(enough, k / np.maximum(n, 1), np.nan)
        # 68% Wilson interval
        z, nn = 1.0, np.maximum(n, 1)
        centre = (frac + z * z / (2 * nn)) / (1 + z * z / nn)
        half = z * np.sqrt(frac * (1 - frac) / nn + z * z / (4 * nn * nn)) / (1 + z * z / nn)
        counts_ax.bar(centres + offset[name] * BIN_KM, n, BIN_KM / 2, color=NODE_COLOURS[name],
                      alpha=0.18, lw=0)
        x = centres + offset[name] * BIN_KM * 0.3
        ax.errorbar(x, 100 * frac, yerr=100 * np.abs([frac - (centre - half),
                                                      (centre + half) - frac]),
                    marker="o", ms=2.5, lw=1, capsize=1.2, color=NODE_COLOURS[name],
                    label=f"node {name}")
        ax.axvline(d["cutoff"], color=NODE_COLOURS[name], lw=0.8, ls="--")
        ax.text(d["cutoff"], 3 + 8 * (name == "B"), f" {name}: fit to {d['cutoff']:.1f} km",
                color=NODE_COLOURS[name], fontsize=5.5, ha="left")
    ax.axhline(90, color="black", lw=0.6, ls=":")
    ax.text(MAX_KM, 91, "90%", fontsize=5.5, ha="right", va="bottom")
    ax.set_xlim(0, MAX_KM)
    ax.set_ylim(0, 104)
    ax.set_xlabel("slant distance at closest approach (km)", fontsize=6.5)
    ax.set_ylabel(f"passes heard (%, ≥ {HEARD_RISE_DB} dB above background)", fontsize=6.5)
    counts_ax.set_yscale("log")
    counts_ax.set_ylim(1, 2e4)
    counts_ax.set_ylabel("passes per 250 m bin (bars, log)", fontsize=6, color="#888888")
    counts_ax.tick_params(labelsize=5.5, colors="#888888")
    ax.set_zorder(counts_ax.get_zorder() + 1)
    ax.patch.set_visible(False)
    ax.legend(fontsize=6, frameon=False, loc="lower left", bbox_to_anchor=(0, 0.12))
    ax.tick_params(labelsize=6)
    for a in (ax, counts_ax):
        a.spines["top"].set_visible(False)
    save(fig, "heard_fraction")


def propagation_fit(data):
    """One panel per node, stacked, at IEEE single-column width (3.5 in)."""
    fig, axes = plt.subplots(len(data), 1, figsize=(3.5, 2.3 * len(data)), sharex=True,
                             sharey=True, gridspec_kw={"hspace": 0.12})
    axes = np.atleast_1d(axes)
    r = np.logspace(np.log10(0.25), np.log10(MAX_KM), 200)
    for ax, (name, d) in zip(axes, data.items()):
        heard = d["heard"]
        aircraft = 10 * np.log10(10 ** (d["lamax"][heard] / 10) - 10 ** (d["bg"][heard] / 10))
        slant, cls = d["slant"][heard], d["cls"][heard]
        for label, colour, marker in CLASSES[::-1]:          # big classes drawn last, on top
            m = cls == label
            ax.scatter(slant[m], aircraft[m], s=4 if marker == "." else 6, marker=marker,
                       color=colour, alpha=0.7, lw=0, label=f"{label} ({m.sum()})")
        ax.axvspan(d["cutoff"], MAX_KM, color="#eeeeee", lw=0, zorder=0)
        ax.text(np.sqrt(d["cutoff"] * MAX_KM), 37, "excluded from fit\n(< 90% heard)",
                ha="center", fontsize=6, color="#666666")
        fit = r <= d["cutoff"]
        ax.plot(r[fit], model(r[fit], d["l1"], d["alpha"]), color="black", lw=1.2)
        ax.plot(r[~fit], model(r[~fit], d["l1"], d["alpha"]), color="black", lw=0.8, ls="--")
        ax.text(0.03, 0.04, f"L1 = {d['l1']:.1f} dB(A), α = {d['alpha']:.1f} dB/km\n"
                f"RMS = {d['rms']:.1f} dB, {d['n']} passes ≤ {d['cutoff']:.1f} km",
                transform=ax.transAxes, fontsize=6.3, va="bottom",
                bbox={"fc": "white", "ec": "#cccccc", "lw": 0.5, "pad": 2})
        ax.text(0.03, 0.96, f"node {name}", transform=ax.transAxes, fontsize=7.5,
                weight="bold", va="top")
        ax.set_ylabel("LAmax, bg removed (dB(A))", fontsize=7)
        ax.tick_params(labelsize=6.5)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    ax = axes[-1]
    ax.set_xscale("log")
    ax.set_xlim(0.25, MAX_KM)
    ax.set_xticks([0.3, 0.5, 1, 2, 3, 5], ["0.3", "0.5", "1", "2", "3", "5"])
    ax.set_xlabel("slant distance at closest approach (km, log)", fontsize=7)
    axes[0].set_ylim(35, 92)
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].legend(handles[::-1], labels[::-1], fontsize=6, frameon=False, loc="lower center",
                   bbox_to_anchor=(0.5, 1.0), ncol=2, markerscale=1.6, handletextpad=0.3,
                   columnspacing=1.0)
    save(fig, "propagation_fit")


def save(fig, name):
    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"{name}.{ext}", dpi=300, bbox_inches="tight")
    print(f"Wrote {FIGURES / name}.pdf")


if __name__ == "__main__":
    main()
