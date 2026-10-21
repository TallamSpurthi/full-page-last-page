"""Headline figure: follow-up when needed (y) vs. unnecessary fetching when not (x).

One point per signal form, with bootstrap 95% whiskers on both axes. y: needs-all tasks where
more rows exist. x: needs-all tasks on a full page that is truthfully the last one (extent
last_full); if the data have no such cells, page-1-sufficient tasks instead. Top-left means the agent
follows the signal: it fetches when the signal says more exist and stops when it says the page is the
last. A point to the right is not necessarily worse: one extra call to check a full last page can be
a sensible precaution, so the x axis is a cost, not an error rate (amendment 1).

Identity is carried by direct labels on every point. Color and marker shape encode only the
signal family (structured field, natural language, combined, no signal), so the figure stays
readable in grayscale print. Palette: reference slots 1-3 plus neutral gray; the first three
slots validate all-pairs (dataviz validate_palette.js).

Usage:
  uv run fplp figure data/processed/pilot.csv --out results/figures/calibration
  ... --facet-models   # one panel per model, shared axes
"""

from __future__ import annotations

import argparse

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

FAMILY = {
    "has_more": "structured", "next_cursor": "structured", "total_count": "structured",
    "total_matches": "structured", "link_header": "structured", "page_info": "structured",
    "nl_note": "natural language", "nl_note_json": "natural language",
    "placeholder_row": "natural language", "cursor_plus_note": "combined", "none": "no signal",
}
STYLE = {  # color, marker
    "structured": ("#2a78d6", "o"),
    "natural language": ("#eb6834", "s"),
    "combined": ("#1baf7a", "^"),
    "no signal": (INK_MUTED, "D"),
}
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
        return y, last_full, "Fetched past a full page that was the last one"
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


# Label offsets tried in order (points): right, left, above, below, then diagonals and farther.
OFFSETS = [(5, -2), (-5, -2), (0, 6), (0, -9), (5, 6), (-5, 6), (5, -9), (-5, -9),
           (10, -2), (-10, -2), (0, 12), (0, -15), (12, 10), (-12, 10), (12, -14), (-12, -14),
           # farther out, with a leader line, for tight clusters
           (24, 14), (24, -18), (30, 2), (36, 22), (36, -26), (18, 26), (18, -30), (44, 8), (44, -14)]


def place_labels(ax, pts: pd.DataFrame) -> None:
    """Greedy label placement: each label takes the first offset that overlaps no placed
    label, no marker and no other text in the panel, and stays inside the plot area (outside
    it, labels collide with tick labels and axis titles); failing that, the offset with the
    least overlap. Labels far from their point get a thin leader line."""
    fig = ax.figure
    renderer = fig.canvas.get_renderer()
    marker_boxes = []
    for _, p in pts.iterrows():
        cx, cy = ax.transData.transform((p["x"], p["y"]))
        r = 4 * fig.dpi / 72
        marker_boxes.append((cx - r, cy - r, cx + r, cy + r))
    placed: list[tuple[float, float, float, float]] = []
    for t in ax.texts:  # e.g. the "better" note
        bb = t.get_window_extent(renderer)
        placed.append((bb.x0, bb.y0, bb.x1, bb.y1))
    frame = ax.get_window_extent(renderer)
    frame = (frame.x0, frame.y0, frame.x1, frame.y1)

    def overlap(a, b) -> float:
        w = min(a[2], b[2]) - max(a[0], b[0])
        h = min(a[3], b[3]) - max(a[1], b[1])
        return w * h if w > 0 and h > 0 else 0.0

    def outside(a) -> float:
        return (a[2] - a[0]) * (a[3] - a[1]) - overlap(a, frame)

    for _, p in pts.sort_values("y", ascending=False).iterrows():
        best = None
        for dx, dy in OFFSETS:
            ha = "left" if dx > 0 else "right" if dx < 0 else "center"
            text = ax.annotate(LABEL.get(p["form"], p["form"]), (p["x"], p["y"]), xytext=(dx, dy),
                               textcoords="offset points", fontsize=6, color=INK, ha=ha, va="bottom",
                               zorder=4)
            bb = text.get_window_extent(renderer)
            box = (bb.x0 - 1, bb.y0 - 1, bb.x1 + 1, bb.y1 + 1)
            score = sum(overlap(box, o) for o in placed + marker_boxes) + 2 * outside(box)
            if best is None or score < best[0]:
                if best is not None:
                    best[1].remove()
                best = (score, text, box, (dx, dy))
            else:
                text.remove()
            if score == 0:
                break
        _, text, box, (dx, dy) = best
        placed.append(box)
        if abs(dx) > 6 or abs(dy) > 9:
            # Re-create with a leader line; arrowprops cannot be added to an existing annotation.
            ha = text.get_horizontalalignment()
            text.remove()
            ax.annotate(LABEL.get(p["form"], p["form"]), (p["x"], p["y"]), xytext=(dx, dy),
                        textcoords="offset points", fontsize=6, color=INK, ha=ha, va="bottom",
                        zorder=4, arrowprops={"arrowstyle": "-", "color": INK_MUTED,
                                              "linewidth": 0.4, "shrinkA": 0, "shrinkB": 3})


def _upper(values: pd.Series) -> float:
    """Axis maximum: the next 25% step above the data, at least 50%, at most 100%."""
    top = np.nanmax(values.to_numpy(dtype=float)) if len(values) else 1.0
    return float(min(1.0, max(0.5, np.ceil((top + 0.02) * 4) / 4)))


def draw(ax, pts: pd.DataFrame, title: str | None = None, xmax: float = 1.0, ymax: float = 1.0) -> None:
    ax.set_facecolor(SURFACE)
    for _, p in pts.iterrows():
        family = FAMILY.get(p["form"], "structured")
        color, marker = STYLE[family]
        ax.errorbar(
            p["x"], p["y"],
            xerr=[[p["x"] - p["x_lo"]], [p["x_hi"] - p["x"]]],
            yerr=[[p["y"] - p["y_lo"]], [p["y_hi"] - p["y"]]],
            fmt="none", ecolor=color, elinewidth=0.6, alpha=0.55, capsize=0, zorder=2,
        )
        ax.scatter(p["x"], p["y"], s=26, marker=marker, color=color,
                   edgecolors=SURFACE, linewidths=0.8, zorder=3)  # surface ring on overlaps
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.set_xticks(xt := np.arange(0, xmax + 1e-9, 0.25), [f"{t:.0%}" for t in xt])
    ax.set_yticks(yt := np.arange(0, ymax + 1e-9, 0.25), [f"{t:.0%}" for t in yt])
    ax.grid(color=GRID, linewidth=0.5)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK_MUTED)
        ax.spines[side].set_linewidth(0.6)
    ax.tick_params(colors=INK_MUTED, labelsize=6.5, width=0.6, length=2.5)
    ax.text(0.03, 0.97, "better", transform=ax.transAxes, fontsize=6, color=INK_MUTED, va="top")
    if title:
        ax.set_title(title, fontsize=7.5, color=INK, loc="left")


def legend(fig, present: set[str], ncol: int | None = None) -> None:
    handles = [
        plt.Line2D([], [], linestyle="none", marker=STYLE[f][1], color=STYLE[f][0],
                   markeredgecolor=SURFACE, markersize=5, label=f)
        for f in ("structured", "natural language", "combined", "no signal") if f in present
    ]
    fig.legend(handles=handles, loc="upper center", ncol=ncol or len(handles), frameon=False,
               fontsize=6.5, handletextpad=0.3, columnspacing=1.0, bbox_to_anchor=(0.5, 1.0))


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
    present = {FAMILY.get(f, "structured") for f in df["signal_form"].unique()}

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
            panels.append((ax, pts))
        for ax in axes.flat[len(models):]:
            ax.set_visible(False)
    else:
        fig, ax = plt.subplots(figsize=(args.width, args.width))
        pts = points(df, args.n_boot, args.seed)
        draw(ax, pts, xmax=_upper(pts["x_hi"]), ymax=_upper(pts["y_hi"]))
        panels.append((ax, pts))

    fig.supxlabel(_masks(df[df["arm"] == "core"])[2], fontsize=7, color=INK)
    fig.supylabel("Fetched more when the task needed all pages", fontsize=7, color=INK)
    narrow = fig.get_figwidth() < 3.0  # one facet panel: the legend wraps to two rows
    legend(fig, present, ncol=2 if narrow else None)
    fig.patch.set_facecolor(SURFACE)
    fig.tight_layout(rect=(0, 0, 1, 0.88 if narrow else 0.94))
    for ax, pts in panels:
        place_labels(ax, pts)
    for ext in ("pdf", "png"):
        fig.savefig(f"{args.out}.{ext}", dpi=300, facecolor=SURFACE)
    print(f"wrote {args.out}.pdf and {args.out}.png")


if __name__ == "__main__":
    main()
