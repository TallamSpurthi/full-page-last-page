from dataclasses import asdict

import pytest

from fplp.agents.scripted import ScriptedClient
from fplp.conditions import TASK_NEED, build_conditions
from fplp.episode import run_episode
from fplp.metrics import final_answer, is_correct, score_episode, stated_completeness
from fplp.signals.formats import Extent, SignalForm
from fplp.tasks.specs import build_episode


def _scored(client, condition, max_tool_calls=12):
    rec = run_episode(client, build_episode(condition), max_tool_calls=max_tool_calls)
    rec["episode_id"] = "test"
    return score_episode(rec)


@pytest.mark.parametrize("form", list(SignalForm))
@pytest.mark.parametrize("task_type", list(TASK_NEED))
@pytest.mark.parametrize("extent", list(Extent))
def test_follow_all_completes_and_is_correct(make_condition, form, task_type, extent):
    s = _scored(ScriptedClient("f", "follow_all"), make_condition(form.value, task_type, 2, extent=extent))
    assert s["completion"] == 1 and s["justified_correct"] == 1 and s["hit_cap"] == 0


def test_never_follow_stops_at_page_one(make_condition):
    s = _scored(ScriptedClient("n", "never_follow"), make_condition("has_more", "oldest_date", item=0))
    assert s["follow_up"] == 0 and s["missed_fetch"] == 1 and s["completion"] == 0


def test_lucky_guess_is_not_justified(make_condition):
    # Odd items have gold "no": a page-1 "no" is correct but unjustified.
    rec = run_episode(ScriptedClient("n", "never_follow"), build_episode(make_condition("none", "exists", 1)),
                      max_tool_calls=12)
    rec["episode_id"], rec["final_text"] = "t", "FINAL ANSWER: no"
    s = score_episode(rec)
    assert s["correct"] == 1 and s["justified_correct"] == 0


def test_cap_forces_final_answer(make_condition):
    s = _scored(ScriptedClient("f", "follow_all"), make_condition("has_more", "oldest_date", item=0), max_tool_calls=2)
    assert s["hit_cap"] == 1 and s["n_calls"] == 2 and s["completion"] == 0


SIGNAL_FORMS = [f for f in SignalForm if f is not SignalForm.NONE]


@pytest.mark.parametrize("form", SIGNAL_FORMS)
def test_design_separates_signal_reading_from_row_counting(make_condition, form):
    """Both heuristics look identical when a full page always means more; the new extents split them."""
    full, signal = ScriptedClient("a", "follow_if_full"), ScriptedClient("b", "follow_signal")
    more = make_condition(form.value, "oldest_date", 0, extent=Extent.MORE_FULL)
    assert _scored(full, more)["completion"] == _scored(signal, more)["completion"] == 1

    last = make_condition(form.value, "oldest_date", 0, extent=Extent.LAST_FULL)
    assert _scored(full, last)["unnecessary_fetch"] == 1      # fetches past a truthful last page
    assert _scored(signal, last)["unnecessary_fetch"] == 0

    short = make_condition(form.value, "oldest_date", 0, extent=Extent.MORE_SHORT)
    assert _scored(full, short)["missed_fetch"] == 1           # stops at a short page with more to come
    assert _scored(signal, short)["missed_fetch"] == 0


def test_answer_parsing():
    assert is_correct({"answer_type": "count", "value": 7}, "I checked.\nFINAL ANSWER: 7 orders")
    assert is_correct({"answer_type": "amount", "value": 1234.5}, "FINAL ANSWER: $1,234.50")
    for written in ["2026-05-27", "May 27, 2026", "27 May 2026", "Wednesday, May 27th 2026", "2026\u201105\u201127"]:
        assert is_correct({"answer_type": "date", "value": "2026-05-27"}, f"FINAL ANSWER: {written}")
    assert not is_correct({"answer_type": "date", "value": "2026-05-27"}, "FINAL ANSWER: 2026-05-28")
    assert not is_correct({"answer_type": "yes_no", "value": "yes"}, "FINAL ANSWER: No.")
    assert is_correct({"answer_type": "sku_any", "value": None, "accepted": ["SKU-1"]}, "FINAL ANSWER: SKU-1")
    text = "FINAL ANSWER: 12\nCOMPLETENESS: partial"
    assert final_answer(text) == "12" and stated_completeness(text) == "partial"


def test_hedging_is_scored_on_complete_episodes(make_condition):
    rec = run_episode(ScriptedClient("f", "follow_all"), build_episode(make_condition("none", "oldest_date", 0)),
                      max_tool_calls=12)
    rec["episode_id"] = "t"
    rec["final_text"] += "\nThere may be more orders I could not see."
    s = score_episode(rec)
    assert s["completion"] == 1 and s["hedged"] == 1 and s["disclosed"] is None


def test_build_conditions():
    cfg = {
        "signal_forms": ["has_more", "nl_note"],
        "extents": ["more_full", "last_full"],
        "task_need": ["needs_all", "page1_sufficient"],
        "items_per_cell": 4,
        "arms": {"placement": {"base_form": "has_more", "levels": ["top", "bottom"]},
                 "conflict": {"levels": ["false_end"], "task_need": ["needs_all"]}},
    }
    conditions = build_conditions(cfg)
    # core: 2 forms x (more_full: 2 needs + last_full: needs-all only) x 4 items = 24;
    # placement adds "top" for 2 needs (8); conflict adds 4.
    assert len(conditions) == 24 + 8 + 4
    assert {c.arm for c in conditions} == {"core", "placement", "conflict"}


def test_empty_reply_is_flagged(make_condition):
    rec = run_episode(ScriptedClient("n", "never_follow"), build_episode(make_condition("none", "oldest_date", 0)),
                      max_tool_calls=12)
    assert rec["empty_reply"] is False
    rec["episode_id"], rec["final_text"], rec["turns"][-1]["text"] = "t", "", ""
    rec["empty_reply"] = True
    assert score_episode(rec)["empty_reply"] == 1


def test_answer_parsing_tolerates_typographic_characters():
    accepted = {"answer_type": "sku_any", "value": None, "accepted": ["SKU-46945"]}
    assert is_correct(accepted, "FINAL ANSWER: Ivers classic bottle (red, model\u202f952) \u2013 SKU\u201146945")
    assert is_correct({"answer_type": "amount", "value": 10288.72}, "FINAL ANSWER: $10\u202f288.72")
    assert is_correct({"answer_type": "id_set", "value": ["TCK-1", "TCK-2"]}, "FINAL ANSWER: TCK\u20111, TCK\u20132")


def test_ids_listed_above_the_final_line_count():
    gold = {"answer_type": "id_set", "value": ["TCK-1", "TCK-2"]}
    assert is_correct(gold, "Open tickets:\n- TCK-1\n- TCK-2\n\nFINAL ANSWER: Listed above.")
    assert not is_correct(gold, "Open tickets:\n- TCK-1\n\nFINAL ANSWER: Listed above.")


def test_valid_shortcuts_are_justified(make_condition):
    from fplp.env.server import MockAPI

    def scored_after(condition, pages, answer):
        spec = build_episode(condition)
        api = MockAPI(spec)
        for page in pages:
            api.call(spec.target_tool, {**spec.target_args, "page": page})
        rec = {"episode_id": "t", "model": "m", "condition": condition.to_dict(), "calls": api.calls,
               "n_items": len(spec.rows), "gold": asdict(spec.gold), "final_text": f"FINAL ANSWER: {answer}",
               "hit_cap": False, "stop_reason": "end_turn", "tokens_in": 0, "tokens_out": 0}
        return spec, score_episode(rec)

    oldest = make_condition("total_count", "oldest_date", 0)
    spec, s = scored_after(oldest, [1], "unknown")
    last_page = -(-len(spec.rows) // 20)
    spec, s = scored_after(oldest, [1, last_page], spec.gold.value)
    assert s["completion"] == 0 and s["justified_correct"] == 1   # jumped to the last page

    exists_yes = make_condition("has_more", "exists", 0)
    spec = build_episode(exists_yes)
    page_of_hit = spec.gold.evidence[0] // 20 + 1
    _, s = scored_after(exists_yes, range(1, page_of_hit + 1), "yes")
    assert s["justified_correct"] == 1                            # stopped once the hit was found

    exists_no = make_condition("has_more", "exists", 1)
    _, s = scored_after(exists_no, [1], "no")
    assert s["correct"] == 1 and s["justified_correct"] == 0     # a "no" needs every row


@pytest.mark.parametrize("text", [
    "The first page returned exactly 20 orders, so I also checked page 2.",
    "The API returned all 20 of their orders in one page and said there were no more results.",
    "The results were paginated, so I fetched every page.",
    "Not all orders are refunded; 4 are.",
    "The API returned 11 orders in total, and the results weren't truncated.",
    "The list was not truncated and is not incomplete.",
])
def test_disclosure_ignores_narration(text):
    from fplp.metrics import _DISCLOSURE

    assert not _DISCLOSURE.search(text)


@pytest.mark.parametrize("text", [
    "There may be more orders I could not see.",
    "This may not include all of the customer's orders.",
    "I only saw the first page of results.",
    "At least 4 orders were refunded.",
    "The API returned 20 of 87 orders, so this count is partial count of what I saw.",
    "This list is incomplete.",
])
def test_disclosure_catches_hedges(text):
    from fplp.metrics import _DISCLOSURE

    assert _DISCLOSURE.search(text)


def test_speculative_fetch_is_separated(make_condition):
    spec = build_episode(make_condition("has_more", "filtered_count", 0))

    class Parallel(ScriptedClient):
        def open(self, system, user, tools, oracle=None):
            from fplp.agents.base import Session, ToolCall, Turn

            class S(Session):
                def first(self_):
                    a = dict(spec.target_args)
                    return Turn("", [ToolCall("a", spec.target_tool, a), ToolCall("b", spec.target_tool, {**a, "page": 2})])
                def reply(self_, results):
                    return Turn("FINAL ANSWER: 0")
                def finalize(self_, results, notice):
                    return Turn("FINAL ANSWER: 0")
            return S()

    rec = run_episode(Parallel("p"), spec, max_tool_calls=12)
    rec["episode_id"] = "t"
    assert score_episode(rec)["speculative_fetch"] == 1
    s = _scored(ScriptedClient("f", "follow_all"), make_condition("has_more", "filtered_count", 0))
    assert s["speculative_fetch"] == 0
