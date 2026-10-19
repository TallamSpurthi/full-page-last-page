"""Spending guard for runs that call paid models.

Policy, enforced by `fplp run`:
1. A cost estimate is shown before anything is sent to a paid model.
2. A paid run never starts without a hard cap (`--max-cost`, in USD) and an explicit confirmation:
   a typed "yes" in an interactive terminal, or `--yes` when run non-interactively. `--yes` is
   for use only after the run has been approved by the person paying for it.
3. During the run, no new episode starts if it could push spend past the cap. A failed episode is
   charged at its full reservation, because calls made before the failure may already be billed.
4. Every paid run is appended to data/spend-ledger.jsonl.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fplp.cost import episode_cost

# Tokens per episode assumed for a model with no earlier logs: deliberately high, so a first
# estimate errs toward overstating cost.
DEFAULT_TOKENS = (20_000, 2_000)
# Each running episode reserves this multiple of its estimated cost, so parallel episodes cannot
# overrun the cap by much even when an episode costs more than average.
RESERVE_FACTOR = 2.0


def is_paid(model_cfg: dict) -> bool:
    return model_cfg.get("provider") != "scripted" or model_cfg.get("price_in") is not None


def mean_tokens(model_name: str, raw_root: Path) -> tuple[float, float, int] | None:
    """Mean tokens in/out per episode for a model, over every log under raw_root."""
    total_in = total_out = n = 0
    for log in raw_root.rglob(f"{model_name}.jsonl"):
        with log.open() as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    total_in += rec["tokens_in"]
                    total_out += rec["tokens_out"]
                    n += 1
    return (total_in / n, total_out / n, n) if n else None


@dataclass
class ModelPlan:
    name: str
    episodes: int
    paid: bool
    per_episode: float | None  # estimated USD per episode
    basis: str                 # where the token estimate comes from

    @property
    def estimate(self) -> float:
        return (self.per_episode or 0.0) * self.episodes


def plan_model(model_cfg: dict, episodes: int, raw_root: Path) -> ModelPlan:
    paid = is_paid(model_cfg)
    if not paid:
        return ModelPlan(model_cfg["name"], episodes, False, 0.0, "free (scripted)")
    observed = mean_tokens(model_cfg["name"], raw_root)
    if observed:
        tin, tout, n = observed
        basis = f"mean of {n} logged episodes"
    else:
        tin, tout = DEFAULT_TOKENS
        basis = "no logs yet: high default"
    return ModelPlan(model_cfg["name"], episodes, True, episode_cost(model_cfg, tin, tout), basis)


def format_plan(plans: list[ModelPlan], cap: float | None) -> str:
    lines = [f"{'model':<22}{'episodes':>9}{'est. $/episode':>16}{'est. total':>12}  basis"]
    for p in plans:
        per = "free" if not p.paid else (f"{p.per_episode:.4f}" if p.per_episode is not None else "no price")
        total = "-" if not p.paid else (f"${p.estimate:,.2f}" if p.per_episode is not None else "?")
        lines.append(f"{p.name:<22}{p.episodes:>9}{per:>16}{total:>12}  {p.basis}")
    paid_total = sum(p.estimate for p in plans if p.paid)
    lines.append(f"estimated spend: ${paid_total:,.2f}" + (f"   hard cap: ${cap:,.2f}" if cap is not None else ""))
    return "\n".join(lines)


class Budget:
    """Thread-safe spend tracker with reservations, so parallel episodes respect a hard cap."""

    def __init__(self, cap: float | None):
        self.cap = cap
        self.spent = 0.0
        self.reserved = 0.0
        self._lock = threading.Lock()

    def reserve(self, amount: float) -> bool:
        with self._lock:
            if self.cap is not None and self.spent + self.reserved + amount > self.cap:
                return False
            self.reserved += amount
            return True

    def settle(self, reserved: float, actual: float) -> None:
        with self._lock:
            self.reserved -= reserved
            self.spent += actual


def record_spend(ledger: Path, entry: dict) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as fh:
        fh.write(json.dumps({"at": datetime.now(UTC).isoformat(), **entry}) + "\n")
