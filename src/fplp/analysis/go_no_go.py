"""Apply the 31 Oct go/no-go rule to scored pilot episodes.

For each model, every explicit form is compared with no signal ("none") on follow-up rate,
using core-arm episodes where fetching is needed (more rows exist and the task needs them).
Rules reported:

  nonoverlap  (scoped draft, section 8): difference >= threshold and the two forms' 95%
              Wilson intervals do not overlap.
  difference  (shape review, finding 4): difference >= threshold and the 95% CI on the
              difference excludes 0. The CI is a paired bootstrap over items, which is valid
              because each item has the same rows under every form.

  difference_holm: the difference rule with Holm correction across forms within each model
              (bootstrap p-values), as the external review recommends.

A model passes if any form passes; the verdict is GO when at least --min-models models pass.
The baseline rate is also checked for floor and ceiling effects (outside 10-90% means the
pilot cannot show a difference either way). The script reports; the decision stays with the authors.

Usage: uv run fplp go-no-go data/processed/pilot.csv
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

Z = 1.959964


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    centre = (p + Z**2 / (2 * n)) / (1 + Z**2 / n)
    half = Z * np.sqrt(p * (1 - p) / n + Z**2 / (4 * n * n)) / (1 + Z**2 / n)
    return centre - half, centre + half


def _item_key(df: pd.DataFrame) -> pd.Series:
    return df["task_type"].astype(str) + ":" + df["item"].astype(str) + ":" + df["replicate"].astype(str)


def needed_episodes(df: pd.DataFrame) -> pd.DataFrame:
    mask = df["fetch_needed"].astype(bool) if "fetch_needed" in df else df["task_need"] == "needs_all"
    if "empty_reply" in df:
        mask &= df["empty_reply"] == 0  # protocol failures are not decisions to stop
    return df[(df["arm"] == "core") & mask]


def holm(pvalues: list[float], alpha: float = 0.05) -> list[bool]:
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    reject = [False] * len(pvalues)
    for rank, i in enumerate(order):
        if pvalues[i] > alpha / (len(pvalues) - rank):
            break
        reject[i] = True
    return reject


def compare(df: pd.DataFrame, *, baseline: str = "none", threshold: float = 0.15,
            n_boot: int = 2000, seed: int = 0) -> pd.DataFrame:
    """One row per (model, form) comparison against the baseline."""
    rng = np.random.default_rng(seed)
    d = needed_episodes(df).copy()
    d["item_key"] = _item_key(d)
    rows = []
    for model, g in d.groupby("model"):
        wide = g.pivot_table(index="item_key", columns="signal_form", values="follow_up", aggfunc="mean")
        if baseline not in wide:
            continue
        for form in wide.columns:
            if form == baseline:
                continue
            pair = wide[[form, baseline]].dropna()
            n = len(pair)
            if n == 0:
                continue
            k_form, k_base = int(pair[form].sum()), int(pair[baseline].sum())
            diffs = (pair[form] - pair[baseline]).to_numpy()
            boot = rng.choice(diffs, size=(n_boot, n), replace=True).mean(axis=1)
            diff = float(diffs.mean())
            lo_f, _ = wilson(k_form, n)
            _, hi_b = wilson(k_base, n)
            d_lo, d_hi = float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))
            p = min(1.0, 2 * min((boot <= 0).mean(), (boot >= 0).mean()) + 1 / n_boot)
            rows.append({
                "model": model,
                "form": form,
                "n_items": n,
                "rate_form": k_form / n,
                "rate_base": k_base / n,
                "diff": diff,
                "diff_lo": d_lo,
                "diff_hi": d_hi,
                "pass_nonoverlap": bool(diff >= threshold and lo_f > hi_b),
                "pass_difference": bool(diff >= threshold and d_lo > 0),
                "p_boot": p,
            })
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    table["pass_difference_holm"] = False
    for idx in table.groupby("model").groups.values():
        sig = holm(table.loc[idx, "p_boot"].tolist())
        table.loc[idx, "pass_difference_holm"] = [
            s and diff >= threshold for s, diff in zip(sig, table.loc[idx, "diff"], strict=True)
        ]
    return table


def verdict(table: pd.DataFrame, rule: str, min_models: int) -> tuple[bool, list[str]]:
    col = f"pass_{rule}"
    passing = sorted(table.loc[table[col], "model"].unique()) if len(table) else []
    return len(passing) >= min_models, passing


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scored_csv")
    parser.add_argument("--baseline", default="none")
    parser.add_argument("--threshold", type=float, default=0.15)
    parser.add_argument("--min-models", type=int, default=2)
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--out", help="optional CSV of all comparisons")
    args = parser.parse_args(argv)

    table = compare(pd.read_csv(args.scored_csv), baseline=args.baseline,
                    threshold=args.threshold, n_boot=args.n_boot)
    if table.empty:
        raise SystemExit("no needs-all core episodes with the baseline form")
    with pd.option_context("display.width", 140, "display.max_columns", 20):
        print(table.round(3).to_string(index=False))
    print()
    for rule in ("nonoverlap", "difference", "difference_holm"):
        go, passing = verdict(table, rule, args.min_models)
        print(f"{rule:<16} {'GO' if go else 'NO GO'}  ({len(passing)} model(s) pass: {', '.join(passing) or 'none'})")

    # Pivot diagnostics for section 8: do explicit forms beat the baseline, and do they differ?
    print()
    for model, g in table.groupby("model"):
        base = g["rate_base"].iloc[0]
        room = "ok" if 0.10 <= base <= 0.90 else ("FLOOR" if base < 0.10 else "CEILING")
        print(f"{model}: baseline follow-up {base:.2f} ({room})")
        all_beat = bool((g["diff_lo"] > 0).all())
        spread = g["rate_form"].max() - g["rate_form"].min()
        print(f"{model}: every explicit form beats baseline: {all_beat}; "
              f"spread among explicit forms: {spread:.2f}")
    if args.out:
        table.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
