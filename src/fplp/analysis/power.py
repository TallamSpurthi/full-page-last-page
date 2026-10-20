"""Power of pre-registered tests by items per cell, from simulated data with assumed true rates.

  --test go   the pilot rule (`fplp go-no-go`): share of simulated pilots that GO; with every form at
              the baseline rate, the same share is the false-GO rate.
  --test h1a  H1a in one model: every explicit form beats no signal when the fetch is needed
              (McNemar, Holm across forms), as in `fplp hypotheses`.

Simulated designs: forms x (needs-all with more rows, page-1-sufficient, full last page), one
replicate, item difficulty shared across forms. Assumed rates are inputs, not findings; vary them to
see how sensitive the plan is.

Usage:
  uv run fplp power --rates "none=0.2,has_more=0.35,next_cursor=0.35,nl_note_json=0.35"
  uv run fplp power --test h1a --models 1 --items 100 \
      --forms none,has_more,next_cursor,total_count,nl_note_json,cursor_plus_note
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from fplp.analysis.common import analysis_sample, holm, paired
from fplp.analysis.go_no_go import preregistered_decision
from fplp.analysis.simulate import parse_rates, simulate


def h1a_supported(df: pd.DataFrame, seed: int) -> list[bool]:
    """Per model: every explicit form minus no signal, fetch when needed, Holm-significant and positive."""
    rng = np.random.default_rng(seed)
    d = analysis_sample(df)
    out = []
    for _, g in d.groupby("model"):
        need = g[(g["extent"] == "more_full") & (g["task_need"] == "needs_all")]
        forms = [f for f in sorted(need["signal_form"].unique()) if f != "none"]
        tests = [paired(need[need.signal_form == f], need[need.signal_form == "none"], "follow_up", rng) for f in forms]
        sig = holm([t["p"] for t in tests])
        out.append(all(s and t["diff"] > 0 for t, s in zip(tests, sig, strict=True)))
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", choices=["go", "h1a"], default="go")
    parser.add_argument("--forms", default="none,has_more,next_cursor,nl_note_json")
    parser.add_argument("--models", type=int, default=2)
    parser.add_argument("--rates", default="none=0.2,has_more=0.35,next_cursor=0.35,nl_note_json=0.35")
    parser.add_argument("--items", default="30,50,100")
    parser.add_argument("--item-sd", type=float, default=1.0)
    parser.add_argument("--sims", type=int, default=200)
    parser.add_argument("--n-boot", type=int, default=200)
    args = parser.parse_args(argv)

    rates = parse_rates(args.rates)
    forms = args.forms.split(",")
    models = [f"m{i}" for i in range(args.models)]
    rows = []
    for n in map(int, args.items.split(",")):
        hits = []
        for s in range(args.sims):
            df = simulate(forms, models, n, rates, item_sd=args.item_sd, seed=s)
            hits += [preregistered_decision(df, n_boot=args.n_boot, seed=s)["go"]] if args.test == "go" \
                else h1a_supported(df, s)
        rows.append({"items_per_cell": n, f"power_{args.test}": float(np.mean(hits))})
        print(rows[-1])
    print()
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
