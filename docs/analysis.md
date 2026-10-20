# Analysis

The analysis commands read the per-episode CSV from `fplp score --config <run config>` and write tables to `results/tables/` and figures to `results/figures/`. `make analyze RUN=<run>` runs the standard set. Every command takes `--help`; code is in `src/fplp/analysis/`.

| Command | What it does |
|---|---|
| `fplp hypotheses` | The pre-registered tests of H1 to H5, per model, with the verdict over the confirmatory models named in `configs/runs/main.yaml` (supported in 2 of 3), and the descriptive `arms` rows. Prints the exclusion counts first and a sensitivity analysis (empty replies kept as stops) last. `--disclosure-labels` takes the consensus labels from `fplp disclosure check`. On other runs (`--config none`, as `make analyze` does for every run but main), the H rows are descriptive only. |
| `fplp go-no-go` | The pilot decision (prereg section 6): protocol health, plus an RQ1 or RQ2 contrast with a Holm-corrected p below .05 and a difference of at least 15 points, for at least one model. Prints the contrasts and the verdict, nothing else. |
| `fplp rates` | Per-cell rates for every metric, with bootstrap 95% CIs. Descriptive. |
| `fplp model` | Logistic regression of fetching on signal form. `--spec fixed` (the pre-registered descriptive secondary analysis) treats model and task type as fixed effects with item-clustered SEs (`--by-model` adds form x model); terms hit by separation are marked not estimable. `--spec mixed` is the random-intercept model (variational Bayes), kept for comparison only. |
| `fplp figure` | Headline figure: fetch when needed vs. fetch past a truthful full last page, one point per form. `--facet-models` for one panel per model. |
| `fplp disclosure` | `sample` draws 100 incomplete and 100 complete final-line replies plus 30 per model of H5b's matched pairs for blind labeling by two authors (replies shown without their `COMPLETENESS` line); `check` reports inter-author kappa, forms the consensus, and reports the flag's precision, recall and kappa against it. |
| `fplp simulate` | Simulated scored data with known effects, for testing and power. |
| `fplp power` | Power of the pre-registered pilot rule by items per cell. Results are in `docs/power.md`. |

## Statistical conventions

- **Unit of analysis: the item** (task type and item index). Each item is seen under every condition, so contrasts are paired by item. Every model runs each item once; if replicates are added, they are averaged per item before testing, so they count once.
- **Paired tests** (`fplp.analysis.common.paired`), two-sided, chosen by the design rather than the values. When each item has exactly one binary outcome per side (one run per item, one form per side), McNemar's exact test with the Agresti-Min adjusted Wald interval. When a side averages several episodes per item (replicates, or pooled forms), a sign-flip permutation test (10,000 permutations) with a percentile bootstrap interval over items.
- **Fetch tests** (H1 to H4, the go/no-go, the figure) leave out exists items settled by a row on page 1 (`settled_on_page1`, one-page extents only).
- **H4** compares fetching under false end signals with no signal and with the same forms' truthful signals on `more_full`. The comparison with a true last page is a manipulation check: the two render page 1 identically.
- **Multiplicity:** Holm's step-down procedure within each hypothesis part that has several contrasts (H1a and H2a over five forms; H1b and H2b over two pairs; the go/no-go over each model's contrasts).
- **Exclusions** (every command): refusals, and empty replies (protocol failures). Truncated outputs and episodes that hit the tool-call cap are kept and reported.
- **One-sample rates** (H3): percentile bootstrap over items. **H5a's** Wilson interval counts each item once (its incomplete episodes averaged), which is conservative.

Notes:

- On simulated data, the variational-Bayes mixed model's posterior SDs for fixed effects were about half the item-clustered SEs from the fixed spec. Mean-field VB tends to understate uncertainty, which is why the pre-registration uses the fixed spec, descriptively.
- Both regression specs use the core arm at extent `more_full` by default (`--extent` changes it). Task need is a function of task type, so in the fixed spec its main effect is absorbed by the task-type effects and it enters only as form x page-1-sufficient interactions against the baseline form.
- `fplp figure` puts fetching past a truthful full last page on the x axis when the data include `last_full` cells, and falls back to page-1-sufficient tasks otherwise.
