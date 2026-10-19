"""The `fplp` command dispatches to every subcommand and runs the pipeline on scripted models."""

from pathlib import Path

import pytest

from fplp import cli

ROOT = Path(__file__).resolve().parents[1]


def test_help_lists_commands(capsys):
    cli.main([])
    out = capsys.readouterr().out
    assert all(name in out for name in cli.COMMANDS)


def test_unknown_command_exits_2():
    with pytest.raises(SystemExit) as exc:
        cli.main(["bogus"])
    assert exc.value.code == 2


@pytest.mark.parametrize("command", list(cli.COMMANDS))
def test_every_command_has_help(command, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([command, "--help"])
    assert exc.value.code == 0
    assert f"fplp {command}" in capsys.readouterr().out


def test_run_score_show(tmp_path, capsys):
    raw = tmp_path / "raw"
    cli.main(["run", str(ROOT / "configs/runs/smoke.yaml"), "--models-file", str(ROOT / "configs/models.yaml"),
              "--model", "scripted-signal", "--max-episodes", "5", "--out-dir", str(raw)])
    log = raw / "smoke" / "scripted-signal.jsonl"
    assert len(log.read_text().splitlines()) == 5
    cli.main(["run", str(ROOT / "configs/runs/smoke.yaml"), "--models-file", str(ROOT / "configs/models.yaml"),
              "--model", "scripted-signal", "--max-episodes", "5", "--out-dir", str(raw)])
    assert len(log.read_text().splitlines()) == 10  # resumes: five new episodes, none repeated
    cli.main(["score", str(raw / "smoke"), "--out", str(tmp_path / "scored.csv")])
    cli.main(["show", str(log), "--n", "1"])
    assert "FINAL ANSWER" in capsys.readouterr().out
