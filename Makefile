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

dry-run:  ## Print the episode plan for RUN
	uv run fplp run configs/runs/$(RUN).yaml --dry-run

run:  ## Run every episode in RUN (resumes; add MODEL=<name> to run one model)
	uv run fplp run configs/runs/$(RUN).yaml $(if $(MODEL),--model $(MODEL),)

score:  ## Score RUN's episode logs into data/processed/RUN.csv
	uv run fplp score $(RAW) --out $(SCORED)

analyze: score  ## Rates, go/no-go table and headline figure for RUN
	mkdir -p results/tables results/figures
	uv run fplp rates $(SCORED) --out results/tables/$(RUN)_rates.csv
	uv run fplp go-no-go $(SCORED) --out results/tables/$(RUN)_go_no_go.csv
	uv run fplp figure $(SCORED) --out results/figures/$(RUN)_calibration

clean:  ## Remove caches and build output (keeps data and results)
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
