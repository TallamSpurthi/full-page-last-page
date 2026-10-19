"""The analysis commands run on simulated data and recover a known effect."""

import pandas as pd

from fplp.analysis import disclosure, figure, go_no_go, model, power, rates
from fplp.analysis.go_no_go import compare, verdict
from fplp.analysis.simulate import parse_rates, simulate

FORMS = ["none", "has_more", "next_cursor", "nl_note_json"]


def test_go_no_go_detects_large_effect_and_ignores_null():
    big = parse_rates("none=0.1,has_more=0.6,next_cursor=0.6,nl_note_json=0.6")
    table = compare(simulate(FORMS, ["a", "b"], 80, big, seed=1), n_boot=300)
    assert verdict(table, "difference", 2)[0] and verdict(table, "difference_holm", 2)[0]

    null = parse_rates("none=0.3,has_more=0.3,next_cursor=0.3,nl_note_json=0.3")
    table = compare(simulate(FORMS, ["a", "b"], 80, null, seed=1), n_boot=300)
    assert not verdict(table, "difference", 2)[0]


def test_commands_run_end_to_end(tmp_path):
    sim = tmp_path / "sim.csv"
    simulate([*FORMS, "cursor_plus_note"], ["a", "b", "c"], 30, seed=2).to_csv(sim, index=False)
    rates.main([str(sim), "--out", str(tmp_path / "rates.csv"), "--n-boot", "200"])
    go_no_go.main([str(sim), "--n-boot", "200", "--out", str(tmp_path / "gng.csv")])
    model.main([str(sim), "--spec", "fixed", "--out", str(tmp_path / "fixed.csv")])
    model.main([str(sim), "--spec", "mixed", "--out", str(tmp_path / "mixed.csv")])
    figure.main([str(sim), "--out", str(tmp_path / "fig"), "--n-boot", "200"])
    assert (tmp_path / "fig.pdf").exists() and (tmp_path / "fig.png").exists()
    coef = pd.read_csv(tmp_path / "fixed.csv")
    main_effect = coef.loc[coef["term"].str.endswith("[T.nl_note_json]"), "estimate"]
    assert len(main_effect) == 1 and main_effect.iloc[0] > 0


def test_power_runs(capsys):
    power.main(["--items", "20", "--sims", "3", "--n-boot", "50"])
    assert "items_per_cell" in capsys.readouterr().out


def test_disclosure_module_imports():
    assert callable(disclosure.main)
