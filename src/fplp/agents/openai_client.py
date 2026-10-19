"""Models behind an OpenAI-compatible Chat Completions endpoint: vLLM-served open-weight
models and hosted providers that expose that interface.

vLLM must be started with tool calling enabled (`--enable-auto-tool-choice` and the
`--tool-call-parser` that matches the model family).
"""

from __future__ import annotations

import json
import os

from openai import OpenAI

from fplp.agents.base import ModelClient, Session, ToolCall, Turn


class OpenAICompatibleClient(ModelClient):
    def __init__(
        self,
        name: str,
        model_id: str,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float | None = None,
        seed: int | None = None,
        max_tokens: int | None = None,
        max_retries: int = 6,
    ):
        self.name = name
        self.model_id = model_id
        self.temperature = temperature
        self.seed = seed
        self.max_tokens = max_tokens
        # vLLM accepts any key; "EMPTY" is its convention.
        self.client = OpenAI(
            base_url=base_url, api_key=os.environ.get(api_key_env) or "EMPTY", max_retries=max_retries
        )

    def open(self, system: str, user: str, tools: list[dict], oracle=None) -> Session:
        return _OpenAISession(self, system, user, tools)


class _OpenAISession(Session):
    def __init__(self, owner: OpenAICompatibleClient, system: str, user: str, tools: list[dict]):
        self.owner = owner
        self.tools = [{"type": "function", "function": t} for t in tools]
        self.messages: list[dict] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    def _create(self, tool_choice: str = "auto") -> Turn:
        o = self.owner
        kwargs: dict = {
            "model": o.model_id,
            "messages": self.messages,
            "tools": self.tools,
            "tool_choice": tool_choice,
        }
        if o.temperature is not None:
            kwargs["temperature"] = o.temperature
        if o.seed is not None:
            kwargs["seed"] = o.seed
        if o.max_tokens is not None:
            kwargs["max_tokens"] = o.max_tokens
        response = o.client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        message = choice.message
        self.messages.append(message.model_dump(exclude_none=True))
        calls = []
        for tc in message.tool_calls or []:
            try:
                arguments = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {"_unparsed": tc.function.arguments}
            calls.append(ToolCall(tc.id, tc.function.name, arguments))
        usage = response.usage
        return Turn(
            text=message.content or "",
            tool_calls=calls,
            stop_reason=choice.finish_reason,
            tokens_in=usage.prompt_tokens if usage else 0,
            tokens_out=usage.completion_tokens if usage else 0,
        )

    def _append_results(self, results: list[tuple[ToolCall, str]]) -> None:
        for tc, out in results:
            self.messages.append({"role": "tool", "tool_call_id": tc.id, "content": out})

    def first(self) -> Turn:
        return self._create()

    def reply(self, results: list[tuple[ToolCall, str]]) -> Turn:
        self._append_results(results)
        return self._create()

    def finalize(self, results: list[tuple[ToolCall, str]], notice: str) -> Turn:
        self._append_results(results)
        self.messages.append({"role": "user", "content": notice})
        return self._create(tool_choice="none")
