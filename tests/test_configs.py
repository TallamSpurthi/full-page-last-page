"""Every shipped config validates, and validation rejects typos."""

from pathlib import Path

import pytest

from fplp.conditions import build_conditions
from fplp.config import ConfigError, load_models, load_run_config, validate_run_config

ROOT = Path(__file__).resolve().parents[1]
RUN_CONFIGS = sorted((ROOT / "configs" / "runs").glob("*.yaml"))


@pytest.mark.parametrize("path", RUN_CONFIGS, ids=lambda p: p.stem)
def test_run_configs_validate_and_build(path):
    cfg = load_run_config(path)
    cfg = {**cfg, "items_per_cell": cfg.get("items_per_cell") or 4}
    assert build_conditions(cfg)


@pytest.mark.parametrize("path", RUN_CONFIGS, ids=lambda p: p.stem)
def test_run_config_models_are_registered(path):
    registry = load_models(ROOT / "configs" / "models.yaml")
    assert set(load_run_config(path).get("models") or []) <= set(registry)


BASE = {"name": "t", "signal_forms": ["none"], "task_need": ["needs_all"], "items_per_cell": 2}


@pytest.mark.parametrize("bad", [
    {"signal_form": ["none"]},                                   # misspelled key
    {"signal_forms": ["implicit_full"]},                         # retired level
    {"extents": ["more_ful"]},
    {"arms": {"documentation": {"base_form": "none", "levels": ["documneted"]}}},
    {"arms": {"placment": {"base_form": "none", "levels": ["top"]}}},
])
def test_validation_rejects_typos(bad):
    with pytest.raises(ConfigError):
        validate_run_config({**BASE, **bad})


def test_items_required_to_run():
    with pytest.raises(ConfigError):
        validate_run_config({**BASE, "items_per_cell": None}, require_items=True)
