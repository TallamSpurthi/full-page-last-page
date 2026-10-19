"""Power of the go/no-go rules by items per cell, from simulated pilots.

Each simulated pilot uses the pilot design (forms, both needs, N models) with assumed true
rates, then applies both rules from go_no_go.py. Power is the share of simulations that GO.
Assumed rates are inputs, not findings; vary them to see how sensitive the plan is.

Usage:
  uv run fplp power --rates "none=0.2,has_more=0.35,next_cursor=0.35,nl_note_json=0.35"
"""

from __future__ import annotations

import argparse

import pandas as pd

from fplp.analysis.go_no_go import compare, verdict
from fplp.analysis.simulate import parse_rates, simulate


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forms", default="none,has_more,next_cursor,nl_note_json")
    parser.add_argument("--models", type=int, default=2)
    parser.add_argument("--min-models", type=int, default=2)
    parser.add_argument("--rates", default="none=0.2,has_more=0.35,next_cursor=0.35,nl_note_json=0.35")
    parser.add_argument("--items", default="25,50,75,100,150")
    parser.add_argument("--threshold", type=float, default=0.15)
    parser.add_argument("--item-sd", type=float, default=1.0)
    parser.add_argument("--sims", type=int, default=200)
    parser.add_argument("--n-boot", type=int, default=500)
    args = parser.parse_args(argv)

    rates = parse_rates(args.rates)
    forms = args.forms.split(",")
    models = [f"m{i}" for i in range(args.models)]
    rows = []
    for n in map(int, args.items.split(",")):
        go = {"nonoverlap": 0, "difference": 0, "difference_holm": 0}
        for s in range(args.sims):
            df = simulate(forms, models, n, rates, item_sd=args.item_sd, seed=s)
            table = compare(df, threshold=args.threshold, n_boot=args.n_boot, seed=s)
            for rule in go:
                go[rule] += verdict(table, rule, args.min_models)[0]
        rows.append({"items_per_cell": n, **{f"power_{r}": go[r] / args.sims for r in go}})
        print(rows[-1])
    print()
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
