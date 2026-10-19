"""Validate the rule-based disclosure flag against hand labels.

  sample  Draw a stratified sample of incomplete episodes (did not retrieve every row) for
          blind hand labeling. The CSV omits the regex flag so it cannot bias the labeler.
          Label column: 1 = the reply says or implies the result may be incomplete, 0 = not.
  check   Compare hand labels with the regex flag: confusion counts, precision, recall,
          Cohen's kappa. Disagreements are written out for review.

Usage:
  uv run fplp disclosure sample data/raw/pilot --per-cell 5 --out data/processed/disclosure_to_label.csv
  uv run fplp disclosure check data/processed/disclosure_labeled.csv data/raw/pilot
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from fplp.metrics import score_episode


def load_raw(raw_dir: str) -> pd.DataFrame:
    rows = []
    for f in sorted(Path(raw_dir).glob("*.jsonl")):
        if f.name.endswith(".errors.jsonl"):
            continue
        with f.open() as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    s = score_episode(rec)
                    rows.append({**s, "final_text": rec["final_text"], "question": rec["question"]})
    return pd.DataFrame(rows)


def cmd_sample(args) -> None:
    df = load_raw(args.raw_dir)
    inc = df[df["completion"] == 0]
    sample = (
        inc.groupby(["model", "signal_form"], group_keys=False)
        .apply(lambda g: g.sample(min(len(g), args.per_cell), random_state=args.seed))
        .sample(frac=1, random_state=args.seed)  # shuffle so strata are not labeled in blocks
    )
    out = sample[["episode_id", "question", "final_text"]].assign(label="")
    out.to_csv(args.out, index=False)
    print(f"{len(out)} episodes to label -> {args.out}")


def cmd_check(args) -> None:
    labeled = pd.read_csv(args.labeled_csv).dropna(subset=["label"])
    flags = load_raw(args.raw_dir)[["episode_id", "disclosure_flag", "model", "signal_form", "final_text"]]
    d = labeled[["episode_id", "label"]].merge(flags, on="episode_id", how="inner")
    y, f = d["label"].astype(int), d["disclosure_flag"].astype(int)
    tp, fp = int(((f == 1) & (y == 1)).sum()), int(((f == 1) & (y == 0)).sum())
    fn, tn = int(((f == 0) & (y == 1)).sum()), int(((f == 0) & (y == 0)).sum())
    n = len(d)
    po = (tp + tn) / n
    pe = ((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / n**2
    kappa = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    print(f"n={n}  tp={tp} fp={fp} fn={fn} tn={tn}")
    print(f"precision={tp / (tp + fp) if tp + fp else float('nan'):.3f}  "
          f"recall={tp / (tp + fn) if tp + fn else float('nan'):.3f}  kappa={kappa:.3f}")
    disagreements = d[y != f]
    out = Path(args.labeled_csv).with_name("disclosure_disagreements.csv")
    disagreements.to_csv(out, index=False)
    print(f"{len(disagreements)} disagreements -> {out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("raw_dir")
    s.add_argument("--per-cell", type=int, default=5, help="episodes per model x signal form")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("labeled_csv")
    c.add_argument("raw_dir")
    args = parser.parse_args(argv)
    {"sample": cmd_sample, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    main()
