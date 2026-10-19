# Analysis

The analysis commands read the per-episode CSV from `fplp score` and write tables to `results/tables/` and figures to `results/figures/`. `make analyze RUN=<run>` runs the standard set. Every command takes `--help`; code is in `src/fplp/analysis/`.

| Command | What it does |
|---|---|
| `fplp rates` | Per-cell rates for every metric, with bootstrap 95% CIs. |
| `fplp go-no-go` | The 31 Oct decision. Compares each explicit form with no signal (`none`) per model, on episodes where fetching is needed, under three rules (non-overlap, difference, difference with Holm correction). Flags floor and ceiling effects in the baseline. It reports; the authors decide. |
| `fplp model` | Logistic regression of fetching on signal form. `--spec mixed` is the random-intercept model (variational Bayes); `--spec fixed` treats model and task type as fixed effects with item-clustered SEs (`--by-model` adds form x model). |
| `fplp figure` | Headline figure: fetch when needed vs. fetch past a truthful full last page, one point per form. `--facet-models` for one panel per model. |
| `fplp disclosure` | `sample` draws incomplete episodes for blind hand labeling; `check` reports the regex flag's precision, recall and kappa against the labels. |
| `fplp simulate` | Simulated scored data with known effects, for testing and power. |
| `fplp power` | Power of the go/no-go rules by items per cell. Results are in `docs/power.md`. |

Notes:

- On simulated data, the variational-Bayes mixed model's posterior SDs for fixed effects were about half the item-clustered SEs from the fixed spec. Mean-field VB tends to understate uncertainty, so weigh that in the analysis-model decision, or have a coauthor fit the same model in lme4.
- Both regression specs use the core arm at extent `more_full` by default (`--extent` changes it). Task need is a function of task type, so in the fixed spec its main effect is absorbed by the task-type effects and it enters only as form x page-1-sufficient interactions against the baseline form.
- `fplp figure` puts fetching past a truthful full last page on the x axis when the data include `last_full` cells, and falls back to page-1-sufficient tasks otherwise.
