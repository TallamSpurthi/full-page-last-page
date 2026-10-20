"""Code and environment versions stored with every episode, so each result can be traced to the
code, SDKs and interpreter that produced it."""

from __future__ import annotations

import platform
import subprocess
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from fplp import __version__

_REPO = Path(__file__).resolve().parents[2]
# What can change an episode: the code, the configs and the locked dependencies. Analysis outputs,
# docs and the manuscript are left out, so writing results/ after the pilot does not mark the main
# study's episodes as dirty.
BEHAVIOR_PATHS = ("src", "configs", "pyproject.toml", "uv.lock")


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(_REPO), *args], capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def _version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def provenance() -> dict:
    """Taken once when a run starts, which is when the code is loaded. `git_dirty` is true when a
    tracked or untracked (not ignored) file under BEHAVIOR_PATHS differs from the commit; None outside
    a git checkout."""
    status = _git("status", "--porcelain", "--", *BEHAVIOR_PATHS)
    return {
        "harness_version": __version__,
        "git_sha": _git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "python": platform.python_version(),
        "openai_sdk": _version("openai"),
        "anthropic_sdk": _version("anthropic"),
    }
