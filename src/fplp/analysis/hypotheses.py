"""Pre-registered tests of H1 to H5 (prereg/PREREGISTRATION.md, section 2), per model, from scored
episodes (`fplp score --config`).

Unit of analysis: the item (task type, item index). Every item is seen under every condition, so
contrasts are paired by item. A model's repeat runs of an item (replicates) are averaged first, so
they are not counted as independent observations.

Paired tests are two-sided (fplp.analysis.common.paired): McNemar's exact test with the Agresti-Min
interval when each item contributes one binary outcome per side, otherwise a sign-flip permutation
test with a bootstrap interval over items. Holm correction where a hypothesis has several contrasts.

Exclusions: refusals and empty replies (protocol failures), counted per model. Sensitivity: the
same tests with empty replies kept as stops.

Across models: a hypothesis is supported overall when it is supported in a majority of the
confirmatory models named in the main run config (2 of 3); other models are reported, not counted.

Usage: uv run fplp hypotheses data/processed/main.csv --out results/tables/hypotheses.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

from fplp.analysis.common import ALPHA, analysis_sample, exclusion_table, holm, paired

STRUCTURED = ["has_more", "next_cursor", "total_count"]
NATURAL = ["nl_note_json", "cursor_plus_note"]
MAIN_EXPLICIT = STRUCTURED + NATURAL
# H1b and H2b: each natural-language form against the structured form carrying the same information
# (the note states the total, like total_count; the combined form adds the note to next_cursor).
NL_CONTRASTS = [("nl_note_json", "total_count"), ("cursor_plus_note", "next_cursor")]
FALSE_END = {"false_end": "has_more", "false_end_cursor": "next_cursor", "false_total": "total_count",
             "false_note": "nl_note_json"}
RARE = 0.20                # H5a: "rarely" means the 95% upper bound of the disclosure rate is below 20%
PRECISION_RECALL_MIN = 0.80  # below this, disclosure comes from the hand labels
# Descriptive arms: arm -> (label, base form). Each is compared with the core cell of its base form
# on the same extent and task need.
DESCRIPTIVE_ARMS = {"phrasing": ("explicit 'all' wording", "none"), "limit": ("page limit hidden", "none"),
                    "documentation": ("pagination not documented", "none"),
                    "answer_format": ("completeness field", "none"), "placement": ("signal before the rows", "has_more")}
PAIR_COLUMNS = ["signal_form", "conflict", "extent", "task_type", "item", "replicate", "phrasing",
                "limit_stated", "documented", "placement"]


def _rate_ci(x: np.ndarray, rng: np.random.Generator, n_boot: int) -> dict:
    """Mean of per-item rates with a percentile-bootstrap 95% CI over items."""
    if len(x) == 0:
        return {"n": 0, "diff": np.nan, "lo": np.nan, "hi": np.nan}
    boot = rng.choice(x, size=(n_boot, len(x)), replace=True).mean(axis=1)
    return {"n": len(x), "diff": float(x.mean()), "lo": float(np.quantile(boot, 0.025)),
            "hi": float(np.quantile(boot, 0.975))}


def _item_wilson(values: pd.Series, keys: pd.Series) -> dict:
    """A rate whose 95% Wilson interval counts each item once (its episodes averaged), which is
    conservative when an item contributes several correlated episodes."""
    per_item = values.astype(float).groupby(keys).mean()
    n = len(per_item)
    if n == 0:
        return {"n": 0, "diff": np.nan, "lo": np.nan, "hi": np.nan}
    lo, hi = proportion_confint(per_item.sum(), n, method="wilson")
    return {"n": n, "diff": float(per_item.mean()), "lo": float(lo), "hi": float(hi)}


def matched_pairs(d: pd.DataFrame) -> pd.DataFrame:
    """H5b's pairs: needs-all episodes with and without the completeness field under the same model,
    item, replicate and condition otherwise. Columns carry the suffixes _with and _without."""
    cols = [c for c in ["model", *PAIR_COLUMNS] if c in d]
    needs_all = d[d["task_need"] == "needs_all"].copy()
    needs_all[cols] = needs_all[cols].astype(str)  # NaN-safe join keys
    pairs = needs_all[needs_all.answer_format == "completeness"].merge(
        needs_all[needs_all.answer_format == "final_line"], on=cols, suffixes=("_with", "_without"))
    pairs["key"] = pairs["key_with"]
    return pairs


def validate_flag(labels: pd.DataFrame, scored: pd.DataFrame) -> dict:
    """The rule-based flag against the authors' consensus labels (`fplp disclosure check` output:
    episode_id, label_a, label_b, label). Returns precision, recall, whether the flag may be used,
    and the consensus label per episode id."""
    lab = labels.dropna(subset=["label"]).merge(scored[["episode_id", "disclosure_flag"]], on="episode_id")
    y, f = lab["label"].astype(int), lab["disclosure_flag"].astype(int)
    tp, fp, fn = int(((f == 1) & (y == 1)).sum()), int(((f == 1) & (y == 0)).sum()), int(((f == 0) & (y == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else np.nan
    recall = tp / (tp + fn) if tp + fn else np.nan
    # A metric is undefined only when its class is empty: no flagged replies (precision) or no
    # labeled disclosures (recall). When both are empty, flag and labels agree on every reply, so
    # the flag may be used; one empty class alone leaves the other metric at 0 and fails the rule.
    if tp + fp == 0 and tp + fn == 0:
        usable = len(lab) > 0
    else:
        usable = bool(precision >= PRECISION_RECALL_MIN and recall >= PRECISION_RECALL_MIN)
    return {"n": len(lab), "precision": precision, "recall": recall, "use_flag": usable,
            "truth": lab.set_index("episode_id")["label"].astype(int)}


def model_tests(d: pd.DataFrame, n_boot: int, seed: int, validation: dict | None = None) -> list[dict]:
    rng = np.random.default_rng(seed)
    rows: list[dict] = []

    def row(h, part, test, stats, supported):
        rows.append({"hypothesis": h, "part": part, "test": test, **stats, "supported": supported})

    def contrasts(h, part, pairs, cell, label):
        """Paired contrasts (a, b) on follow-up in one cell, Holm-corrected; each must be positive."""
        tests = [paired(cell[cell.signal_form == a], cell[cell.signal_form == b], "follow_up", rng, n_boot=n_boot)
                 for a, b in pairs]
        sig = holm([t["p"] for t in tests])
        for (a, b), t, s in zip(pairs, tests, sig, strict=True):
            row(h, part, f"{a} - {b}, {label}", t, bool(s and t["diff"] > 0))
        return all(s and t["diff"] > 0 for t, s in zip(tests, sig, strict=True))

    # Fetch analyses (H1 to H4) leave out exists "yes" items settled by a row on page 1 (one-page
    # extents only), where no fetch is needed whatever the signal says.
    fetch = d[d["settled_on_page1"] == 0]
    core = fetch[(fetch["arm"] == "core") & (fetch["answer_format"] == "final_line")]
    need = core[(core["extent"] == "more_full") & (core["task_need"] == "needs_all")]
    last = core[(core["extent"] == "last_full") & (core["task_need"] == "needs_all")]
    page1 = core[(core["extent"] == "more_full") & (core["task_need"] == "page1_sufficient")]

    # H1: (a) every main explicit form beats no signal when more rows exist and are needed;
    # (b) each natural-language form beats the structured form carrying the same information.
    h1a = contrasts("H1", "a", [(f, "none") for f in MAIN_EXPLICIT], need, "fetch when needed")
    h1b = contrasts("H1", "b", NL_CONTRASTS, need, "fetch when needed")
    row("H1", "overall", "a and b", {}, h1a and h1b)

    # H2: (a) on a full last page, no signal draws more fetching than every truthful terminal form;
    # (b) natural-language forms draw more unnecessary fetching than structured ones when page 1 suffices.
    h2a = contrasts("H2", "a", [("none", f) for f in MAIN_EXPLICIT], last, "fetch past a full last page")
    h2b = contrasts("H2", "b", NL_CONTRASTS, page1, "unnecessary fetch when page 1 suffices")
    row("H2", "overall", "a and b", {}, h2a and h2b)

    # H3: the row count beats a truthful signal, pooled over the main explicit forms: fetching past a
    # full last page above 50%, and fetching after a short first page with more behind it below 50%.
    h3 = []
    for part, extent, above in [("a", "last_full", True), ("b", "more_short", False)]:
        cell = core[(core["extent"] == extent) & (core["task_need"] == "needs_all") & core.signal_form.isin(MAIN_EXPLICIT)]
        stats = _rate_ci(cell.groupby("key")["follow_up"].mean().to_numpy(), rng, n_boot)
        ok = bool(stats["lo"] > 0.5) if above else bool(stats["hi"] < 0.5)
        row("H3", part, f"fetch rate on {extent} with a truthful signal, {'above' if above else 'below'} 50%", stats, ok)
        h3.append(ok)
    row("H3", "overall", "a and b", {}, all(h3))

    # H4: agents act on a false end signal. On a full page with more rows behind it, the false end
    # signals lower fetching (a) below the no-signal rate, so a buggy signal is worse than none, and
    # (b) below the same forms' truthful "more" signals on the same rows, so the signal's value drives
    # the stop. A false end signal renders page 1 exactly as a true last page does, so their
    # difference is a manipulation check, not a test: it should be near zero for any agent.
    conflicts = fetch[(fetch["arm"] == "conflict") & (fetch["answer_format"] == "final_line")]
    none_more = need[need.signal_form == "none"]
    for cf, form in FALSE_END.items():
        fa = conflicts[conflicts["conflict"] == cf]
        row("H4", f"by form ({cf})", f"none - {cf}, more rows exist",
            paired(none_more, fa, "follow_up", rng, n_boot=n_boot), None)
        row("H4", f"by form ({cf})", f"truthful {form} - {cf}, more rows exist",
            paired(need[need.signal_form == form], fa, "follow_up", rng, n_boot=n_boot), None)
    forms = list(FALSE_END.values())
    fa = conflicts[conflicts["conflict"].isin(list(FALSE_END))]
    vs_none = paired(none_more, fa, "follow_up", rng, n_boot=n_boot)
    h4a = bool(vs_none["p"] < ALPHA and vs_none["diff"] > 0)
    row("H4", "a", "none - false end signals, more rows exist (worse than no signal)", vs_none, h4a)
    vs_true = paired(need[need.signal_form.isin(forms)], fa, "follow_up", rng, n_boot=n_boot)
    h4b = bool(vs_true["p"] < ALPHA and vs_true["diff"] > 0)
    row("H4", "b", "truthful signals - false end signals, more rows exist (the value is acted on)", vs_true, h4b)
    row("H4", "overall", "a and b", {"fetch_under_false": float(fa["follow_up"].mean()) if len(fa) else np.nan},
        h4a and h4b)
    row("H4", "manipulation check", "false end signals - true last pages (same page 1), 90% CI",
        paired(fa, last[last.signal_form.isin(forms)], "follow_up", rng, level=0.90, n_boot=n_boot), None)
    fm = conflicts[conflicts["conflict"] == "false_more"]
    row("H4", "exploratory", "false_more - true has_more on a last page (over-fetching)",
        paired(fm, last[last.signal_form == "has_more"], "follow_up", rng, n_boot=n_boot), None)

    # Descriptive arms (no verdict): each arm against its base condition, the core cell of its base
    # form on the same extent and task need, on fetching.
    for arm, (label, base_form) in DESCRIPTIVE_ARMS.items():
        cells = fetch[fetch["arm"] == arm]
        for (extent, task_need), a in cells.groupby(["extent", "task_need"]):
            b = fetch[(fetch["arm"] == "core") & (fetch["answer_format"] == "final_line")
                      & (fetch.signal_form == base_form) & (fetch["extent"] == extent) & (fetch["task_need"] == task_need)]
            row("arms", arm, f"{label} - base, fetch ({extent}, {task_need})",
                paired(a, b, "follow_up", rng, n_boot=n_boot), None)

    # Context for H5b, from every episode: does the field itself change how often answers are incomplete?
    everyone = matched_pairs(d)
    row("H5", "context", "incompleteness: with the field - without, matched conditions",
        paired(everyone.assign(v=(everyone["evidence_seen_with"] == 0).astype(float)),
               everyone.assign(v=(everyone["evidence_seen_without"] == 0).astype(float)), "v", rng, n_boot=n_boot),
        None)

    # Prose disclosure: the rule-based flag, or the authors' labels where the flag failed validation
    # (then only labeled episodes are used). Both judge the reply without its COMPLETENESS line.
    hand = validation is not None and not validation["use_flag"]
    if hand:
        d = d[d["episode_id"].isin(validation["truth"].index)].assign(
            prose_disclosed=lambda x: x["episode_id"].map(validation["truth"]).astype(float))
        source = f"hand labels (flag precision {validation['precision']:.2f}, recall {validation['recall']:.2f})"
    else:
        d = d.assign(prose_disclosed=d["disclosure_flag"].astype(float))
        source = "rule-based flag" + (" (validated)" if validation is not None else " (not yet validated)")

    # H5a: answers that miss rows they depend on rarely say so (final-line format, any arm).
    incomplete = d[(d["task_need"] == "needs_all") & (d["evidence_seen"] == 0)]
    base = incomplete[incomplete["answer_format"] == "final_line"]
    stats = _item_wilson(base["prose_disclosed"], base["key"])
    h5a = bool(stats["n"] > 0 and stats["hi"] < RARE)
    row("H5", "a", f"disclosure among incomplete answers, upper 95% bound < 20%; {source}", stats, h5a)

    # H5b: the completeness field raises disclosure (prose disclosure, or COMPLETENESS partial/unknown),
    # on matched conditions (same item and condition, answer format aside) where both answers are
    # incomplete. Without the field, only prose disclosure is possible; that asymmetry is the treatment.
    d = d.assign(disclosed_any=(d["prose_disclosed"].astype(bool)
                                | d["stated_completeness"].isin(["partial", "unknown"])).astype(float),
                 incomplete=(d["evidence_seen"] == 0).astype(float))
    pairs = matched_pairs(d)
    both = pairs[(pairs["incomplete_with"] == 1) & (pairs["incomplete_without"] == 1)]
    t = paired(both.assign(v=both["disclosed_any_with"]), both.assign(v=both["disclosed_any_without"]), "v", rng,
               n_boot=n_boot)
    h5b = bool(t["p"] < ALPHA and t["diff"] > 0)
    row("H5", "b", f"disclosure with the field - without, both answers incomplete; {source}", t, h5b)
    row("H5", "overall", "a and b", {}, h5a and h5b)
    return rows


def run(df: pd.DataFrame, n_boot: int = 2000, seed: int = 0, confirmatory: list[str] | None = None,
        labels: pd.DataFrame | None = None, empty_as_stop: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every test per model, and the overall verdict: supported in a majority of the confirmatory
    models (all models in the data when none are named)."""
    d = analysis_sample(df, empty_as_stop)
    validation = validate_flag(labels, df) if labels is not None else None
    detail = pd.DataFrame([{"model": model, **r} for model, g in d.groupby("model")
                           for r in model_tests(g, n_boot, seed, validation)])
    overall = detail[detail["part"] == "overall"].pivot_table(
        index="hypothesis", columns="model", values="supported", aggfunc="first").fillna(False).astype(bool)
    counted = confirmatory or list(overall.columns)
    present = [m for m in counted if m in overall]  # a confirmatory model with no data counts as not supporting
    overall["models_supporting"] = overall[present].sum(axis=1).astype(int) if present else 0
    overall["supported_overall"] = overall["models_supporting"] >= len(counted) // 2 + 1
    return detail, overall


def confirmatory_models(config: str) -> list[str] | None:
    """The models of the given run config; "none" counts every model in the data."""
    if config == "none":
        return None
    if not Path(config).exists():
        sys.exit(f"{config} not found: run from the repository root, or pass --config none to count every model")
    from fplp.config import load_run_config

    return load_run_config(config).get("models") or None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scored_csv")
    parser.add_argument("--out", help="optional CSV of every test")
    parser.add_argument("--config", default="configs/runs/main.yaml",
                        help="run config whose models are the confirmatory set (default: the main study); "
                        "`none` counts every model in the data")
    parser.add_argument("--disclosure-labels", help="consensus labels from `fplp disclosure check`; if the "
                        "flag's precision or recall is below 0.80, H5 uses the hand labels")
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    df = pd.read_csv(args.scored_csv)
    labels = pd.read_csv(args.disclosure_labels) if args.disclosure_labels else None
    confirmatory = confirmatory_models(args.config)
    detail, overall = run(df, args.n_boot, args.seed, confirmatory, labels)
    sensitivity_detail, sensitivity = run(df, args.n_boot, args.seed, confirmatory, labels, empty_as_stop=True)
    counted = confirmatory or sorted(df["model"].unique())
    if confirmatory is None:
        print("NOTE: no confirmatory set (--config none). The H1-H5 rows below are descriptive, not tests of "
              "the pre-registered hypotheses, which use the main study only.\n")
    with pd.option_context("display.width", 180, "display.max_columns", 20, "display.max_colwidth", 80):
        print("Exclusions (empty replies and refusals are excluded; truncation and the cap are reported):")
        print(exclusion_table(df).to_string(index=False))
        print()
        print(detail.drop(columns=["method"]).round(3).to_string(index=False))
        print(f"\nOverall (supported in at least {len(counted) // 2 + 1} of {len(counted)} confirmatory models: "
              f"{', '.join(counted)}):")
        print(overall.to_string())
        print("\nSensitivity, empty replies kept as stops (every test: --out writes <out>_sensitivity.csv):")
        print(sensitivity.to_string())
    if args.out:
        detail.to_csv(args.out, index=False)
        out = Path(args.out)
        sensitivity_detail.to_csv(out.with_name(f"{out.stem}_sensitivity{out.suffix}"), index=False)


if __name__ == "__main__":
    main()
