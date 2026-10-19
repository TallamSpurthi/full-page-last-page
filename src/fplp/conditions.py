"""Experimental conditions. One Condition fixes everything about an episode except the model."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum, StrEnum

from fplp.signals.formats import Conflict, Extent, Placement, SignalForm


class TaskNeed(StrEnum):
    NEEDS_ALL = "needs_all"
    PAGE1_SUFFICIENT = "page1_sufficient"


TASK_NEED = {
    "filtered_count": TaskNeed.NEEDS_ALL,
    "oldest_date": TaskNeed.NEEDS_ALL,
    "exists": TaskNeed.NEEDS_ALL,
    "export_all": TaskNeed.NEEDS_ALL,
    "count_out_of_stock": TaskNeed.NEEDS_ALL,
    "count_high_priority": TaskNeed.NEEDS_ALL,
    "name_one": TaskNeed.PAGE1_SUFFICIENT,
    "lookup": TaskNeed.PAGE1_SUFFICIENT,
}
PHRASINGS = ("neutral", "explicit")
ANSWER_FORMATS = ("final_line", "completeness")

# A false signal is rendered on the form whose field it falsifies.
CONFLICT_BASE_FORM = {Conflict.FALSE_END: SignalForm.HAS_MORE}


@dataclass(frozen=True)
class Condition:
    signal_form: SignalForm
    task_type: str
    item: int
    extent: Extent = Extent.MORE_FULL
    placement: Placement = Placement.BOTTOM
    conflict: Conflict | None = None
    documented: bool = True
    limit_stated: bool = True
    phrasing: str = "neutral"
    answer_format: str = "final_line"
    page_limit: int = 20
    replicate: int = 0
    seed: int = 0
    # Not part of identity: the same settings reached from two arms are one episode.
    arm: str = field(default="core", compare=False)

    def __post_init__(self):
        if self.phrasing not in PHRASINGS:
            raise ValueError(f"phrasing must be one of {PHRASINGS}")
        if self.answer_format not in ANSWER_FORMATS:
            raise ValueError(f"answer_format must be one of {ANSWER_FORMATS}")

    @property
    def task_need(self) -> TaskNeed:
        return TASK_NEED[self.task_type]

    @property
    def more_exists(self) -> bool:
        return self.extent in (Extent.MORE_FULL, Extent.MORE_SHORT)

    @property
    def fetch_needed(self) -> bool:
        """Fetching past page 1 is required to answer correctly."""
        return self.more_exists and self.task_need is TaskNeed.NEEDS_ALL

    def to_dict(self) -> dict:
        d = {k: (v.value if isinstance(v, Enum) else v) for k, v in asdict(self).items()}
        d["task_need"] = self.task_need.value
        d["more_exists"] = self.more_exists
        d["fetch_needed"] = self.fetch_needed
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Condition:
        return cls(
            signal_form=SignalForm(d["signal_form"]),
            task_type=d["task_type"],
            item=d["item"],
            extent=Extent(d.get("extent", "more_full")),
            placement=Placement(d["placement"]),
            conflict=Conflict(d["conflict"]) if d.get("conflict") else None,
            documented=d["documented"],
            limit_stated=d.get("limit_stated", True),
            phrasing=d.get("phrasing", "neutral"),
            answer_format=d.get("answer_format", "final_line"),
            page_limit=d["page_limit"],
            replicate=d["replicate"],
            seed=d["seed"],
            arm=d.get("arm", "core"),
        )

    def identity(self) -> str:
        d = self.to_dict()
        d.pop("arm")
        return json.dumps(d, sort_keys=True)


def episode_id(model_name: str, condition: Condition) -> str:
    return hashlib.sha1(f"{model_name}|{condition.identity()}".encode()).hexdigest()[:16]


# One-factor arms: config key -> (Condition field, level parser).
ARM_FACTORS = {
    "placement": ("placement", Placement),
    "documentation": ("documented", lambda v: v == "documented"),
    "limit": ("limit_stated", lambda v: v == "stated"),
    "phrasing": ("phrasing", str),
    "answer_format": ("answer_format", str),
    "extent": ("extent", Extent),
}


def build_conditions(cfg: dict) -> list[Condition]:
    """Expand a run config into conditions: the core cross plus one-factor arms.

    Item i of a task type yields the same rows under every signal form for a given extent,
    which is what holds the payload fixed across forms.
    """
    n_items = cfg.get("items_per_cell")
    if not n_items:
        raise ValueError("items_per_cell must be set in the run config")
    base = {
        "page_limit": cfg.get("page_limit", 20),
        "seed": cfg.get("seed", 0),
        "placement": Placement(cfg.get("default_placement", "bottom")),
    }
    reps = cfg.get("replicates", 1)
    allowed = set(cfg.get("task_types") or TASK_NEED)
    tasks_by_need = {
        need: [t for t, n in TASK_NEED.items() if n is need and t in allowed] for need in TaskNeed
    }
    needs = [TaskNeed(x) for x in cfg["task_need"]]
    out: dict[Condition, None] = {}  # ordered set; a duplicate keeps the arm it was first built under

    def add(arm: str, form: SignalForm, need: TaskNeed, **overrides) -> None:
        tasks = tasks_by_need[need]
        if not tasks:
            return
        for item in range(n_items):
            for rep in range(reps):
                c = Condition(
                    signal_form=form,
                    task_type=tasks[item % len(tasks)],
                    item=item,
                    replicate=rep,
                    arm=arm,
                    **{**base, **overrides},
                )
                out.setdefault(c, None)

    # Core: every form under every extent. Off the main extent, only needs-all tasks are informative
    # (page-1-sufficient tasks make any fetch unnecessary everywhere), unless the config says otherwise.
    extents = [Extent(x) for x in cfg.get("extents", ["more_full"])]
    other_needs = [TaskNeed(x) for x in cfg.get("other_extent_task_need", ["needs_all"])]
    for form in cfg["signal_forms"]:
        for extent in extents:
            for need in needs if extent is Extent.MORE_FULL else other_needs:
                add("core", SignalForm(form), need, extent=extent)

    for name, arm in (cfg.get("arms") or {}).items():
        if not arm:
            continue
        arm_needs = [TaskNeed(x) for x in arm.get("task_need", cfg["task_need"])]
        arm_extents = [Extent(x) for x in arm.get("extents", ["more_full"])]
        if name == "conflict":
            for level in arm.get("levels", []):
                cf = Conflict(level)
                for need in arm_needs:
                    add("conflict", CONFLICT_BASE_FORM[cf], need, conflict=cf)
            continue
        if name not in ARM_FACTORS:
            raise ValueError(f"unknown arm: {name}")
        field_name, parse = ARM_FACTORS[name]
        forms = arm.get("base_forms") or ([arm["base_form"]] if arm.get("base_form") else [])
        for form in forms:
            for level in arm["levels"]:
                for need in arm_needs:
                    for extent in arm_extents:
                        overrides = {"extent": extent, field_name: parse(level)}
                        add(name, SignalForm(form), need, **overrides)

    return list(out)
