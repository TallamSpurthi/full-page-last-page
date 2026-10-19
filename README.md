# Full Page ≠ Last Page

Which completeness signals in Web API responses do LLM agents act on? A controlled study that holds the returned rows fixed and varies only how a paginated API signals that more results exist, crossed with whether the first page is full and whether more rows actually exist.

Target: WWW 2027 (research track, paper due 25 Oct 2026; short-paper fallback 9/16 Nov 2026).

## Status

The harness, analysis and paper draft are built and tested with scripted models (`make check`). Nothing has been run against a real model yet. Design defaults awaiting sign-off are in [prereg/PREREGISTRATION.md](prereg/PREREGISTRATION.md).

## Quickstart

```sh
make setup                      # uv sync with dev and provider extras
cp .env.example .env            # add API keys; `fplp run` reads .env
make check                      # lint + tests
make run RUN=smoke              # scripted models, no API calls
make analyze RUN=smoke          # score, rates, go/no-go, figure
```

## Spending guard

Runs that call paid models are guarded in code (`src/fplp/budget.py`):

- `fplp run ... --dry-run` prints the episode plan and a cost estimate per model (from earlier logs, or a deliberately high default). It sends nothing.
- A paid run refuses to start without a hard cap, `--max-cost <USD>`, and an explicit confirmation: typing `yes` in a terminal, or `--yes` when run non-interactively. Use `--yes` only after the person paying has approved the run and its cap.
- During the run, no episode starts if it could push spend past the cap; a failed episode is charged its full reservation. Every paid run is appended to `data/spend-ledger.jsonl` (local, gitignored).

A first real-model check, once a model is defined in `configs/models.yaml`:

```sh
uv run fplp run configs/runs/pilot.yaml --model <name> --max-episodes 5 --dry-run   # estimate first
uv run fplp run configs/runs/pilot.yaml --model <name> --max-episodes 5 --max-cost 1   # then confirm
uv run fplp show data/raw/pilot/<name>.jsonl --n 3
uv run fplp cost data/raw/pilot --project configs/runs/main.yaml   # budget from real token counts
```

`fplp --help` lists every command; `make help` lists every target.

## Pipeline

1. **Configure.** Models live in `configs/models.yaml`; each experiment is a run config in `configs/runs/` (factor levels, items per cell, arms). Configs are validated strictly: unknown keys and misspelled levels are errors.
2. **Run.** `fplp run` expands the config into conditions, runs every episode for each model, and appends one JSON line per episode to `data/raw/<run>/<model>.jsonl`. Reruns skip finished episodes; failures are logged and retried.
3. **Score.** `fplp score` writes one row per episode to `data/processed/<run>.csv` ([data/README.md](data/README.md) documents both formats).
4. **Analyze.** `fplp rates`, `go-no-go`, `model`, `figure` write to `results/` ([docs/analysis.md](docs/analysis.md)).
5. **Write.** The manuscript is kept outside this repository, in `../Manuscript/` next to it; every number it reports comes from `results/`.

## Layout

```
configs/
  models.yaml           model registry (provider, model ID, sampling settings)
  runs/                 smoke, pilot, main, secondary experiment configs
src/fplp/
  cli.py                the `fplp` command
  config.py             run-config and model-registry validation
  conditions.py         factors and the expansion of a config into conditions
  signals/              signal forms, extents, and their renderers
  env/                  mock API: tool schemas, row generators, pagination server
  tasks/                task builders and gold answers
  agents/               model clients: Anthropic, OpenAI-compatible (vLLM), scripted
  episode.py            one episode: a capped tool loop against the mock API
  run.py                `fplp run`
  metrics.py            episode metrics; `fplp score`
  show.py               `fplp show`: transcripts for qualitative review
  cost.py               `fplp cost`: token use, cost, and projections for a planned run
  budget.py             spending guard: estimates, hard cap, confirmation, ledger
  analysis/             rates, go/no-go, regression, figure, disclosure, simulation, power
tests/                  unit and end-to-end tests (scripted models, simulated data)
data/                   episode logs and scored tables (generated, gitignored)
results/                tables and figures cited by the paper
docs/                   signal taxonomy, analysis notes, power analysis, related-work tracker
prereg/                 pre-registration (commit before the main runs)
```

## Reproducibility

- Rows, task items and cursors are derived from fixed seeds; the same config and seed produce the same episodes.
- Every episode record stores the harness version, the model's registry entry, the full condition, every tool output the model saw, and the full turn log.
- `uv.lock` pins dependencies. Models sampled at default temperature (where temperature 0 is not accepted) are replicated rather than assumed deterministic.

## Anonymity, citation and license

The submission is double-blind: keep names and affiliations out of the repository until camera-ready (`CITATION.cff` lists anonymous authors until then), and share code with reviewers through an anonymized mirror.

Released under the MIT License ([LICENSE](LICENSE)).
