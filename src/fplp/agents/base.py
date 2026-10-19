"""Provider-neutral interface between the episode loop and a model.

Each provider keeps its own native message history inside a Session, so provider-specific
content (for example reasoning blocks) is passed back unchanged.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0


class Session(ABC):
    @abstractmethod
    def first(self) -> Turn:
        """Send the opening user message."""

    @abstractmethod
    def reply(self, results: list[tuple[ToolCall, str]]) -> Turn:
        """Return one result per tool call from the previous turn."""

    @abstractmethod
    def finalize(self, results: list[tuple[ToolCall, str]], notice: str) -> Turn:
        """Return results plus a notice, with tool use disabled, to force a final answer."""


class ModelClient(ABC):
    name: str

    @abstractmethod
    def open(self, system: str, user: str, tools: list[dict], oracle=None) -> Session:
        """Start an episode. `oracle` is the EpisodeSpec; only the scripted test client reads it."""
