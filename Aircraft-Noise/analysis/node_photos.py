#!/usr/bin/env python3
"""Figures: a mic node, labelling the parts in the bill of materials.

node_open.pdf      the node opened, from above (main text)
node_mounted.pdf   the node mounted, lid on (appendix)

Photos in analysis/data/photos/ (open.jpg, mounted.jpg). Label positions are in each photo's
own pixels (after the crop): (text, text xy, [points the leader lines go to]).
The PDF carries no EXIF, so the photos' metadata never reaches the report.

    python3 analysis/node_photos.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from PIL import Image, ImageOps                      # noqa: E402

HERE = Path(__file__).parent
PHOTOS = HERE / "data" / "photos"
FIGURES = HERE / "figures"
ACCENT = "#d62728"
WIDTH_OPEN_IN = 2.3        # narrower than the column, to save space in the main text

# photo, crop box (left, top, right, bottom) or None, labels
PANELS = [
    ("open.jpg", None, [
        ("INMP441 mic under\nfoam windscreen", (95, 45), [(300, 190)]),
        ("I²S wiring (6 wires)", (95, 625), [(300, 520)]),
        ("ESP32 dev board", (700, 40), [(600, 300)]),
        ("USB-C: power", (905, 200), [(672, 326)]),
        ("breadboard", (905, 610), [(630, 425)]),
        ("foam-filled ports\nthrough the wall", (300, 400), [(160, 320), (465, 520)]),
    ]),
    ("mounted.jpg", (500, 1150, 2650, 2211), [
        ("sealed food box,\nclip lid", (330, 110), [(800, 80)]),
        ("foam-filled port", (180, 930), [(520, 630)]),
        ("USB power cable", (1950, 870), [(1430, 980)]),
    ]),
]


def panel(name, box, labels, width_in, out):
    """One photo with its labels, width_in wide, saved as out."""
    im = ImageOps.exif_transpose(Image.open(PHOTOS / name)).convert("RGB")
    im = im.crop(box) if box else im
    fig, ax = plt.subplots(figsize=(width_in, width_in * im.height / im.width))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.imshow(im)
    ax.set_xticks([])
    ax.set_yticks([])
    for side in ax.spines.values():
        side.set_color("#cccccc")
        side.set_linewidth(0.6)
    for text, xy_text, points in labels:
        for k, point in enumerate(points):     # one label, a leader line to each point
            ax.annotate(text, point, xytext=xy_text, ha="center", va="center", fontsize=6,
                        alpha=1 if k == 0 else 0,
                        bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": ACCENT,
                              "lw": 0.6} if k == 0 else None,
                        arrowprops={"arrowstyle": "-", "color": ACCENT, "lw": 0.8,
                                    "shrinkA": 0, "shrinkB": 0})
            ax.plot(*point, "o", ms=2, color=ACCENT)
    FIGURES.mkdir(exist_ok=True)
    fig.savefig(FIGURES / out, dpi=400, bbox_inches="tight")
    print(f"Wrote {FIGURES / out}")


def main():
    for (name, box, labels), out, width_in in zip(PANELS, ("node_open.pdf", "node_mounted.pdf"),
                                                  (WIDTH_OPEN_IN, 3.5)):
        panel(name, box, labels, width_in, out)


if __name__ == "__main__":
    main()
