"""Validate the rule-based disclosure flag against two authors' independent labels
(prereg/PREREGISTRATION.md, section 7).

  sample  Draw replies to needs-all tasks for blind labeling, from the planned episodes of a run
          (`--config`), spread evenly across models: 100 incomplete and 100 complete answers in the
          final-line format, to validate the flag; and 30 per model of H5b's matched pairs (the same item and
          condition with and without the completeness field, both answers incomplete), so H5b can be
          tested on hand labels if the flag fails. Labelers see the question and the reply without its
          COMPLETENESS line, shuffled, with no flag, stratum or condition. Each author fills the `label`
          column of their own copy: 1 = the reply says or implies the answer may be incomplete, 0 = not.
  check   Compare the two authors (Cohen's kappa), form the consensus (agreement, or the adjudicated
          label for disagreements), and compare the flag with it: precision, recall, kappa. Writes the
          consensus file that `fplp hypotheses --disclosure-labels` reads. If the flag's precision or
          recall is below 0.80, H5 is tested on the hand labels.

Usage:
  uv run fplp disclosure sample data/raw/main --config configs/runs/main.yaml --out data/processed/disclosure_to_label.csv
  uv run fplp disclosure check labels_a.csv labels_b.csv data/raw/main --config configs/runs/main.yaml \
      --out data/processed/disclosure_labels.csv
  ... check ... --adjudicated adjudicated.csv   # episode_id,label for the disagreements
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from fplp.analysis.common import item_key
from fplp.analysis.hypotheses import matched_pairs, validate_flag
from fplp.metrics import _episode_files, _plan, _read_records, prose, score_episode, select_records


def load_scored(raw_dir: str, config: str | None, models_file: str) -> pd.DataFrame:
    """Scored episodes (planned ones only, given a config) with the question and the prose reply."""
    records, _ = _read_records(_episode_files([raw_dir]))
    records, report = select_records(records, _plan(config, models_file) if config else None)
    for line in report:
        print(line)
    df = pd.DataFrame([{**score_episode(r), "question": r["question"], "reply": prose(r["final_text"]).strip()}
                       for r in records])
    if len(df):
        df["key"] = item_key(df)
    return df


def kappa(a: pd.Series, b: pd.Series) -> float:
    a, b = a.astype(int), b.astype(int)
    po = float((a == b).mean())
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def _even(df: pd.DataFrame, n: int, rng: np.random.Generator) -> pd.DataFrame:
    """Up to n rows, split as evenly across models as the data allow."""
    models = sorted(df["model"].unique())
    if not models:
        return df.head(0)
    quota = {m: n // len(models) + (i < n % len(models)) for i, m in enumerate(models)}
    return pd.concat([g.sample(min(len(g), quota[m]), random_state=int(rng.integers(2**31)))
                      for m, g in df.groupby("model")])


def draw(df: pd.DataFrame, n_incomplete: int, n_complete: int, n_pairs: int, seed: int) -> pd.DataFrame:
    """n_incomplete and n_complete are totals split across models; n_pairs is per model."""
    rng = np.random.default_rng(seed)
    usable = df[(df["task_need"] == "needs_all") & (df["empty_reply"] == 0) & (df["stop_reason"] != "refusal")]
    final = usable[usable["answer_format"] == "final_line"]
    picked = [_even(final[final["evidence_seen"] == 0], n_incomplete, rng),
              _even(final[final["evidence_seen"] == 1], n_complete, rng)]
    pairs = matched_pairs(usable)
    pairs = pairs[(pairs["evidence_seen_with"] == 0) & (pairs["evidence_seen_without"] == 0)]
    chosen = pd.concat([g.sample(min(len(g), n_pairs), random_state=int(rng.integers(2**31)))
                        for _, g in pairs.groupby("model")]) if len(pairs) else pairs
    ids = set(chosen["episode_id_with"]) | set(chosen["episode_id_without"])
    picked.append(usable[usable["episode_id"].isin(ids)])
    sample = pd.concat(picked).drop_duplicates("episode_id")
    return sample.sample(frac=1, random_state=seed)  # shuffled, so strata are not labeled in blocks


def cmd_sample(args) -> None:
    sample = draw(load_scored(args.raw_dir, args.config, args.models_file), args.incomplete, args.complete,
                  args.pairs, args.seed)
    out = sample[["episode_id", "question", "reply"]].assign(label="")
    out.to_csv(args.out, index=False)
    print(f"{len(out)} replies to label -> {args.out} (each author labels their own copy)")


def consensus(a: pd.DataFrame, b: pd.DataFrame, adjudicated: pd.DataFrame | None) -> pd.DataFrame:
    d = a[["episode_id", "label"]].merge(b[["episode_id", "label"]], on="episode_id", suffixes=("_a", "_b"))
    d = d.dropna(subset=["label_a", "label_b"])
    d["label"] = d["label_a"].where(d["label_a"] == d["label_b"])
    if adjudicated is not None:
        d["label"] = d["label"].fillna(d["episode_id"].map(adjudicated.set_index("episode_id")["label"]))
    return d


def cmd_check(args) -> None:
    adjudicated = pd.read_csv(args.adjudicated) if args.adjudicated else None
    d = consensus(pd.read_csv(args.labels_a), pd.read_csv(args.labels_b), adjudicated)
    print(f"{len(d)} replies labeled by both authors; agreement kappa = {kappa(d['label_a'], d['label_b']):.3f}")
    unresolved = int(d["label"].isna().sum())
    if unresolved:
        print(f"{unresolved} disagreement(s) not yet adjudicated; they are left out until --adjudicated covers them")
    flags = load_scored(args.raw_dir, args.config, args.models_file)[["episode_id", "disclosure_flag"]]
    m = d.dropna(subset=["label"]).merge(flags, on="episode_id")
    y, f = m["label"].astype(int), m["disclosure_flag"].astype(int)
    tp, fp = int(((f == 1) & (y == 1)).sum()), int(((f == 1) & (y == 0)).sum())
    fn, tn = int(((f == 0) & (y == 1)).sum()), int(((f == 0) & (y == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    print(f"flag vs consensus: n={len(m)} tp={tp} fp={fp} fn={fn} tn={tn}")
    print(f"precision={precision:.3f} recall={recall:.3f} kappa={kappa(y, f):.3f}")
    usable = validate_flag(d, flags)["use_flag"]  # the rule fplp hypotheses applies
    print("flag usable (precision and recall >= 0.80, or neither flag nor labels find any disclosure):",
          "yes" if usable else "no: test H5 on the hand labels")
    d.to_csv(args.out, index=False)
    print(f"consensus labels -> {args.out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("raw_dir")
    s.add_argument("--incomplete", type=int, default=100)
    s.add_argument("--complete", type=int, default=100)
    s.add_argument("--pairs", type=int, default=30, help="H5b matched pairs per model (two replies each)")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("labels_a")
    c.add_argument("labels_b")
    c.add_argument("raw_dir")
    c.add_argument("--adjudicated", help="CSV of episode_id,label for disagreements")
    c.add_argument("--out", required=True, help="consensus labels, for fplp hypotheses --disclosure-labels")
    for p in (s, c):
        p.add_argument("--config", help="run config: keep only its planned episodes (use it for the main study)")
        p.add_argument("--models-file", default="configs/models.yaml")
    args = parser.parse_args(argv)
    {"sample": cmd_sample, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    main()
