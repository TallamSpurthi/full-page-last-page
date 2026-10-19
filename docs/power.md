# Power for the 31 Oct go/no-go

Simulated with `fplp power` on 2026-10-18 (before the extent factor was added; the form names were `implicit_full` for today's `none`). These numbers depend on assumed rates and variance; they are planning inputs, not results.

## Setup

- Pilot design: `implicit_full` baseline plus three explicit forms (`has_more`, `next_cursor`, `nl_note`), needs-all episodes, 2 models.
- Item difficulty varies (logit SD 1.0) and carries across forms, because each item has the same rows under every form. Model offsets: logit SD 0.3.
- A model passes if any of its three explicit forms passes. GO requires both models to pass.
- Rules, with a 15-point threshold:
  - **nonoverlap** (scoped draft §8): the difference is at least 15 points and the two forms' 95% Wilson intervals don't overlap.
  - **difference** (shape review, finding 4): the difference is at least 15 points and the paired-bootstrap 95% CI on the difference excludes 0.
- 200 simulated pilots per cell.

## Probability of GO

Baseline follow-up rate is 20%. The table shows the true rate of the explicit forms.

| Items per cell | 35% (+15) nonoverlap | 35% (+15) difference | 40% (+20) nonoverlap | 40% (+20) difference | 45% (+25) nonoverlap | 45% (+25) difference |
|---|---|---|---|---|---|---|
| 25 | 0.01 | 0.18 | 0.02 | 0.24 | 0.05 | 0.42 |
| 50 | 0.04 | 0.34 | 0.17 | 0.60 | 0.35 | 0.79 |
| 75 | 0.07 | 0.45 | 0.34 | 0.78 | 0.62 | 0.93 |
| 100 | 0.20 | 0.53 | 0.51 | 0.79 | 0.82 | 0.96 |
| 150 | 0.43 | 0.43 | 0.83 | 0.84 | 0.96 | 0.96 |

**False GO**, when no form differs from the baseline (all at 20%), over 300 simulations: 0.00 for both rules at 50 and 100 items. This holds even with the threshold set to 0. Requiring both models to pass keeps false GO near zero, even though each model gets three chances.

## What this means for the plan

1. **At the planned 50 items per cell, the scoped draft's rule usually says NO GO even when the effect is real.** It would GO 4% of the time for a true 15-point effect, 17% for 20 points, and 35% for 25 points.
2. **The difference rule roughly doubles to triples power at the same cost,** and its false-GO rate stays near zero.
3. **A rule that requires the observed difference to reach 15 points tops out near 50% power when the true effect is exactly 15 points,** because the estimate falls below the threshold about half the time. If 15 points is the smallest effect worth acting on, set the threshold lower than the effect you expect, or make the rule "the CI excludes 0," with 15 points as the effect size you power for.
4. **To have about 80% power with the difference rule:** about 75 items per cell if the true effect is 20 points, or about 50 if it's 25 points. The pilot has 2 models × 4 forms × 2 task-need levels × items per cell episodes, so 75 items means 1,200 episodes.

Rerun with other assumptions:

```sh
uv run fplp power --rates "none=0.3,has_more=0.5,next_cursor=0.5,nl_note_json=0.5" --item-sd 1.5
```
