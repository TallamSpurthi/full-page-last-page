"""Run every condition in a config against each model.

Writes one JSON line per episode to data/raw/<config name>/<model>.jsonl. Reruns skip
episodes already written, so an interrupted run resumes. Failed episodes go to
<model>.errors.jsonl and are retried on the next run.

Runs that call paid models are guarded (see fplp.budget): the cost estimate is printed first,
and the run refuses to start without a hard cap (--max-cost USD) and an explicit confirmation.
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
from fplp.budget import RESERVE_FACTOR, Budget, ModelPlan, format_plan, plan_model, record_spend
from fplp.conditions import Condition, build_conditions, episode_id
from fplp.config import ConfigError, load_env_file, load_models, load_run_config
from fplp.cost import episode_cost
from fplp.episode import run_episode
from fplp.tasks.specs import build_episode

LEDGER = Path("data/spend-ledger.jsonl")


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


def pending(model_cfg: dict, conditions: list[Condition], out_dir: Path, max_episodes: int | None):
    """Episodes still to run for one model, after resume and its replicate cap."""
    done = _done_ids(out_dir / f"{model_cfg['name']}.jsonl")
    cap = model_cfg.get("replicates")  # e.g. 1 for models run at temperature 0
    todo = [(eid, c) for c in conditions
            if (cap is None or c.replicate < cap) and (eid := episode_id(model_cfg["name"], c)) not in done]
    return done, (todo if max_episodes is None else todo[:max_episodes])


def confirm_paid_run(plans: list[ModelPlan], args) -> None:
    """Refuse a paid run unless it has a hard cap and an explicit confirmation."""
    paid = [p for p in plans if p.paid and p.episodes]
    if not paid:
        return
    if missing := [p.name for p in paid if p.per_episode is None]:
        sys.exit(f"paid model(s) without prices in the model registry: {missing}; add price_in/price_out first")
    if args.max_cost is None:
        sys.exit("This run calls paid models. Nothing was sent. Set a hard spending cap with --max-cost USD, "
                 "and confirm before running.")
    estimate = sum(p.estimate for p in paid)
    if estimate > args.max_cost:
        print(f"note: the estimate (${estimate:,.2f}) exceeds the cap; the run will stop starting episodes "
              f"before ${args.max_cost:,.2f} and the rest can be run later.")
    if args.yes:
        return
    if sys.stdin.isatty():
        if input(f"Spend up to ${args.max_cost:,.2f} on this run? Type yes to proceed: ").strip().lower() == "yes":
            return
        sys.exit("Not confirmed. Nothing was sent.")
    sys.exit("Not confirmed. Nothing was sent. When running non-interactively, pass --yes only after the "
             "run and its cap have been approved.")


def run_model(model_cfg: dict, todo: list, n_done: int, plan: ModelPlan, budget: Budget,
              cfg: dict, out_dir: Path, args) -> dict:
    client = make_client(model_cfg)
    out_path = out_dir / f"{client.name}.jsonl"
    err_path = out_dir / f"{client.name}.errors.jsonl"
    print(f"{client.name}: {n_done} done, {len(todo)} to run")
    max_calls = cfg.get("max_tool_calls", 10)
    reserve = RESERVE_FACTOR * (plan.per_episode or 0.0) if plan.paid else 0.0

    def work(eid: str, c: Condition) -> dict | None:
        if not budget.reserve(reserve):
            return None  # cap reached: do not start this episode
        try:
            rec = run_episode(client, build_episode(c), max_tool_calls=max_calls)
        except Exception:
            budget.settle(reserve, reserve)  # calls before the failure may already be billed
            raise
        budget.settle(reserve, episode_cost(model_cfg, rec["tokens_in"], rec["tokens_out"]) or 0.0)
        rec["episode_id"] = eid
        rec["run_config"] = cfg["name"]
        rec["model_config"] = model_cfg
        rec["finished_at"] = datetime.now(UTC).isoformat()
        return rec

    failures = empty = skipped = tokens_in = tokens_out = written = 0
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
                if rec is None:
                    skipped += 1
                    continue
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                written += 1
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
    if skipped:
        print(f"{client.name}: STOPPED at the spending cap; {skipped} episode(s) not started "
              "(rerun with a higher approved cap to continue)")
    if empty:
        print(f"{client.name}: WARNING {empty} episode(s) ended with an empty reply (no text, no tool call); "
              "check the host's tool-call parsing with `fplp show --empty` before trusting this run")
    return {"model": client.name, "episodes": written, "failed": failures, "skipped": skipped,
            "tokens_in": tokens_in, "tokens_out": tokens_out, "cost": cost}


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
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", help="run config, e.g. configs/runs/pilot.yaml")
    parser.add_argument("--dry-run", action="store_true", help="print the episode plan and cost estimate, then exit")
    parser.add_argument("--models-file", default="configs/models.yaml")
    parser.add_argument("--model", action="append", help="run only this model (repeatable)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-episodes", type=int, help="cap new episodes per model (smoke tests)")
    parser.add_argument("--max-cost", type=float, help="hard spending cap in USD; required for paid models")
    parser.add_argument("--yes", action="store_true",
                        help="confirm a paid run non-interactively; use only after the run and cap are approved")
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
    if not names:
        if args.dry_run:
            print_plan(conditions, 0)
            return
        sys.exit("no models: list them under `models` in the config or pass --model")
    registry = load_models(args.models_file)
    if missing := [n for n in names if n not in registry]:
        sys.exit(f"models not defined in {args.models_file}: {missing}")

    out_dir = Path(args.out_dir) / cfg["name"]
    work = {n: pending(registry[n], conditions, out_dir, args.max_episodes) for n in names}
    plans = {n: plan_model(registry[n], len(work[n][1]), Path(args.out_dir)) for n in names}
    if args.dry_run:
        print_plan(conditions, len(names))
        print()
        print(format_plan(list(plans.values()), args.max_cost))
        return

    print(format_plan(list(plans.values()), args.max_cost))
    confirm_paid_run(list(plans.values()), args)
    any_paid = any(p.paid and p.episodes for p in plans.values())
    budget = Budget(args.max_cost if any_paid else None)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        done, todo = work[name]
        summary = run_model(registry[name], todo, len(done), plans[name], budget, cfg, out_dir, args)
        if plans[name].paid and summary["episodes"]:
            record_spend(Path(args.out_dir).parent / LEDGER.name, {
                "run_config": cfg["name"], "cap": args.max_cost, "estimate": plans[name].estimate, **summary})
    if any_paid:
        print(f"total spend this run: about ${budget.spent:,.2f} of a ${args.max_cost:,.2f} cap")


if __name__ == "__main__":
    main()
