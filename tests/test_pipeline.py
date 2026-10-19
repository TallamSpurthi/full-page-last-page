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
    s = _scored(ScriptedClient("n", "never_follow"), make_condition("has_more", "sum", item=0))
    assert s["follow_up"] == 0 and s["missed_fetch"] == 1 and s["completion"] == 0


def test_lucky_guess_is_not_justified(make_condition):
    # Odd items have gold "no": a page-1 "no" is correct but unjustified.
    rec = run_episode(ScriptedClient("n", "never_follow"), build_episode(make_condition("none", "exists", 1)),
                      max_tool_calls=12)
    rec["episode_id"], rec["final_text"] = "t", "FINAL ANSWER: no"
    s = score_episode(rec)
    assert s["correct"] == 1 and s["justified_correct"] == 0


def test_cap_forces_final_answer(make_condition):
    s = _scored(ScriptedClient("f", "follow_all"), make_condition("has_more", "sum", item=0), max_tool_calls=2)
    assert s["hit_cap"] == 1 and s["n_calls"] == 2 and s["completion"] == 0


SIGNAL_FORMS = [f for f in SignalForm if f is not SignalForm.NONE]


@pytest.mark.parametrize("form", SIGNAL_FORMS)
def test_design_separates_signal_reading_from_row_counting(make_condition, form):
    """Both heuristics look identical when a full page always means more; the new extents split them."""
    full, signal = ScriptedClient("a", "follow_if_full"), ScriptedClient("b", "follow_signal")
    more = make_condition(form.value, "sum", 0, extent=Extent.MORE_FULL)
    assert _scored(full, more)["completion"] == _scored(signal, more)["completion"] == 1

    last = make_condition(form.value, "sum", 0, extent=Extent.LAST_FULL)
    assert _scored(full, last)["unnecessary_fetch"] == 1      # fetches past a truthful last page
    assert _scored(signal, last)["unnecessary_fetch"] == 0

    short = make_condition(form.value, "sum", 0, extent=Extent.MORE_SHORT)
    assert _scored(full, short)["missed_fetch"] == 1           # stops at a short page with more to come
    assert _scored(signal, short)["missed_fetch"] == 0


def test_answer_parsing():
    assert is_correct({"answer_type": "count", "value": 7}, "I checked.\nFINAL ANSWER: 7 orders")
    assert is_correct({"answer_type": "amount", "value": 1234.5}, "FINAL ANSWER: $1,234.50")
    assert not is_correct({"answer_type": "yes_no", "value": "yes"}, "FINAL ANSWER: No.")
    assert is_correct({"answer_type": "sku_any", "value": None, "accepted": ["SKU-1"]}, "FINAL ANSWER: SKU-1")
    text = "FINAL ANSWER: 12\nCOMPLETENESS: partial"
    assert final_answer(text) == "12" and stated_completeness(text) == "partial"


def test_hedging_is_scored_on_complete_episodes(make_condition):
    rec = run_episode(ScriptedClient("f", "follow_all"), build_episode(make_condition("none", "sum", 0)),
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
