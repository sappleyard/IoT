#!/usr/bin/env python3
"""Figure: the web app (main text): two tight crops of the live site with numbered callouts,
(a) above (b) at IEEE single-column width.

(a) the 10-day forecast: 1 expected passes, 2 confidence, 3 reason text
(b) the Heard page's highlights: 1 hour-rounded times (privacy), 2 route and aircraft from
    public lookups, 3 uniqueness label

Screenshots are taken from https://sappleyard.github.io/flight-passes/ with headless Chrome at
2x scale (1200 px wide), so the crop boxes below are in those pixels.

    python3 analysis/web_app.py            # take fresh screenshots, then build the figure
    python3 analysis/web_app.py --local    # reuse analysis/data/shots/*.png
"""

import argparse
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from PIL import Image                                # noqa: E402

HERE = Path(__file__).parent
SHOTS = HERE / "data" / "shots"
FIGURES = HERE / "figures"
SITE = "https://sappleyard.github.io/flight-passes/"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ACCENT = "#d62728"

# page, crop box (left, top, right, bottom), callouts [(number, x, y) in page pixels]: x is the
# middle of the column header each one points at (its line stops at the panel's top edge)
PANELS = [
    ("outlook", (50, 686, 1580, 1125),
     [(1, 608, 708), (2, 919, 708), (3, 1070, 708)]),
    ("index", (50, 800, 1545, 1180),
     [(1, 113, 828), (2, 700, 828), (3, 1417, 828)]),
]


def screenshot(page):
    SHOTS.mkdir(parents=True, exist_ok=True)
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=2", "--window-size=1200,1400",
                    "--virtual-time-budget=8000", f"--screenshot={SHOTS / page}.png",
                    f"{SITE}{page}.html"], check=True, capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if not args.local:
        for page, _, _ in PANELS:
            screenshot(page)

    crops = [Image.open(SHOTS / f"{page}.png").crop(box) for page, box, _ in PANELS]
    # stacked, (a) above (b), at IEEE single-column width; each panel as tall as its crop
    heights = [c.height / c.width for c in crops]
    width_in = 3.5
    fig, axes = plt.subplots(2, 1, figsize=(width_in, width_in * sum(heights) + 0.9),
                             gridspec_kw={"height_ratios": heights, "hspace": 0.3})
    for ax, crop, (page, box, callouts), tag in zip(axes, crops, PANELS, "ab"):
        ax.imshow(crop)
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_color("#cccccc")
            side.set_linewidth(0.6)
        for n, x, y in callouts:       # numbered circle above the panel, a line to the header
            ax.annotate(str(n), (x - box[0], 0), xytext=(0, 9),
                        textcoords="offset points", xycoords="data", annotation_clip=False,
                        ha="center", va="center", fontsize=6.5, color="white", weight="bold",
                        bbox={"boxstyle": "circle,pad=0.25", "fc": ACCENT, "ec": "white",
                              "lw": 0.6},
                        arrowprops={"arrowstyle": "-", "color": ACCENT, "lw": 0.7,
                                    "shrinkA": 0, "shrinkB": 0})
        ax.text(0, -0.04, f"({tag})", transform=ax.transAxes, fontsize=7, weight="bold",
                va="top")

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"web_app.{ext}", dpi=400, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'web_app.pdf'}")


if __name__ == "__main__":
    main()
