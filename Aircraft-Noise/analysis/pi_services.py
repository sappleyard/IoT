#!/usr/bin/env python3
"""Figure: the Pi's services and the tables they write and read (main text, links to R5).

Left, the services (four systemd units, Restart=always, none Requires another; two cron jobs).
Right, the tables in noise.db and announcer.db with their key columns. Arrows are writes (one
writer per table); each table lists its readers. The announcer only reads noise.db: its one
write goes to announcer.db. The ts columns share one key, the Pi's clock when a row was received.

    python3 analysis/pi_services.py      -> analysis/figures/pi_services.png and .pdf
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                    # noqa: E402
from matplotlib.patches import FancyArrowPatch, Rectangle         # noqa: E402

FIGURES = Path(__file__).parent / "figures"
BLUE = "#1f77b4"
GREY = "#777777"

OUT_X, OUT_W = 0, 12          # cron outputs
SVC_X, SVC_W = 19, 24         # services
TAB_X, TAB_W = 57, 41         # tables

SVC_H = 7.4
SERVICES = {                  # title, subtitle lines, y centre
    "readsb":    ("readsb", ["systemd", "RTL-SDR in"], 58),
    "logger":    ("adsb-logger", ["systemd"], 47),
    "bridge":    ("bridge-link", ["systemd", "bridge ESP32 on USB in"], 37),
    "archive":   ("archive.py", ["cron 01:15"], 26),
    "announcer": ("aircraft-announcer", ["systemd · aircraft.json in",
                                         "noise.db read-only · Sonos out"], 15),
    "publish":   ("publish.sh", ["cron 01:30"], 4),
}

TAB_H = 7.0
TABLES = {                    # title, key columns, readers, y centre, writer
    "positions": ("aircraft_positions", "ts · hex · lat · lon · alt",
                  "archive.py (then deletes)", 57, "logger"),
    "passes":    ("passes", "closest_ts · hex · first_ts · last_ts",
                  "archive.py · publish.sh", 49, "logger"),
    "coverage":  ("logger_coverage", "start_ts · end_ts",
                  "archive.py · publish.sh", 41, "logger"),
    "levels":    ("levels", "ts · mic · laeq · lamax · 7 bands",
                  "aircraft-announcer · archive.py (then deletes)", 33, "bridge"),
    "archived":  ("archived", "day · tbl · md5 · pruned_ts",
                  "archive.py", 25, "archive"),
    "heard":     ("heard", "ts · hex · mics · status",
                  "publish.sh", 8, "announcer"),
}


def box(ax, x, y, w, h, lines):
    """A box with lines of (text, size, colour), stacked about its centre."""
    ax.add_patch(Rectangle((x, y - h / 2), w, h, fill=False, lw=0.9))
    step = 2.0
    top = y + step * (len(lines) - 1) / 2
    for i, (text, size, colour) in enumerate(lines):
        ax.text(x + w / 2, top - i * step, text, ha="center", va="center", fontsize=size,
                color=colour)


def arrow(ax, a, b, writes=True, rad=0.0):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=6,
                                 lw=0.9 if writes else 0.7,
                                 ls="-" if writes else (0, (3, 2)),
                                 color="black" if writes else GREY,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))


def spread(n, centre, height):
    """n points spread along a box edge of this height."""
    if n == 1:
        return [centre]
    return [centre + height * 0.3 - i * height * 0.6 / (n - 1) for i in range(n)]


def main():
    fig, ax = plt.subplots(figsize=(7.2, 4.7))
    ax.set_xlim(0, 100)
    ax.set_ylim(-6, 63.5)
    ax.axis("off")

    for title, subs, y in SERVICES.values():
        box(ax, SVC_X, y, SVC_W, SVC_H, [(title, 7.6, "black")] + [(t, 5.9, "black") for t in subs])

    # the two databases, as dashed frames around their tables
    for label, first, last in (("noise.db", "positions", "archived"),
                               ("announcer.db", "heard", "heard")):
        top = TABLES[first][3] + TAB_H / 2 + 2.8
        bottom = TABLES[last][3] - TAB_H / 2 - 1.0
        ax.add_patch(Rectangle((TAB_X - 1.5, bottom), TAB_W + 3, top - bottom, fill=False,
                               lw=0.7, ls=(0, (4, 2)), ec=GREY))
        ax.text(TAB_X - 0.8, top - 1.3, label, ha="left", va="center", fontsize=6.8,
                weight="bold")
    for title, cols, readers, y, _ in TABLES.values():
        keyed = cols.split(" · ")[0].endswith("ts")
        box(ax, TAB_X, y, TAB_W, TAB_H, [(title, 7.6, "black"),
                                         (cols, 5.9, BLUE if keyed else "black"),
                                         (f"read by {readers}", 5.4, GREY)])

    # writes: one writer per table, arrows spread along each service's right edge
    for svc, (_, _, sy) in SERVICES.items():
        mine = [t for t, v in TABLES.items() if v[4] == svc]
        for t, py in zip(mine, spread(len(mine), sy, SVC_H)):
            arrow(ax, (SVC_X + SVC_W, py), (TAB_X - 0.3, TABLES[t][3]))

    # readsb feeds the logger (and the announcer) through a file, not the database
    rs, ly = SERVICES["readsb"][2], SERVICES["logger"][2]
    mid = SVC_X + SVC_W / 2
    arrow(ax, (mid, rs - SVC_H / 2), (mid, ly + SVC_H / 2), writes=False)
    ax.text(mid + 0.8, (rs + ly) / 2, "aircraft.json", ha="left", va="center", fontsize=5.9,
            color=GREY, style="italic")

    # what the cron jobs send out
    for svc, title, sub in (("archive", "R2", "TBL/DAY.csv.gz"),
                            ("publish", "the site", "GitHub Pages")):
        y = SERVICES[svc][2]
        box(ax, OUT_X, y, OUT_W, SVC_H - 1, [(title, 7.6, "black"), (sub, 5.9, "black")])
        arrow(ax, (SVC_X, y), (OUT_X + OUT_W, y))

    # key
    ky = -1.2
    arrow(ax, (0, ky), (5, ky))
    ax.text(6, ky, "writes", va="center", fontsize=6.2)
    arrow(ax, (14, ky), (19, ky), writes=False)
    ax.text(20, ky, "reads", va="center", fontsize=6.2)
    ax.text(28, ky, "ts", va="center", fontsize=6.2, color=BLUE)
    ax.text(30.5, ky, "= the Pi's clock when the row arrived, the key the tables share",
            va="center", fontsize=6.2)
    ax.text(0, ky - 3, "systemd units: Restart=always, none requires another · "
            "noise.db in WAL mode: reads never block writes", va="center", fontsize=6.2,
            color=GREY)

    FIGURES.mkdir(exist_ok=True)
    for ext in ("pdf",):
        fig.savefig(FIGURES / f"pi_services.{ext}", dpi=300, bbox_inches="tight")
    print(f"Wrote {FIGURES / 'pi_services.pdf'}")


if __name__ == "__main__":
    main()
