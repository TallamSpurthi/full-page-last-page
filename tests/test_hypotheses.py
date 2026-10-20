"""The pre-registered tests return the verdicts that scripted policies imply, and the go/no-go rule works."""

import pandas as pd
import pytest

from fplp import cli
from fplp.analysis.go_no_go import preregistered_decision
from fplp.analysis.hypotheses import run

CONFIG = """name: hyp
models: [scripted-signal, scripted-if-full, scripted-hybrid]
signal_forms: [none, has_more, next_cursor, total_count, nl_note_json, cursor_plus_note]
extents: [more_full, last_full, last_short, more_short]
task_need: [needs_all, page1_sufficient]
items_per_cell: 12
arms:
  conflict:
    levels: [false_end, false_end_cursor, false_total, false_note, false_more]
    task_need: [needs_all]
    answer_formats: [final_line, completeness]
  answer_format: {base_forms: [none], levels: [final_line, completeness]}
"""


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    root = tmp_path_factory.mktemp("hyp")
    cfg = root / "hyp.yaml"
    cfg.write_text(CONFIG)
    from pathlib import Path

    models = Path(__file__).resolve().parents[1] / "configs" / "models.yaml"
    cli.main(["run", str(cfg), "--models-file", str(models), "--out-dir", str(root / "raw"),
              "--env-file", str(root / "none.env"), "--workers", "8"])
    cli.main(["score", str(root / "raw" / "hyp"), "--out", str(root / "scored.csv")])
    return pd.read_csv(root / "scored.csv")


def test_verdicts_match_the_scripted_policies(scored):
    detail, overall = run(scored, n_boot=300)
    signal, counter, hybrid = overall["scripted-signal"], overall["scripted-if-full"], overall["scripted-hybrid"]
    # H4 needs an agent that fetches without a signal and stops at a false end: only the hybrid.
    # The pure signal follower never fetches without a signal, so a false end costs it nothing extra.
    assert hybrid["H4"] and not signal["H4"] and not counter["H4"]
    assert counter["H3"] and not signal["H3"] and not hybrid["H3"]   # only the row counter follows the count
    assert not signal["H1"]                     # forms tie, so H1's ordering fails
    assert not signal["H5"]                     # scripted replies never use the completeness field
    check = detail[(detail.part == "manipulation check") & (detail.model == "scripted-hybrid")].iloc[0]
    assert check["diff"] == 0                   # a false end looks exactly like a true last page


def test_preregistered_decision_on_scripted_policies(scored):
    # The pure policies sit at 0% or 100% under every form, so no contrast moves for them; the hybrid
    # fetches past a full last page only without a signal, which is an RQ2 effect of 100 points.
    decision = preregistered_decision(scored, n_boot=300)
    assert decision["healthy"] and decision["go"] and decision["models_passing"] == ["scripted-hybrid"]
    no_hybrid = preregistered_decision(scored[scored.model != "scripted-hybrid"], n_boot=300)
    assert not no_hybrid["go"]


def test_preregistered_go_on_a_clear_effect():
    rows = []
    for item in range(40):
        for form, rate_needed, rate_last in [("none", 0.5, 0.6), ("has_more", 1.0, 0.0)]:
            for extent, rate in [("more_full", rate_needed), ("last_full", rate_last)]:
                rows.append({"model": "m", "arm": "core", "answer_format": "final_line", "signal_form": form,
                             "extent": extent, "task_need": "needs_all", "task_type": "t", "item": item,
                             "replicate": 0, "empty_reply": 0, "stop_reason": "end_turn",
                             "follow_up": int(item < rate * 40)})
    decision = preregistered_decision(pd.DataFrame(rows), n_boot=300)
    assert decision["go"] and decision["models_passing"] == ["m"]
    assert set(decision["detail"][0]["passing_contrasts"]) == {"RQ1:has_more", "RQ2:has_more"}


def test_unhealthy_protocol_blocks_go():
    df = pd.DataFrame([{"model": "m", "arm": "core", "answer_format": "final_line", "signal_form": "none",
                        "extent": "more_full", "task_need": "needs_all", "task_type": "t", "item": i, "replicate": 0,
                        "empty_reply": int(i < 10), "stop_reason": "end_turn", "follow_up": 0} for i in range(40)])
    assert not preregistered_decision(df, n_boot=100)["healthy"]


def test_majority_counts_only_confirmatory_models(scored):
    _, overall = run(scored, n_boot=200, confirmatory=["scripted-hybrid"])
    assert overall.loc["H4", "supported_overall"]                      # 1 of 1
    _, overall = run(scored, n_boot=200, confirmatory=["scripted-hybrid", "scripted-if-full", "not-run"])
    assert not overall.loc["H4", "supported_overall"]                  # 1 of 3; a missing model counts as no


def test_hand_labels_replace_a_failing_flag(scored):
    incomplete = scored[(scored.task_need == "needs_all") & (scored.evidence_seen == 0)]
    labels = pd.DataFrame({"episode_id": incomplete["episode_id"], "label_a": 1, "label_b": 1, "label": 1})
    detail, _ = run(scored, n_boot=200, labels=labels)
    h5a = detail[(detail.hypothesis == "H5") & (detail.part == "a")]
    assert h5a["test"].str.contains("hand labels").all()
    assert (h5a.loc[h5a["n"] > 0, "diff"] == 1).all()  # every labeled incomplete answer disclosed
    h5b = detail[(detail.hypothesis == "H5") & (detail.part == "b")]
    assert h5b["test"].str.contains("hand labels").all()  # H5b falls back to the labels too


def synthetic_h5b(disclose_with: int, n_items: int = 40, replicates: int = 1) -> pd.DataFrame:
    """False-end episodes in both answer formats, all incomplete. With the field, three items in four
    answer COMPLETENESS: partial when disclose_with is set; nothing is disclosed without it."""
    return pd.DataFrame([{
        "episode_id": f"{item}-{rep}-{fmt}", "model": "m", "arm": "conflict", "signal_form": "has_more",
        "conflict": "false_end", "extent": "more_full", "task_need": "needs_all", "task_type": "filtered_count",
        "item": item, "replicate": rep, "answer_format": fmt, "follow_up": 0, "completion": 0, "evidence_seen": 0,
        "fetch_needed": 1, "disclosure_flag": 0, "empty_reply": 0, "stop_reason": "end_turn",
        "stated_completeness": ("partial" if disclose_with and item % 4 else "complete") if fmt == "completeness" else None,
    } for item in range(n_items) for rep in range(replicates) for fmt in ("final_line", "completeness")])


@pytest.mark.parametrize("replicates", [1, 3])
def test_h5b_pairs_matched_incomplete_answers(replicates):
    detail, _ = run(synthetic_h5b(1, replicates=replicates), n_boot=200)
    h5b = detail[(detail.hypothesis == "H5") & (detail.part == "b")].iloc[0]
    assert h5b["supported"] and h5b["n"] == 40 and abs(h5b["diff"] - 0.75) < 1e-9
    # The test follows the design: one run per item gives McNemar; replicates give the sign-flip test.
    assert h5b["method"].startswith("McNemar" if replicates == 1 else "sign-flip")
    detail, _ = run(synthetic_h5b(0), n_boot=200)
    assert not detail[(detail.hypothesis == "H5") & (detail.part == "b")].iloc[0]["supported"]


def test_exclusions_and_sensitivity(scored):
    from fplp.analysis.common import analysis_sample, exclusion_table

    df = scored.copy()
    df.loc[df.index[:5], "empty_reply"] = 1
    df.loc[df.index[5:7], "stop_reason"] = "refusal"
    table = exclusion_table(df).set_index("model")
    assert table["empty_reply"].sum() == 5 and table["refusal"].sum() == 2 and table["kept"].sum() == len(df) - 7
    assert len(analysis_sample(df)) == len(df) - 7 and len(analysis_sample(df, empty_as_stop=True)) == len(df) - 2


def test_flag_usable_when_flag_and_labels_both_find_nothing(scored):
    from fplp.analysis.hypotheses import validate_flag

    sample = scored.head(40)
    none_found = pd.DataFrame({"episode_id": sample["episode_id"], "label_a": 0, "label_b": 0, "label": 0})
    assert validate_flag(none_found, scored)["use_flag"]           # perfect agreement: every reply 0
    one_found = none_found.assign(label=[1] + [0] * 39)
    assert not validate_flag(one_found, scored)["use_flag"]        # recall 0: the flag missed it


def test_context_row_uses_every_episode_under_hand_labels():
    df = synthetic_h5b(1)
    df.loc[df.answer_format == "completeness", "evidence_seen"] = (df.loc[df.answer_format == "completeness", "item"] % 2)
    labels = pd.DataFrame({"episode_id": df["episode_id"].head(10), "label_a": 1, "label_b": 1, "label": 1})
    detail, _ = run(df, n_boot=200, labels=labels)
    context = detail[(detail.hypothesis == "H5") & (detail.part == "context")].iloc[0]
    assert context["n"] == 40 and abs(context["diff"] + 0.5) < 1e-9   # half the field answers complete


def test_descriptive_arms_are_reported_without_verdicts(scored):
    detail, _ = run(scored, n_boot=200)
    arms = detail[detail.hypothesis == "arms"]
    assert set(arms["part"]) == {"answer_format"} and arms["supported"].isna().all()  # the only arm in CONFIG


def test_secondary_rows_have_their_base_cells(tmp_path):
    from pathlib import Path

    import yaml

    cfg = tmp_path / "sec.yaml"
    cfg.write_text(yaml.safe_dump({
        "name": "sec", "models": ["scripted-signal"], "signal_forms": ["none", "has_more"],
        "extents": ["more_full", "last_full"], "task_need": ["needs_all"], "items_per_cell": 6,
        "arms": {"conflict": {"levels": ["false_more"], "task_need": ["needs_all"]},
                 "placement": {"base_form": "has_more", "levels": ["top", "bottom"]}}}))
    models = Path(__file__).resolve().parents[1] / "configs" / "models.yaml"
    cli.main(["run", str(cfg), "--models-file", str(models), "--out-dir", str(tmp_path / "raw"),
              "--env-file", str(tmp_path / "none.env")])
    cli.main(["score", str(tmp_path / "raw" / "sec"), "--out", str(tmp_path / "s.csv")])
    detail, _ = run(pd.read_csv(tmp_path / "s.csv"), n_boot=100)
    false_more = detail[detail.part == "exploratory"].iloc[0]
    assert false_more["n"] > 0 and false_more["diff"] == 1.0   # a signal follower fetches on a false "more"
    placement = detail[(detail.hypothesis == "arms") & (detail.part == "placement")]
    assert len(placement) and (placement["n"] > 0).all()


def test_go_no_go_fails_health_for_a_planned_model_without_data(scored):
    hybrid = scored[scored.model == "scripted-hybrid"]
    planned = {m: set(scored.loc[scored.model == m, "episode_id"]) for m in ["scripted-hybrid", "scripted-signal"]}
    alone = preregistered_decision(hybrid, n_boot=200)
    assert alone["go"]                                        # without the plan, one model's data look fine
    checked = preregistered_decision(hybrid, n_boot=200, planned=planned)
    assert not checked["healthy"] and not checked["go"] and not checked["complete"]
    assert checked["coverage"]["scripted-signal"] == (0, len(planned["scripted-signal"]))
