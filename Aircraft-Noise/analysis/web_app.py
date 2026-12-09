#!/usr/bin/env python3
"""Figure: the web app (main text): two crops of the live site with numbered callouts,
(a) above (b) at full page width.

(a) the 10-day forecast: 1 expected passes, 2 confidence, 3 reason text
(b) the Heard page's highlights: 1 hour-rounded times (privacy), 2 route and aircraft from
    public lookups, 3 uniqueness label

Screenshots are taken from https://sappleyard.github.io/flight-passes/ with headless Chrome at
2x scale, so the crop boxes below are in those pixels. The Heard page's highlights table is
wider than the page, so it is shot from a copy of the live page with the width cap lifted, which
loads the live scripts and data.

    python3 analysis/web_app.py            # take fresh screenshots, then build the figure
    python3 analysis/web_app.py --local    # reuse analysis/data/shots/*.png
"""

import argparse
import subprocess
import urllib.request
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

# page, window width (CSS px), widen, crop box (left, top, right, bottom), callouts
# [(number, x, y) in page pixels]: x is the column header each one points at
PANELS = [
    ("outlook", 1100, False, (32, 680, 2168, 942),
     [(1, 600, 708), (2, 905, 708), (3, 1056, 708)]),
    ("index", 1900, True, (66, 800, 2468, 1057),
     [(1, 112, 826), (2, 1020, 826), (3, 2226, 826)]),
]
WIDE = "<style>header .bar, main, footer { max-width: 1900px; }</style>"


def screenshot(page, width, widen):
    SHOTS.mkdir(parents=True, exist_ok=True)
    url = f"{SITE}{page}.html"
    if widen:
        html = urllib.request.urlopen(url).read().decode()
        html = html.replace("<head>", f'<head><base href="{SITE}">').replace("</head>", WIDE + "</head>")
        copy = SHOTS / f"{page}-wide.html"
        copy.write_text(html)
        url = copy.resolve().as_uri()
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=2", f"--window-size={width},1400",
                    "--virtual-time-budget=8000", f"--screenshot={SHOTS / page}.png", url],
                   check=True, capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if not args.local:
        for page, width, widen, _, _ in PANELS:
            screenshot(page, width, widen)

    crops = [Image.open(SHOTS / f"{page}.png").crop(box) for page, _, _, box, _ in PANELS]
    # stacked, (a) above (b), at full page width; each panel as tall as its crop
    heights = [c.height / c.width for c in crops]
    width_in = 7.0
    fig, axes = plt.subplots(2, 1, figsize=(width_in, width_in * sum(heights) + 0.9),
                             gridspec_kw={"height_ratios": heights, "hspace": 0.2})
    for ax, crop, (page, _, _, box, callouts), tag in zip(axes, crops, PANELS, "ab"):
        ax.imshow(crop)
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_color("#cccccc")
            side.set_linewidth(0.6)
        for n, x, y in callouts:       # numbered circle above the panel, a line to the header
            ax.annotate(str(n), (x - box[0], 0), xytext=(0, 9),
                        textcoords="offset points", xycoords="data", annotation_clip=False,
                        ha="center", va="center", fontsize=7, color="white", weight="bold",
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
