# Power

Simulated with `fplp power` on 19 Oct 2026, for the pre-registered tests (`fplp go-no-go`, `fplp hypotheses`). These numbers depend on assumed rates and variance; they are planning inputs, not results.

## Setup

- Simulated scored episodes (`fplp simulate`): each form in three cells (needs-all tasks with more rows, page-1-sufficient tasks, a full last page), one run per item.
- Item difficulty varies (logit SD 1.0) and carries across forms, because each item has the same rows under every form. Model offsets: logit SD 0.3.
- Baseline (no signal): 20% fetching when more rows exist, 5% on page-1-sufficient tasks, 10% past a full last page.
- 500 simulations per cell.

## Pilot rule (prereg section 6)

Two models, four forms (`none`, `has_more`, `next_cursor`, `nl_note_json`). GO needs, for at least one model, an RQ1 or RQ2 contrast with a Holm-corrected p below .05 and an observed difference of at least 15 points. Probability of GO:

| True effect | 30 items per cell | 50 | 100 |
|---|---|---|---|
| none (every form at baseline): false GO | 0.006 | 0.024 | 0.012 |
| RQ1: explicit forms +15 points when more rows exist | 0.17 | 0.35 | 0.78 |
| RQ1: +20 points | 0.33 | 0.59 | 0.96 |
| RQ1: +25 points | 0.51 | 0.82 | 1.00 |
| RQ2: no signal +25 points past a full last page | 0.69 | 0.96 | 1.00 |

```sh
uv run fplp power --items 30,50,100 --sims 500 \
  --rates "none=0.2/0.05/0.1,has_more=0.4/0.05/0.1,next_cursor=0.4/0.05/0.1,nl_note_json=0.4/0.05/0.1"
```

## H1a in the main study

One model, six forms, 100 items per cell. H1a needs every explicit form to beat no signal (McNemar, Holm across five forms). Share of simulated models in which H1a is supported:

| True effect of every explicit form | 100 items per cell |
|---|---|
| +15 points | 0.17 |
| +20 points | 0.46 |
| +25 points | 0.74 |
| +30 points | 0.91 |

```sh
uv run fplp power --test h1a --models 1 --items 100 --sims 500 \
  --forms none,has_more,next_cursor,total_count,nl_note_json,cursor_plus_note \
  --rates "none=0.2,has_more=0.4,next_cursor=0.4,total_count=0.4,nl_note_json=0.4,cursor_plus_note=0.4"
```

## What this means for the plan

1. **The pilot runs at 50 items per cell.** At 30 it would say GO only about half the time for a true 25-point RQ1 effect; at 50 it says GO 82% of the time (96% for a 25-point RQ2 effect), and 2.4% of the time without an effect, for about $6 more. It is still a feasibility check: a NO GO means "rescope", not "no effect".
2. **One paired contrast at 100 items is well powered; a conjunction of five is not, unless effects are large.** H1a and H2a need all five forms at once, so their power falls well below that of any single contrast. Every model runs each item once, as simulated here.
3. Earlier figures in this file (18 Oct 2026) were for two candidate pilot rules that are no longer used; they are in the git history.
