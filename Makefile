# Common tasks. `make help` lists them. RUN selects a config in configs/runs (default: smoke).
RUN ?= smoke
RAW := data/raw/$(RUN)
SCORED := data/processed/$(RUN).csv

.PHONY: help setup lint test check dry-run run score analyze clean

help:  ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-10s %s\n", $$1, $$2}'

setup:  ## Install dependencies, including model-provider SDKs
	uv sync --extra dev --extra providers

lint:  ## Lint with the rules pinned in pyproject.toml
	uv run ruff check .

test:  ## Run the test suite
	uv run pytest

check: lint test  ## Lint and test (what CI runs)

dry-run:  ## Print the episode plan and cost estimate for RUN
	uv run fplp run configs/runs/$(RUN).yaml --dry-run

run:  ## Run RUN (resumes). Paid models need MAX_COST=<usd>; confirm with YES=1 only after approval
	uv run fplp run configs/runs/$(RUN).yaml $(if $(MODEL),--model $(MODEL),) $(if $(MAX_COST),--max-cost $(MAX_COST),) $(if $(YES),--yes,)

score:  ## Score RUN's planned episodes into data/processed/RUN.csv (reports missing ones)
	uv run fplp score $(RAW) --config configs/runs/$(RUN).yaml --out $(SCORED)

analyze: score  ## Rates, go/no-go, hypothesis tests and headline figure for RUN
	mkdir -p results/tables results/figures
	uv run fplp rates $(SCORED) --out results/tables/$(RUN)_rates.csv
	uv run fplp go-no-go $(SCORED) --out results/tables/$(RUN)_go_no_go.csv
	uv run fplp hypotheses $(SCORED) --config $(if $(filter main,$(RUN)),configs/runs/main.yaml,none) --out results/tables/$(RUN)_hypotheses.csv
	uv run fplp figure $(SCORED) --out results/figures/$(RUN)_calibration

clean:  ## Remove caches and build output (keeps data and results)
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
