"""The spending guard: estimates, refusal without a cap or confirmation, and the hard cap. No network."""

import json
from pathlib import Path

import pytest

from fplp import cli
from fplp.budget import DEFAULT_TOKENS, Budget, plan_model

PRICED = {"price_in": 1.0, "price_out": 2.0}  # USD per million tokens


def write(tmp_path, models, config_extra=""):
    (tmp_path / "models.yaml").write_text("models:\n" + "".join(f"  - {m}\n" for m in models))
    cfg = tmp_path / "run.yaml"
    cfg.write_text("name: run\nsignal_forms: [none]\ntask_need: [needs_all]\nitems_per_cell: 10\n" + config_extra)
    return cfg


def run(tmp_path, cfg, *extra):
    cli.main(["run", str(cfg), "--models-file", str(tmp_path / "models.yaml"), "--out-dir", str(tmp_path / "raw"),
              "--env-file", str(tmp_path / "none.env"), "--workers", "1", *extra])


def test_budget_reservations_respect_the_cap():
    b = Budget(cap=1.0)
    assert b.reserve(0.6) and not b.reserve(0.6)   # reservations count against the cap
    b.settle(0.6, 0.2)
    assert b.reserve(0.6) and b.spent == pytest.approx(0.2)
    assert Budget(cap=None).reserve(1e9)          # no cap for free runs


def test_plan_uses_logged_tokens_or_a_high_default(tmp_path):
    entry = {"name": "m", "provider": "openai_compatible", "model_id": "x", **PRICED}
    plan = plan_model(entry, 10, tmp_path)
    assert plan.paid and plan.per_episode == pytest.approx(DEFAULT_TOKENS[0] / 1e6 + DEFAULT_TOKENS[1] * 2 / 1e6)
    (tmp_path / "r").mkdir()
    (tmp_path / "r" / "m.jsonl").write_text(json.dumps({"tokens_in": 1000, "tokens_out": 100}) + "\n")
    assert plan_model(entry, 10, tmp_path).per_episode == pytest.approx(0.0012)
    assert not plan_model({"name": "s", "provider": "scripted"}, 10, tmp_path).paid


PAID = "{name: paid, provider: openai_compatible, model_id: x, base_url: 'http://127.0.0.1:9', price_in: 1.0, price_out: 2.0}"


def test_paid_run_refused_without_a_cap(tmp_path, capsys):
    cfg = write(tmp_path, [PAID])
    with pytest.raises(SystemExit) as exc:
        run(tmp_path, cfg, "--model", "paid")
    assert "Nothing was sent" in str(exc.value) and "--max-cost" in str(exc.value)
    assert "estimated spend" in capsys.readouterr().out
    assert not (tmp_path / "raw" / "run").exists()


def test_paid_run_refused_without_confirmation(tmp_path):
    cfg = write(tmp_path, [PAID])
    with pytest.raises(SystemExit) as exc:
        run(tmp_path, cfg, "--model", "paid", "--max-cost", "5")
    assert "Not confirmed" in str(exc.value)
    assert not (tmp_path / "raw" / "run").exists()


def test_paid_run_refused_without_prices(tmp_path):
    cfg = write(tmp_path, ["{name: unpriced, provider: openai_compatible, model_id: x}"])
    with pytest.raises(SystemExit) as exc:
        run(tmp_path, cfg, "--model", "unpriced", "--max-cost", "5", "--yes")
    assert "without prices" in str(exc.value)


def test_cap_stops_new_episodes(tmp_path, monkeypatch, capsys):
    def fake_episode(client, spec, max_tool_calls):
        return {"tokens_in": 10_000, "tokens_out": 1_000, "empty_reply": False}  # $0.012 each

    monkeypatch.setattr("fplp.run.run_episode", fake_episode)
    cfg = write(tmp_path, ["{name: s, provider: scripted, policy: follow_all, price_in: 1.0, price_out: 2.0}"])
    run(tmp_path, cfg, "--model", "s", "--max-cost", "0.1", "--yes")
    written = len((tmp_path / "raw" / "run" / "s.jsonl").read_text().splitlines())
    out = capsys.readouterr().out
    assert 0 < written < 10 and "STOPPED at the spending cap" in out
    ledger = [json.loads(line) for line in Path(tmp_path / "spend-ledger.jsonl").read_text().splitlines()]
    assert ledger[0]["episodes"] == written and ledger[0]["cost"] <= 0.1 and ledger[0]["cap"] == 0.1


def test_failed_episode_is_charged_its_reservation(tmp_path, monkeypatch):
    def failing(client, spec, max_tool_calls):
        raise RuntimeError("provider error")

    monkeypatch.setattr("fplp.run.run_episode", failing)
    cfg = write(tmp_path, ["{name: s, provider: scripted, policy: follow_all, price_in: 1.0, price_out: 2.0}"])
    run(tmp_path, cfg, "--model", "s", "--max-cost", "0.1", "--yes")
    errors = (tmp_path / "raw" / "run" / "s.errors.jsonl").read_text().splitlines()
    assert 0 < len(errors) < 10  # failures used up the cap, so the remaining episodes never started


def test_free_runs_need_no_cap(tmp_path):
    cfg = write(tmp_path, ["{name: s, provider: scripted, policy: follow_all}"])
    run(tmp_path, cfg, "--model", "s")
    assert len((tmp_path / "raw" / "run" / "s.jsonl").read_text().splitlines()) == 10


def test_interrupt_cancels_queued_episodes_and_records_spend(tmp_path, monkeypatch, capsys):
    import time

    import fplp.run as run_module
    from fplp.episode import run_episode as real

    calls = []

    def slow(client, spec, max_tool_calls):
        calls.append(1)
        time.sleep(0.05)  # long enough that the third episode is still running at the interrupt
        return real(client, spec, max_tool_calls=max_tool_calls)

    real_as_completed = run_module.as_completed

    def ctrl_c_after_two(fs):  # Ctrl-C reaches the main thread while it waits for results
        it = real_as_completed(fs)
        yield next(it)
        yield next(it)
        raise KeyboardInterrupt

    monkeypatch.setattr("fplp.run.run_episode", slow)
    monkeypatch.setattr("fplp.run.as_completed", ctrl_c_after_two)
    cfg = write(tmp_path, ["{name: s, provider: scripted, policy: follow_all, price_in: 1.0, price_out: 2.0}"])
    with pytest.raises(SystemExit) as exc:
        run(tmp_path, cfg, "--model", "s", "--max-cost", "5", "--yes")
    assert exc.value.code == 130
    assert len(calls) == 3                                   # nothing started after the interrupt
    written = (tmp_path / "raw" / "run" / "s.jsonl").read_text().splitlines()
    assert len(written) == 3 and "INTERRUPTED" in capsys.readouterr().out   # the running one was kept
    ledger = [json.loads(x) for x in (tmp_path / "spend-ledger.jsonl").read_text().splitlines()]
    assert ledger[-1]["interrupted"] and ledger[-1]["episodes"] == 3 and ledger[-1]["skipped"] == 7


def test_truncated_error_line_does_not_stop_a_run(tmp_path):
    cfg = write(tmp_path, ["{name: s, provider: scripted, policy: follow_all}"])
    (tmp_path / "raw" / "run").mkdir(parents=True)
    (tmp_path / "raw" / "run" / "s.errors.jsonl").write_text('{"episode_id": "x"}\n{"episode_id": "y", "trace')
    run(tmp_path, cfg, "--model", "s")
    assert len((tmp_path / "raw" / "run" / "s.jsonl").read_text().splitlines()) == 10
    assert (tmp_path / "raw" / "run" / "s.errors.jsonl").read_text() == '{"episode_id": "x"}\n'
