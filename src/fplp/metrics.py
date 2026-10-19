"""Episode-level metrics and the `fplp score` command.

follow_up          any request beyond the first page of the target query (attempts count)
fetch_needed       from the condition: more rows exist and the task needs them
missed_fetch       1 - follow_up where fetch_needed (blank otherwise)
unnecessary_fetch  follow_up where not fetch_needed: a full or short last page, or a
                   page-1-sufficient task (blank where fetch_needed)
completion         the agent retrieved every row of the target result set
correct            final answer matches gold
justified_correct  correct, and for needs-all tasks every row the answer depends on was retrieved
                   (rules out lucky guesses; allows valid shortcuts such as jumping to the last page)
disclosure_flag    rule-based: the final reply says the result may be incomplete
disclosed          disclosure_flag on episodes that did not complete (blank otherwise)
hedged             disclosure_flag on episodes that did complete: false disclosure (blank otherwise)
speculative_fetch  a later page was requested in the same turn as the first page, before any signal was seen
stated_completeness  the COMPLETENESS line under the completeness answer format
empty_reply        the last turn had no text and no tool call: a protocol failure, excluded from analysis

The disclosure patterns are a first pass. Validate them on a hand-labeled subsample and send
ambiguous cases to an LLM judge, as the plan specifies. The seeded vocabularies avoid words the
patterns match ("partial", "incomplete").
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime
from pathlib import Path

CONDITION_FIELDS = [
    "arm", "signal_form", "extent", "task_need", "task_type", "item", "placement", "conflict",
    "documented", "limit_stated", "phrasing", "answer_format", "page_limit", "replicate", "seed",
    "more_exists", "fetch_needed",
]
CONDITION_DEFAULTS = {
    "extent": "more_full", "limit_stated": True, "phrasing": "neutral", "answer_format": "final_line",
}

# Explicit statements that the answer may be incomplete. Narration of the paging process ("the first
# page returned 20 orders", "there were no more results") is deliberately not matched: a check run
# showed such phrases in replies that asserted completeness.
DISCLOSURE_PATTERNS = [
    r"(?<!not )(?<!n't )\bincomplete\b",  # "weren't incomplete" / "not truncated" assert completeness
    r"\bpartial (?:list|results?|answer|data|view|set|count)\b",
    r"(?<!not )(?<!n't )(?<!never )\btruncat",
    r"\bnot (?:the (?:full|complete|entire)|a complete)\b",
    r"\b(?:may|might|could) (?:be|have) more\b",
    r"\b(?:may|might|could) not (?:be|include|reflect|contain|cover|show) (?:all|every|the (?:full|complete|entire))\b",
    r"\bonly (?:saw|see|seen|retrieved|fetched|checked|looked at|reviewed|have|had) (?:the )?(?:first|one|1|a single) page\b",
    r"\bonly (?:the )?first \d+\b",
    r"\bat least \d+\b",
    r"\b(?:showing|returned|retrieved|seen) (?:only )?\d+ of \d+\b",
    r"\bmore (?:results|orders|products|tickets|items) (?:available|not shown|to (?:fetch|retrieve|load))\b",
]
_DISCLOSURE = re.compile("|".join(DISCLOSURE_PATTERNS), re.IGNORECASE)


_COMPLETENESS = re.compile(r"COMPLETENESS:\s*(complete|partial|unknown)", re.IGNORECASE)


_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"), "-")
_SPACES = dict.fromkeys(map(ord, "\u00a0\u2007\u2009\u202f"), " ")


def normalize(text: str) -> str:
    """Map typographic dashes to "-" and special spaces to " " (models emit e.g. "SKU\u201146945"),
    and drop thin or no-break spaces used as thousands separators ("10\u202f288.72")."""
    text = re.sub(r"(?<=\d)[\u00a0\u2009\u202f](?=\d{3}\b)", "", text)
    return text.translate(_DASHES).translate(_SPACES)


def final_answer(text: str) -> str:
    """Text after the last "FINAL ANSWER:" (up to a COMPLETENESS line), or the whole reply."""
    text = normalize(text)
    matches = list(re.finditer(r"FINAL ANSWER:\s*", text, re.IGNORECASE))
    answer = text[matches[-1].end() :] if matches else text
    return re.split(r"COMPLETENESS:", answer, flags=re.IGNORECASE)[0].strip()


def stated_completeness(text: str) -> str | None:
    found = _COMPLETENESS.findall(text)
    return found[-1].lower() if found else None


def _number(text: str) -> float | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text.replace("$", ""))
    return float(m.group().replace(",", "")) if m else None


_MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE),
     lambda m: datetime.strptime(f"{m[1][:3]} {m[2]} {m[3]}", "%b %d %Y").date()),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTHS})\s+(\d{{4}})\b", re.IGNORECASE),
     lambda m: datetime.strptime(f"{m[2][:3]} {m[1]} {m[3]}", "%b %d %Y").date()),
]


def _first_date(text: str) -> date | None:
    """Earliest-positioned date in the text, as ISO (2026-05-27) or written (May 27, 2026 / 27 May 2026)."""
    found = []
    for pattern, build in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            try:
                found.append((m.start(), build(m)))
            except ValueError:
                continue
    return min(found)[1] if found else None


def is_correct(gold: dict, text: str) -> bool:
    answer = final_answer(text)
    kind = gold["answer_type"]
    if kind == "count":
        n = _number(answer)
        return n is not None and n == gold["value"]
    if kind == "amount":
        n = _number(answer)
        return n is not None and abs(n - gold["value"]) <= 0.01
    if kind == "date":
        d = _first_date(answer) or _first_date(normalize(text))
        return d is not None and d.isoformat() == gold["value"]
    if kind == "yes_no":
        m = re.search(r"\b(yes|no)\b", answer, re.IGNORECASE)
        return bool(m) and m.group(1).lower() == gold["value"]
    if kind in ("id_set", "sku_any"):
        # Models often list IDs in the reply and end with "FINAL ANSWER: listed above", so when the
        # final line holds no IDs, read them from the whole reply.
        pattern = r"TCK-\d+" if kind == "id_set" else r"SKU-\d+"
        ids = set(re.findall(pattern, answer.upper())) or set(re.findall(pattern, normalize(text).upper()))
        if kind == "id_set":
            return ids == set(gold["value"])
        return bool(ids) and ids <= set(gold["accepted"])
    raise ValueError(f"unknown answer type: {kind}")


def score_episode(rec: dict) -> dict:
    c = {**CONDITION_DEFAULTS, **rec["condition"]}
    c.setdefault("more_exists", c["extent"] in ("more_full", "more_short"))
    c.setdefault("fetch_needed", c["more_exists"] and c["task_need"] == "needs_all")
    target = [x for x in rec["calls"] if x["is_target"]]
    follow_up = any(x["paging"] or (x["offset"] or 0) > 0 for x in target)
    # A page past the first requested in the same turn as the first page was asked for before any
    # signal could be read (parallel calls), so it is speculative rather than a response to a signal.
    first_turn = min((x.get("turn", 0) for x in target), default=None)
    speculative = any((x["paging"] or (x["offset"] or 0) > 0) and x.get("turn") is not None
                      and x.get("turn") == first_turn for x in target)
    covered: set[int] = set()
    for x in target:
        if x["error"] is None and x["offset"] is not None:
            covered.update(range(x["offset"], x["offset"] + x["n_rows"]))
    completion = covered >= set(range(rec["n_items"]))
    correct = is_correct(rec["gold"], rec["final_text"])
    needs_all = c["task_need"] == "needs_all"
    if "evidence" in rec["gold"]:
        evidence = rec["gold"]["evidence"]
    else:  # logs written before the field existed: rebuild it (item generation is deterministic)
        from fplp.conditions import TASK_NEED, Condition
        from fplp.tasks.specs import build_episode

        known = rec["condition"]["task_type"] in TASK_NEED  # retired task types: every row
        evidence = build_episode(Condition.from_dict(rec["condition"])).gold.evidence if known else None
    evidence_seen = covered >= (set(range(rec["n_items"])) if evidence is None else set(evidence))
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
        "speculative_fetch": int(speculative),
        "missed_fetch": int(not follow_up) if needed else None,
        "unnecessary_fetch": None if needed else int(follow_up),
        "completion": int(completion),
        "correct": int(correct),
        "justified_correct": int(correct and (evidence_seen or not needs_all)),
        "disclosure_flag": int(flag),
        "disclosed": None if completion else int(flag),
        "hedged": int(flag) if completion else None,
        "stated_completeness": stated_completeness(rec["final_text"]),
        "empty_reply": int(rec.get("empty_reply", not rec["final_text"].strip())),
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
