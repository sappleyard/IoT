#!/usr/bin/env python3
"""Figure: a mic node (main text), (a) above (b) at IEEE single-column width, labelling the
parts in Table VI.

(a) the node opened, from above
(b) the node mounted, lid on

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


def main():
    images = []
    for name, box, _ in PANELS:
        im = ImageOps.exif_transpose(Image.open(PHOTOS / name)).convert("RGB")
        images.append(im.crop(box) if box else im)
    heights = [im.height / im.width for im in images]
    width_in = 3.5
    fig, axes = plt.subplots(2, 1, figsize=(width_in, width_in * sum(heights) + 0.4),
                             gridspec_kw={"height_ratios": heights, "hspace": 0.14})
    for ax, im, (_, _, labels), tag in zip(axes, images, PANELS, "ab"):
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
        ax.text(0, -0.015, f"({tag})", transform=ax.transAxes, fontsize=7, weight="bold",
                va="top")

    FIGURES.mkdir(exist_ok=True)
    fig.savefig(FIGURES / "node_photos.pdf", dpi=400, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'node_photos.pdf'}")


if __name__ == "__main__":
    main()
