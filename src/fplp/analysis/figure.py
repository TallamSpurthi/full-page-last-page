"""Headline figure: follow-up when needed (y) vs. unnecessary fetching when not (x).

One point per signal form, with bootstrap 95% whiskers on both axes. y: needs-all tasks where
more rows exist. x: needs-all tasks on a full page that is truthfully the last one (extent
last_full); if the data have no such cells, page-1-sufficient tasks instead. Top-left means the agent
follows the signal: it fetches when the signal says more exist and stops when it says the page is the
last. A point to the right is not necessarily worse: one extra call to check a full last page can be
a sensible precaution, so the x axis is a cost, not an error rate (amendment 1).

Identity is carried by direct labels on every point. Every explicit form shares one marker (a blue
circle) and no signal has its own (a gray diamond), so the figure stays readable in grayscale print.
A light dashed diagonal marks y = x, where an agent ignores the signal's value: a form's height above
it is fetching when more rows exist minus fetching past a real last page. Text is at least 7 pt at the printed width;
the axes run a little past 0 and 100% so no marker is cut by the frame, and `text_collisions`
refuses to save a figure whose labels overlap or whose leader lines cross.

Usage:
  uv run fplp figure data/processed/pilot.csv --out results/figures/calibration
  ... --facet-models   # one panel per model, shared axes
"""

from __future__ import annotations

import argparse
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from fplp.analysis.common import MODEL_NAMES, analysis_sample

INK = "#0b0b0b"
INK_MUTED = "#52514e"
GRID = "#e4e3df"
SURFACE = "#fcfcfb"

STYLE = {  # color, marker
    "explicit signal": ("#2a78d6", "o"),
    "no signal": (INK_MUTED, "D"),
}
DIAGONAL = "#b9b7b0"  # the y = x reference line, lighter than the data
GROUND = {"boxstyle": "square,pad=0.05", "facecolor": SURFACE, "edgecolor": "none"}  # lines pass behind a label


def kind(form: str) -> str:
    return "no signal" if form == "none" else "explicit signal"
FONT = 7  # points at the printed width: the smallest text in any figure
LABEL = {
    "has_more": "has_more", "next_cursor": "next_cursor", "total_count": "total_count",
    "total_matches": "total_matches", "link_header": "Link header", "page_info": "pageInfo", "nl_note": "NL note (text)",
    "nl_note_json": "NL note (JSON)", "placeholder_row": "placeholder row",
    "cursor_plus_note": "cursor + note", "none": "no signal",
}


def _boot(x: np.ndarray, rng: np.random.Generator, n_boot: int) -> tuple[float, float, float]:
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    means = rng.choice(x, size=(n_boot, len(x)), replace=True).mean(axis=1)
    return x.mean(), np.quantile(means, 0.025), np.quantile(means, 0.975)


def _masks(d: pd.DataFrame) -> tuple[pd.Series, pd.Series, str]:
    """y: fetch needed. x: a truthful full last page if present, else page-1-sufficient tasks."""
    extent = d["extent"] if "extent" in d else pd.Series("more_full", index=d.index)
    y = (d["task_need"] == "needs_all") & (extent == "more_full")
    last_full = (d["task_need"] == "needs_all") & (extent == "last_full")
    if last_full.any():
        return y, last_full, "Extra fetches past a real last page (%)"
    return y, (d["task_need"] == "page1_sufficient") & (extent == "more_full"), "Fetched more when page 1 sufficed"


def points(df: pd.DataFrame, n_boot: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    d = analysis_sample(df)  # the pre-registered exclusions: refusals and empty replies
    d = d[(d["arm"] == "core") & (d["settled_on_page1"] == 0) & (d["own_small_page"] == 0)]  # as in the fetch tests
    ymask, xmask, _ = _masks(d)
    rows = []
    for form in sorted(d["signal_form"].unique()):
        y = d.loc[ymask & (d["signal_form"] == form), "follow_up"].to_numpy(dtype=float)
        x = d.loc[xmask & (d["signal_form"] == form), "follow_up"].to_numpy(dtype=float)
        ym, ylo, yhi = _boot(y, rng, n_boot)
        xm, xlo, xhi = _boot(x, rng, n_boot)
        rows.append({"form": form, "x": xm, "x_lo": xlo, "x_hi": xhi, "y": ym, "y_lo": ylo, "y_hi": yhi})
    return pd.DataFrame(rows)


# Candidate label offsets (points): near the marker first, then farther out with a leader line.
OFFSETS = [(dx * r, dy * r) for r in (1, 2, 3.4, 4.8, 6.5)
           for dx, dy in ((5, -2), (-5, -2), (0, 6), (0, -9), (5, 6), (-5, 6), (5, -9), (-5, -9))]
OFFSETS += [(dx, dy) for dx in (30, 45, 60) for dy in range(-48, 49, 8)]  # a label column beside a cluster
LEADER = 9  # points: a label farther than this from its marker gets a leader line


def _crosses(p1, p2, q1, q2) -> bool:
    """Whether segments p1-p2 and q1-q2 cross."""
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return side(q1, q2, p1) * side(q1, q2, p2) < 0 and side(p1, p2, q1) * side(p1, p2, q2) < 0


def _diagonal(ax):
    """The y = x line of a panel in display units, or None."""
    for line in ax.lines:
        if line.get_color() == DIAGONAL:
            (x0, y0), (x1, y1) = ax.transData.transform(line.get_xydata()[[0, -1]])
            return (x0, y0), (x1, y1)
    return None


def _cut(box, segment) -> bool:
    """Whether a line segment passes through a box anywhere along its length."""
    if segment is None:
        return False
    (x0, y0), (x1, y1) = segment
    return any(box[0] <= x0 + t * (x1 - x0) <= box[2] and box[1] <= y0 + t * (y1 - y0) <= box[3]
               for t in np.linspace(0, 1, 120))


def _through(segment, box) -> bool:
    """Whether a leader segment runs through a box (sampled along its middle)."""
    (x0, y0), (x1, y1) = segment
    return any(box[0] <= x0 + t * (x1 - x0) <= box[2] and box[1] <= y0 + t * (y1 - y0) <= box[3]
               for t in np.linspace(0.15, 0.85, 15))


def place_labels(ax, pts: pd.DataFrame, marks: pd.DataFrame | None = None, budget: int = 300000) -> None:
    """Label every point without collisions (presentation only). Each label takes one of the candidate
    offsets, near its marker first and farther out with a thin leader line. A candidate is allowed only if
    the label stays inside the plot area (outside it, labels collide with tick labels and axis titles),
    overlaps no other label, marker or fixed text, sits nearer its own point than any other when it has no
    leader, and its leader neither crosses another leader nor runs through a label or another marker.
    Labels are placed most-crowded first by a depth-first search over the candidates, and the allowed
    arrangement with the least total distance (leaders count extra) is drawn."""
    fig = ax.figure
    renderer = fig.canvas.get_renderer()
    px = fig.dpi / 72
    centers = [tuple(ax.transData.transform((p["x"], p["y"]))) for _, p in pts.iterrows()]
    r = 3 * px
    every = [tuple(ax.transData.transform((p["x"], p["y"]))) for _, p in (pts if marks is None else marks).iterrows()]
    markers = [(cx - r, cy - r, cx + r, cy + r) for cx, cy in every]  # every marker, also those sharing a label
    fixed = [(bb.x0, bb.y0, bb.x1, bb.y1) for bb in (t.get_window_extent(renderer) for t in ax.texts)]
    fb = ax.get_window_extent(renderer)
    diag = _diagonal(ax)
    labels = _labels(pts)
    sizes = []
    for text in labels:  # measure each label once
        t = ax.text(0, 0, text, fontsize=FONT)
        bb = t.get_window_extent(renderer)
        sizes.append((bb.width, bb.height))
        t.remove()

    def overlap(a, b, pad=1.0) -> bool:
        return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad

    def wide(b):  # a label with 2 pt of clearance, which a leader line must keep
        return (b[0] - 2 * px, b[1] - 2 * px, b[2] + 2 * px, b[3] + 2 * px)

    def candidate(i, dx, dy):
        (cx, cy), (w, h) = centers[i], sizes[i]
        x, y = cx + dx * px, cy + dy * px
        x0 = x if dx > 0 else x - w if dx < 0 else x - w / 2
        box = (x0, y, x0 + w, y + h)
        if abs(dx) <= LEADER and abs(dy) <= LEADER:
            return box, None
        return box, ((cx, cy), (min(max(cx, box[0]), box[2]), min(max(cy, box[1]), box[3])))

    def gap(box, c) -> float:  # distance from a point to a box
        return float(np.hypot(max(box[0] - c[0], 0, c[0] - box[2]), max(box[1] - c[1], 0, c[1] - box[3])))

    options = []
    for i in range(len(labels)):
        ok = []
        for dx, dy in OFFSETS:
            box, leader = candidate(i, dx, dy)
            if box[0] < fb.x0 or box[2] > fb.x1 or box[1] < fb.y0 or box[3] > fb.y1:
                continue
            if any(overlap(box, m) for m in markers if gap(m, centers[i]) > r) or any(overlap(box, f) for f in fixed):
                continue
            if leader is None and any(gap(box, c) < gap(box, centers[i]) + 2 * px for j, c in enumerate(centers) if j != i):
                continue
            if _cut(box, diag):  # the y = x line may not run through a label
                continue
            if leader is not None and any(_through(leader, m) for m in markers if gap(m, centers[i]) > r):
                continue
            ok.append((np.hypot(dx, dy) + (15 if leader is not None else 0), box, leader, (dx, dy)))
        options.append(sorted(ok, key=lambda o: o[0]))
    crowd = [sum(np.hypot(centers[i][0] - c[0], centers[i][1] - c[1]) < 50 * px for c in centers) for i in range(len(labels))]
    order = sorted(range(len(labels)), key=lambda i: (len(options[i]), -crowd[i]))
    best, left = None, [budget]

    def search(k, placed, cost):
        nonlocal best
        left[0] -= 1
        if left[0] < 0 or (best is not None and cost >= best[0]):
            return
        if k == len(order):
            best = (cost, dict(placed))
            return
        i = order[k]
        for c, box, leader, off in options[i]:
            clash = False
            for b, seg, _ in placed.values():
                if overlap(box, b) or (leader is not None and (_through(leader, wide(b)) or (seg is not None and _crosses(*leader, *seg)))) \
                        or (seg is not None and _through(seg, wide(box))):
                    clash = True
                    break
            if not clash:
                placed[i] = (box, leader, off)
                search(k + 1, placed, cost + c)
                del placed[i]

    search(0, {}, 0.0)
    if best is None:
        raise RuntimeError("no collision-free placement of the point labels; add candidate offsets")
    for i, (_, leader, (dx, dy)) in best[1].items():
        p = pts.iloc[i]
        ax.annotate(labels[i], (p["x"], p["y"]), xytext=(dx, dy), textcoords="offset points", fontsize=FONT, color=INK,
                    ha="left" if dx > 0 else "right" if dx < 0 else "center", va="bottom", zorder=4, bbox=GROUND,
                    arrowprops={"arrowstyle": "-", "color": INK_MUTED, "linewidth": 0.4, "shrinkA": 0, "shrinkB": 3}
                    if leader is not None else None)


def _labels(pts: pd.DataFrame) -> list[str]:
    return list(pts["label"]) if "label" in pts else [LABEL.get(f, f) for f in pts["form"]]


def label_points(ax, pts: pd.DataFrame) -> None:
    """Label a panel's points: in staggered rows when they all sit at 100% on the y axis, otherwise
    beside them. If no arrangement passes every check, the two points nearest each other on the page
    share one label ("has_more, next_cursor") and the search runs again, so points that coincide end up
    with one label; a shared label too wide for the panel lists the forms on separate lines."""
    place = ceiling_labels if at_ceiling(pts) else place_labels
    groups = pts.assign(label=_labels(pts)).reset_index(drop=True)
    budget = 600000
    while True:
        try:
            place(ax, groups, marks=pts, budget=budget)
            return
        except RuntimeError:
            if len(groups) == 1:
                raise
            groups, budget = _merge_nearest(ax, groups), 60000


def _merge_nearest(ax, groups: pd.DataFrame) -> pd.DataFrame:
    """Join the two labels whose points lie nearest each other on the page into one."""
    xy = ax.transData.transform(groups[["x", "y"]].to_numpy(dtype=float))
    pairs = [(np.hypot(*(xy[i] - xy[j])), i, j) for i in range(len(groups)) for j in range(i + 1, len(groups))]
    _, i, j = min(pairs)
    a, b = sorted((groups.iloc[i], groups.iloc[j]), key=lambda g: g["x"])
    text = f"{a['label']}, {b['label']}"
    renderer = ax.figure.canvas.get_renderer()
    t = ax.text(0, 0, text, fontsize=FONT)
    if t.get_window_extent(renderer).width > 0.8 * ax.get_window_extent(renderer).width:
        text = f"{a['label']}\n{b['label']}"
    t.remove()
    merged = {**a.to_dict(), "x": (a["x"] + b["x"]) / 2, "y": (a["y"] + b["y"]) / 2, "label": text}
    return pd.concat([groups.drop(index=[groups.index[i], groups.index[j]]), pd.DataFrame([merged])],
                     ignore_index=True)


def at_ceiling(pts: pd.DataFrame) -> bool:
    """Whether every point in a panel sits at 100% on the y axis (claude-sonnet-5-5's panel)."""
    return bool(len(pts)) and bool(np.allclose(pts["y"].to_numpy(dtype=float), 1.0))


def ceiling_note(ax, pts: pd.DataFrame) -> None:
    """When every point in a panel sits at 100% on the y axis, say so in the panel: the points then lie
    on one line and only their x positions differ."""
    if at_ceiling(pts):
        ax.text(0.73, 0.22, "Every point is at 100%\non the y axis", transform=ax.transAxes, fontsize=FONT,
                color=INK_MUTED, ha="center", va="center", style="italic")


def ceiling_labels(ax, pts: pd.DataFrame, marks: pd.DataFrame | None = None, budget: int = 200000,
                   tiers: int = 5) -> None:
    """Label a panel whose points all share one height in staggered rows below them, each label joined
    to its marker by a straight leader (presentation only). A label may sit in any row and shift sideways
    from its point; labels don't overlap, no leader crosses another or runs through a label, and the
    arrangement with the fewest rows, then the smallest shifts, is drawn."""
    fig = ax.figure
    renderer = fig.canvas.get_renderer()
    px = fig.dpi / 72
    labels = _labels(pts)
    sizes = []
    for text in labels:
        t = ax.text(0, 0, text, fontsize=FONT)
        bb = t.get_window_extent(renderer)
        sizes.append((bb.width, bb.height))
        t.remove()
    cx = [ax.transData.transform((p["x"], p["y"]))[0] for _, p in pts.iterrows()]
    cy = ax.transData.transform((0, float(pts["y"].iloc[0])))[1]
    frame = ax.get_window_extent(renderer)
    step = max(h for _, h in sizes) + 2.5 * px
    order = list(np.argsort(cx, kind="stable"))
    shifts = sorted({0, *(s * d * px for s in (-1, 1) for d in (8, 16, 24, 32, 44, 56))}, key=abs)

    def candidate(i, tier, shift):
        w, h = sizes[i]
        mid = min(max(cx[i] + shift, frame.x0 + w / 2), frame.x1 - w / 2)  # stay inside the panel
        top = cy - 9 * px - tier * step
        return (mid - w / 2, top - h, mid + w / 2, top), ((cx[i], cy - 3 * px), (mid, top))

    fixed = [tuple(t.get_window_extent(renderer).extents) for t in ax.texts]

    def fits(box, leader, placed) -> bool:  # the y = x line may pass behind a label (it has a panel-colour ground)
        if any(box[0] < f[2] and f[0] < box[2] and box[1] < f[3] and f[1] < box[3] for f in fixed):
            return False
        if any(_through(leader, f) for f in fixed):
            return False
        for b, seg in placed:
            if box[0] < b[2] + 2 * px and b[0] < box[2] + 2 * px and box[1] < b[3] and b[1] < box[3]:
                return False
            if _crosses(*leader, *seg) or _through(leader, b) or _through(seg, box):
                return False
        return True

    best, left = None, [budget]

    def search(k, placed, chosen, cost):
        nonlocal best
        left[0] -= 1
        if left[0] < 0 or (best is not None and cost >= best[0]):
            return
        if k == len(order):
            best = (cost, dict(chosen))
            return
        i = order[k]
        for tier in range(tiers):
            for shift in shifts:
                box, leader = candidate(i, tier, shift)
                if fits(box, leader, placed):
                    chosen[i] = (box, leader)
                    search(k + 1, [*placed, (box, leader)], chosen, cost + 100 * tier + abs(shift) / px)
                    del chosen[i]

    search(0, [], {}, 0.0)
    if best is None:
        raise RuntimeError("no staggered arrangement of the labels fits; allow more rows")
    inv = ax.transData.inverted()
    for i, (box, (start, end)) in best[1].items():
        (x0, y0), (x1, y1) = inv.transform(start), inv.transform(end)
        ax.plot([x0, x1], [y0, y1], color=INK_MUTED, linewidth=0.4, zorder=1)
        lx, ly = inv.transform(((box[0] + box[2]) / 2, box[3]))
        ax.text(lx, ly, labels[i], fontsize=FONT, color=INK, ha="center", va="top", zorder=4, bbox=GROUND)


NUMBER = re.compile(r"^[+\-\u2212]?[\d.,]+%?$")


def ink(text: str, box):
    """The part of a text box that carries ink: for a number (digits have no descenders and reach cap
    height), the band from the baseline to cap height of the font's line box; for other text, the box."""
    if not NUMBER.match(text.strip()):
        return box
    h = box.y1 - box.y0
    return type(box).from_extents(box.x0, box.y0 + 0.20 * h, box.x1, box.y0 + 0.83 * h)


def _boxes_overlap(a, b, tol: float = 0.5) -> bool:
    return a.x0 < b.x1 - tol and b.x0 < a.x1 - tol and a.y0 < b.y1 - tol and b.y0 < a.y1 - tol


def text_collisions(fig) -> list[str]:
    """What overlaps in a drawn figure: two pieces of text (labels, titles, tick labels, legend), a
    label and a marker other than its own, or two leader lines that cross or a leader that runs through
    a label. Empty when the figure is clean."""
    from matplotlib.collections import PathCollection
    from matplotlib.text import Annotation, Text
    from matplotlib.transforms import Bbox

    fig.canvas.draw()
    r = fig.canvas.get_renderer()

    def extent(t):  # the text alone: an annotation's own extent includes its leader line
        if isinstance(t, Annotation):
            t.update_positions(r)
        return Text.get_window_extent(t, r)

    texts = [(t.get_text(), ink(t.get_text(), extent(t))) for t in fig.texts if t.get_visible() and t.get_text()]
    for leg in fig.legends:
        texts += [(t.get_text(), ink(t.get_text(), extent(t))) for t in leg.get_texts()]
    markers, leaders = [], []
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        for t in [*ax.texts, ax.title, *ax.get_xticklabels(), *ax.get_yticklabels()]:
            if t.get_visible() and t.get_text().strip():
                texts.append((t.get_text(), ink(t.get_text(), extent(t))))
                if isinstance(t, Annotation) and t.arrow_patch is not None:
                    bb = extent(t)
                    x, y = ax.transData.transform(t.xy)
                    leaders.append(((x, y), (min(max(x, bb.x0), bb.x1), min(max(y, bb.y0), bb.y1)), t.get_text()))
        for line in ax.lines:
            if line.get_marker() not in (None, "None", "", " ") and line.get_linestyle() in ("None", "none", " ", ""):
                half = line.get_markersize() * fig.dpi / 72 / 2
                for x, y in ax.transData.transform(line.get_xydata()):
                    markers.append(Bbox.from_extents(x - half, y - half, x + half, y + half))
        for coll in ax.collections:
            if not isinstance(coll, PathCollection):  # scatter markers; whisker lines are not text obstacles
                continue
            sizes = coll.get_sizes()
            for k, (x, y) in enumerate(coll.get_offset_transform().transform(coll.get_offsets())):
                half = np.sqrt(sizes[k % len(sizes)] if len(sizes) else 36) * fig.dpi / 72 / 2
                markers.append(Bbox.from_extents(x - half, y - half, x + half, y + half))
    found = []
    page = fig.bbox
    for name, bb in texts:
        if bb.x0 < page.x0 - 0.5 or bb.x1 > page.x1 + 0.5 or bb.y0 < page.y0 - 0.5 or bb.y1 > page.y1 + 0.5:
            found.append(f"text {name!r} runs off the figure")
    found.extend(f"text {texts[a][0]!r} overlaps text {texts[b][0]!r}" for a in range(len(texts))
                 for b in range(a + 1, len(texts)) if _boxes_overlap(texts[a][1], texts[b][1]))
    for name, bb in texts:
        for m in markers:
            if _boxes_overlap(bb, m, tol=1.0):
                found.append(f"text {name!r} overlaps a marker")
                break
    for a in range(len(leaders)):
        found.extend(f"leaders of {leaders[a][2]!r} and {leaders[b][2]!r} cross" for b in range(a + 1, len(leaders))
                     if _crosses(leaders[a][0], leaders[a][1], leaders[b][0], leaders[b][1]))
        found.extend(f"leader of {leaders[a][2]!r} runs through {name!r}" for name, bb in texts
                     if name != leaders[a][2] and _through((leaders[a][0], leaders[a][1]), (bb.x0, bb.y0, bb.x1, bb.y1)))
    return found


def _upper(values: pd.Series) -> float:
    """Axis maximum: the next 25% step above the data, at least 50%, at most 100%."""
    top = np.nanmax(values.to_numpy(dtype=float)) if len(values) else 1.0
    return float(min(1.0, max(0.5, np.ceil((top + 0.02) * 4) / 4)))


def draw(ax, pts: pd.DataFrame, title: str | None = None, xmax: float = 1.0, ymax: float = 1.0) -> None:
    ax.set_facecolor(SURFACE)
    for _, p in pts.iterrows():
        color, marker = STYLE[kind(p["form"])]
        ax.errorbar(
            p["x"], p["y"],
            xerr=[[p["x"] - p["x_lo"]], [p["x_hi"] - p["x"]]],
            yerr=[[p["y"] - p["y_lo"]], [p["y_hi"] - p["y"]]],
            fmt="none", ecolor=color, elinewidth=1.0, alpha=0.9, capsize=0, zorder=2,
        )
        ax.scatter(p["x"], p["y"], s=22, marker=marker, color=color,
                   edgecolors=SURFACE, linewidths=0.8, zorder=3)  # surface ring on overlaps
    top = min(xmax, ymax)
    ax.plot([0, top], [0, top], color=DIAGONAL, linewidth=0.7, linestyle=(0, (3, 2)), zorder=1)
    ax.set_xlim(-0.04 * xmax, 1.04 * xmax)  # a margin past 0 and the top, so no marker is cut by the frame
    ax.set_ylim(-0.04 * ymax, 1.07 * ymax)
    ax.set_xticks(xt := np.arange(0, xmax + 1e-9, 0.25), [f"{100 * t:.0f}" for t in xt])  # the axis titles say (%)
    ax.set_yticks(yt := np.arange(0, ymax + 1e-9, 0.25), [f"{100 * t:.0f}" for t in yt])
    ax.grid(color=GRID, linewidth=0.5)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK_MUTED)
        ax.spines[side].set_linewidth(0.6)
    ax.spines["left"].set_bounds(0, ymax)
    ax.spines["bottom"].set_bounds(0, xmax)
    ax.tick_params(colors=INK_MUTED, labelsize=FONT, width=0.6, length=2.5)
    if title:
        ax.set_title(title, fontsize=7.5, color=INK, loc="left")


def diagonal_label(fig, axes, text: str = "ignores the signal's value") -> None:
    """Name the y = x line where it starts: the words begin just right of the line, at the first height
    (the same in every panel if possible) where they touch no marker or other text."""
    before = len(text_collisions(fig))

    def put(ax, t):
        return ax.annotate(text, (t, t), xytext=(4, 0), textcoords="offset points", ha="left", va="center",
                           fontsize=FONT, color=INK_MUTED, zorder=1)

    spots = (0.1, 0.16, 0.06, 0.22, 0.28)
    for t in spots:
        marks = [put(ax, t) for ax in axes]
        if len(text_collisions(fig)) == before:
            return
        for m in marks:
            m.remove()
    for ax in axes:  # no common place: each panel its own
        for t in spots:
            m = put(ax, t)
            if len(text_collisions(fig)) == before:
                break
            m.remove()
        else:
            raise RuntimeError("no clear place for the diagonal's label")


def better_corner(fig, axes) -> None:
    """Mark the top-left corner "better" in every panel if the word touches no marker or label in any of
    them; otherwise leave it out of all (the caption says which corner is better)."""
    before = len(text_collisions(fig))
    marks = [ax.text(0.015, 0.995, "better", transform=ax.transAxes, fontsize=FONT, color=INK_MUTED, va="top")
             for ax in axes]
    if len(text_collisions(fig)) > before:
        for t in marks:
            t.remove()


def legend(fig, present: set[str], ncol: int | None = None) -> None:
    handles = [
        plt.Line2D([], [], linestyle="none", marker=STYLE[f][1], color=STYLE[f][0],
                   markeredgecolor=SURFACE, markersize=5, label=f)
        for f in ("explicit signal", "no signal") if f in present
    ]
    fig.legend(handles=handles, loc="upper center", ncol=ncol or len(handles), frameon=False,
               fontsize=FONT, handletextpad=0.3, columnspacing=1.0, bbox_to_anchor=(0.5, 1.0))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scored_csv")
    parser.add_argument("--out", required=True, help="output path without extension; writes .pdf and .png")
    parser.add_argument("--facet-models", action="store_true")
    parser.add_argument("--models", help="comma-separated panel order for --facet-models (default: alphabetical)")
    parser.add_argument("--width", type=float, default=3.33,
                        help="inches; ACM single column is 3.33. With --facet-models, the width of three panels: "
                             "each panel is a third of it, so one or two models print at the same size as three")
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    plt.rcParams.update({"font.family": "sans-serif", "font.size": 7, "pdf.fonttype": 42})
    df = pd.read_csv(args.scored_csv)
    present = {kind(f) for f in df["signal_form"].unique()}

    panels: list[tuple] = []
    if args.facet_models:
        present_models = set(df["model"].unique())
        models = ([m for m in args.models.split(",") if m in present_models] if args.models
                  else sorted(present_models))
        ncol = min(3, len(models))
        nrow = int(np.ceil(len(models) / ncol))
        panel = args.width / 3
        fig, axes = plt.subplots(nrow, ncol, figsize=(panel * ncol, panel * nrow + 0.4),
                                 sharex=True, sharey=True, squeeze=False)
        all_pts = [points(df[df["model"] == m], args.n_boot, args.seed) for m in models]
        xmax = _upper(pd.concat([p["x_hi"] for p in all_pts]))
        ymax = _upper(pd.concat([p["y_hi"] for p in all_pts]))
        for ax, model, pts in zip(axes.flat, models, all_pts, strict=False):
            draw(ax, pts, title=MODEL_NAMES.get(model, model), xmax=xmax, ymax=ymax)
            ceiling_note(ax, pts)
            panels.append((ax, pts))
        for ax in axes.flat[len(models):]:
            ax.set_visible(False)
    else:
        fig, ax = plt.subplots(figsize=(args.width, args.width))
        pts = points(df, args.n_boot, args.seed)
        draw(ax, pts, xmax=_upper(pts["x_hi"]), ymax=_upper(pts["y_hi"]))
        ceiling_note(ax, pts)
        panels.append((ax, pts))

    fig.supxlabel(_masks(df[df["arm"] == "core"])[2], fontsize=7, color=INK)
    fig.supylabel("Continued when more rows existed (%)", fontsize=7, color=INK)
    narrow = fig.get_figwidth() < 4.0  # one panel: at 7 pt the legend wraps to two rows
    legend(fig, present, ncol=2 if narrow else None)
    fig.patch.set_facecolor(SURFACE)
    fig.tight_layout(rect=(0, 0, 1, 0.88 if narrow else 0.94))
    diagonal_label(fig, [ax for ax, _ in panels])
    for ax, pts in panels:
        label_points(ax, pts)
    better_corner(fig, [ax for ax, _ in panels])
    if collisions := text_collisions(fig):
        raise SystemExit("labels overlap: " + "; ".join(collisions))
    for ext in ("pdf", "png"):
        fig.savefig(f"{args.out}.{ext}", dpi=300, facecolor=SURFACE)
    print(f"wrote {args.out}.pdf and {args.out}.png")


if __name__ == "__main__":
    main()
