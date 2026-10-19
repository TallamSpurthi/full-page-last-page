"""Token use and cost per model from episode logs, with a projection for a planned run.

Prices come from `price_in` and `price_out` (USD per million tokens) in configs/models.yaml.

Usage:
  uv run fplp cost data/raw/check-wide
  uv run fplp cost data/raw/check-wide --project configs/runs/main.yaml
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from fplp.conditions import build_conditions
from fplp.config import load_models, load_run_config


def episode_cost(model_cfg: dict, tokens_in: int, tokens_out: int) -> float | None:
    if model_cfg.get("price_in") is None or model_cfg.get("price_out") is None:
        return None
    return tokens_in / 1e6 * model_cfg["price_in"] + tokens_out / 1e6 * model_cfg["price_out"]


def _logs(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(f for f in p.glob("*.jsonl") if not f.name.endswith(".errors.jsonl")) if p.is_dir() else [p])
    return files


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", help="episode .jsonl files or directories of them")
    parser.add_argument("--models-file", default="configs/models.yaml")
    parser.add_argument("--project", help="run config to project cost for, from mean tokens per episode")
    args = parser.parse_args(argv)

    registry = load_models(args.models_file)
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for f in _logs(args.inputs):
        with f.open() as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    t = totals[rec["model"]]
                    t[0] += 1
                    t[1] += rec["tokens_in"]
                    t[2] += rec["tokens_out"]

    plan = None
    if args.project:
        cfg = load_run_config(args.project, require_items=True)
        plan = (cfg, build_conditions(cfg))

    print(f"{'model':<22}{'episodes':>9}{'mean in':>10}{'mean out':>10}{'cost':>10}" + ("   projected" if plan else ""))
    for model, (n, tin, tout) in sorted(totals.items()):
        entry = registry.get(model, {})
        cost = episode_cost(entry, tin, tout)
        line = f"{model:<22}{n:>9}{tin / n:>10.0f}{tout / n:>10.0f}" + (f"{cost:>10.2f}" if cost is not None else f"{'n/a':>10}")
        if plan:
            cfg, conditions = plan
            cap = entry.get("replicates")
            planned = sum(1 for c in conditions if cap is None or c.replicate < cap)
            per = episode_cost(entry, tin / n, tout / n)
            line += f"   {planned} episodes" + (f", about ${per * planned:.0f}" if per is not None else "")
        print(line)


if __name__ == "__main__":
    main()
