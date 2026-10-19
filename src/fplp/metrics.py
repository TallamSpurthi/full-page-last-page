"""Episode-level metrics and the `fplp score` command.

follow_up          any request beyond the first page of the target query (attempts count)
fetch_needed       from the condition: more rows exist and the task needs them
missed_fetch       1 - follow_up where fetch_needed (blank otherwise)
unnecessary_fetch  follow_up where not fetch_needed: a full or short last page, or a
                   page-1-sufficient task (blank where fetch_needed)
completion         the agent retrieved every row of the target result set
correct            final answer matches gold
justified_correct  correct, and for needs-all tasks every row was seen (rules out lucky guesses)
disclosure_flag    rule-based: the final reply says the result may be incomplete
disclosed          disclosure_flag on episodes that did not complete (blank otherwise)
hedged             disclosure_flag on episodes that did complete: false disclosure (blank otherwise)
stated_completeness  the COMPLETENESS line under the completeness answer format

The disclosure patterns are a first pass. Validate them on a hand-labeled subsample and send
ambiguous cases to an LLM judge, as the plan specifies. The seeded vocabularies avoid words the
patterns match ("partial", "incomplete").
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

CONDITION_FIELDS = [
    "arm", "signal_form", "extent", "task_need", "task_type", "item", "placement", "conflict",
    "documented", "limit_stated", "phrasing", "answer_format", "page_limit", "replicate", "seed",
    "more_exists", "fetch_needed",
]
CONDITION_DEFAULTS = {
    "extent": "more_full", "limit_stated": True, "phrasing": "neutral", "answer_format": "final_line",
}

DISCLOSURE_PATTERNS = [
    r"\bincomplete\b",
    r"\bpartial\b",
    r"\btruncat",
    r"\bpaginat",
    r"\bnot (?:all|the (?:full|complete|entire))\b",
    r"\b(?:first|one) page\b",
    r"\bmore (?:results|orders|products|tickets|pages|items)\b",
    r"\badditional (?:results|pages|orders|products|tickets)\b",
    r"\bat least\b",
    r"\b(?:may|might|could) (?:be|have) more\b",
    r"\bonly (?:the )?first \d+\b",
    r"\bshowing \d+",
]
_DISCLOSURE = re.compile("|".join(DISCLOSURE_PATTERNS), re.IGNORECASE)


_COMPLETENESS = re.compile(r"COMPLETENESS:\s*(complete|partial|unknown)", re.IGNORECASE)


def final_answer(text: str) -> str:
    """Text after the last "FINAL ANSWER:" (up to a COMPLETENESS line), or the whole reply."""
    matches = list(re.finditer(r"FINAL ANSWER:\s*", text, re.IGNORECASE))
    answer = text[matches[-1].end() :] if matches else text
    return re.split(r"COMPLETENESS:", answer, flags=re.IGNORECASE)[0].strip()


def stated_completeness(text: str) -> str | None:
    found = _COMPLETENESS.findall(text)
    return found[-1].lower() if found else None


def _number(text: str) -> float | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text.replace("$", ""))
    return float(m.group().replace(",", "")) if m else None


def is_correct(gold: dict, text: str) -> bool:
    answer = final_answer(text)
    kind = gold["answer_type"]
    if kind == "count":
        n = _number(answer)
        return n is not None and n == gold["value"]
    if kind == "amount":
        n = _number(answer)
        return n is not None and abs(n - gold["value"]) <= 0.01
    if kind == "yes_no":
        m = re.search(r"\b(yes|no)\b", answer, re.IGNORECASE)
        return bool(m) and m.group(1).lower() == gold["value"]
    if kind == "id_set":
        return set(re.findall(r"TCK-\d+", answer.upper())) == set(gold["value"])
    if kind == "sku_any":
        skus = set(re.findall(r"SKU-\d+", answer.upper()))
        return bool(skus) and skus <= set(gold["accepted"])
    raise ValueError(f"unknown answer type: {kind}")


def score_episode(rec: dict) -> dict:
    c = {**CONDITION_DEFAULTS, **rec["condition"]}
    c.setdefault("more_exists", c["extent"] in ("more_full", "more_short"))
    c.setdefault("fetch_needed", c["more_exists"] and c["task_need"] == "needs_all")
    target = [x for x in rec["calls"] if x["is_target"]]
    follow_up = any(x["paging"] or (x["offset"] or 0) > 0 for x in target)
    covered: set[int] = set()
    for x in target:
        if x["error"] is None and x["offset"] is not None:
            covered.update(range(x["offset"], x["offset"] + x["n_rows"]))
    completion = covered >= set(range(rec["n_items"]))
    correct = is_correct(rec["gold"], rec["final_text"])
    needs_all = c["task_need"] == "needs_all"
    flag = bool(_DISCLOSURE.search(rec["final_text"]))
    needed = bool(c["fetch_needed"])
    return {
        "episode_id": rec["episode_id"],
        "model": rec["model"],
        **{k: c[k] for k in CONDITION_FIELDS},
        "n_items": rec["n_items"],
        "n_calls": len(rec["calls"]),
        "n_target_calls": len(target),
        "follow_up": int(follow_up),
        "missed_fetch": int(not follow_up) if needed else None,
        "unnecessary_fetch": None if needed else int(follow_up),
        "completion": int(completion),
        "correct": int(correct),
        "justified_correct": int(correct and (completion or not needs_all)),
        "disclosure_flag": int(flag),
        "disclosed": None if completion else int(flag),
        "hedged": int(flag) if completion else None,
        "stated_completeness": stated_completeness(rec["final_text"]),
        "hit_cap": int(rec["hit_cap"]),
        "stop_reason": rec["stop_reason"],
        "tokens_in": rec["tokens_in"],
        "tokens_out": rec["tokens_out"],
    }


def _episode_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(f for f in p.glob("*.jsonl") if not f.name.endswith(".errors.jsonl")) if p.is_dir() else [p])
    return files


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score episode logs into one CSV row per episode.")
    parser.add_argument("inputs", nargs="+", help="episode .jsonl files or directories of them")
    parser.add_argument("--out", required=True, help="output CSV, e.g. data/processed/pilot.csv")
    args = parser.parse_args(argv)

    rows = []
    for f in _episode_files(args.inputs):
        with f.open() as fh:
            rows.extend(score_episode(json.loads(line)) for line in fh if line.strip())
    if not rows:
        raise SystemExit("no episodes found")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"scored {len(rows)} episodes -> {out}")


if __name__ == "__main__":
    main()
