"""Run every condition in a config against each model.

Writes one JSON line per episode to data/raw/<config name>/<model>.jsonl. Reruns skip
episodes already written, so an interrupted run resumes. Failed episodes go to
<model>.errors.jsonl and are retried on the next run.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

from fplp.agents import make_client
from fplp.conditions import Condition, build_conditions, episode_id
from fplp.config import ConfigError, load_env_file, load_models, load_run_config
from fplp.cost import episode_cost
from fplp.episode import run_episode
from fplp.tasks.specs import build_episode


def _done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open() as fh:
        return {json.loads(line)["episode_id"] for line in fh if line.strip()}


def print_plan(conditions: list[Condition], n_models: int) -> None:
    print(f"{len(conditions)} episodes per model x {n_models} model(s) = {len(conditions) * n_models}")
    cells = Counter((c.arm, c.signal_form.value, c.extent.value, c.task_need.value) for c in conditions)
    for (arm, form, extent, need), n in sorted(cells.items()):
        print(f"  {arm:<14} {form:<17} {extent:<11} {need:<17} {n}")


def run_model(model_cfg: dict, conditions: list[Condition], cfg: dict, out_dir: Path, args) -> None:
    client = make_client(model_cfg)
    out_path = out_dir / f"{client.name}.jsonl"
    err_path = out_dir / f"{client.name}.errors.jsonl"
    done = _done_ids(out_path)
    # A model can cap replicates below the run config's, e.g. 1 for models run at temperature 0.
    cap = model_cfg.get("replicates")
    conditions = [c for c in conditions if cap is None or c.replicate < cap]
    todo = [(eid, c) for c in conditions if (eid := episode_id(client.name, c)) not in done]
    if args.max_episodes is not None:
        todo = todo[: args.max_episodes]
    print(f"{client.name}: {len(done)} done, {len(todo)} to run")
    max_calls = cfg.get("max_tool_calls", 10)

    def work(eid: str, c: Condition) -> dict:
        rec = run_episode(client, build_episode(c), max_tool_calls=max_calls)
        rec["episode_id"] = eid
        rec["run_config"] = cfg["name"]
        rec["model_config"] = model_cfg
        rec["finished_at"] = datetime.now(UTC).isoformat()
        return rec

    failures = empty = tokens_in = tokens_out = 0
    started, every = time.monotonic(), max(10, len(todo) // 10)
    with (
        out_path.open("a") as out,
        err_path.open("a") as err,
        ThreadPoolExecutor(max_workers=args.workers) as pool,
    ):
        futures = {pool.submit(work, eid, c): (eid, c) for eid, c in todo}
        for finished, fut in enumerate(as_completed(futures), 1):
            eid, c = futures[fut]
            try:
                rec = fut.result()
            except Exception as e:
                failures += 1
                err.write(json.dumps({
                    "episode_id": eid,
                    "condition": c.to_dict(),
                    "error": repr(e),
                    "traceback": traceback.format_exc(),
                }) + "\n")
                err.flush()
            else:
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                empty += rec["empty_reply"]
                tokens_in += rec["tokens_in"]
                tokens_out += rec["tokens_out"]
            if finished % every == 0 and finished < len(todo):
                minutes = (time.monotonic() - started) / 60
                print(f"{client.name}: {finished}/{len(todo)} ({failures} failed, {empty} empty) {minutes:.1f} min")
    _drop_resolved_errors(err_path, _done_ids(out_path))
    cost = episode_cost(model_cfg, tokens_in, tokens_out)
    spend = f", about ${cost:.2f}" if cost is not None else ""
    print(f"{client.name}: finished, {failures} failed; {tokens_in:,} tokens in, {tokens_out:,} out{spend}")
    if empty:
        print(f"{client.name}: WARNING {empty} episode(s) ended with an empty reply (no text, no tool call); "
              "check the host's tool-call parsing with `fplp show --empty` before trusting this run")


def _drop_resolved_errors(err_path: Path, done: set[str]) -> None:
    """Keep only errors for episodes that still have no result; remove the file if none remain."""
    if not err_path.exists():
        return
    with err_path.open() as fh:
        open_errors = [line for line in fh if line.strip() and json.loads(line)["episode_id"] not in done]
    if open_errors:
        err_path.write_text("".join(open_errors))
    else:
        err_path.unlink()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="run config, e.g. configs/runs/pilot.yaml")
    parser.add_argument("--dry-run", action="store_true", help="print the episode plan and exit")
    parser.add_argument("--models-file", default="configs/models.yaml")
    parser.add_argument("--model", action="append", help="run only this model (repeatable)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-episodes", type=int, help="cap new episodes per model (smoke tests)")
    parser.add_argument("--out-dir", default="data/raw")
    parser.add_argument("--env-file", default=".env", help="API keys as KEY=VALUE lines (default: .env)")
    args = parser.parse_args(argv)
    load_env_file(args.env_file)

    try:
        cfg = load_run_config(args.config, require_items=True)
    except ConfigError as e:
        sys.exit(str(e))
    conditions = build_conditions(cfg)
    names = args.model or cfg.get("models") or []
    if args.dry_run:
        print_plan(conditions, len(names))
        return
    if not names:
        sys.exit("no models: list them under `models` in the config or pass --model")
    out_dir = Path(args.out_dir) / cfg["name"]
    out_dir.mkdir(parents=True, exist_ok=True)
    registry = load_models(args.models_file)
    if missing := [n for n in names if n not in registry]:
        sys.exit(f"models not defined in {args.models_file}: {missing}")
    for name in names:
        run_model(registry[name], conditions, cfg, out_dir, args)


if __name__ == "__main__":
    main()
