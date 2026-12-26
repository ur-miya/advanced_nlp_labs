# A scripted chat model for offline agent tests, plus history validation helpers
from __future__ import annotations

import itertools
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

_ids = itertools.count(1)
_USAGE = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}


def ai(text: str = "", **response_metadata: Any) -> AIMessage:
    return AIMessage(content=text, usage_metadata=dict(_USAGE), response_metadata=response_metadata)


def ai_tools(*calls: tuple[str, dict], text: str = "") -> AIMessage:
    tool_calls = [{"name": n, "args": a, "id": f"call_{next(_ids)}", "type": "tool_call"} for n, a in calls]
    return AIMessage(content=text, tool_calls=tool_calls, usage_metadata=dict(_USAGE))


class ScriptedChatModel(BaseChatModel):
    # Returns scripted messages in order; the last item repeats. Items may be messages, callables or exceptions

    script: list[Any]
    calls: list[list[BaseMessage]] = Field(default_factory=list)
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # type: ignore[override]
        self.calls.append(list(messages))
        item = self.script[min(self.cursor, len(self.script) - 1)]
        self.cursor += 1
        if isinstance(item, Exception):
            raise item
        msg = item(messages) if callable(item) else item.model_copy(update={"id": None})
        return ChatResult(generations=[ChatGeneration(message=msg)])


def assert_valid_history(messages: list[BaseMessage]) -> None:
    pending: dict[str, str] = {}
    seen: set[str | None] = set()
    for m in messages:
        assert m.id not in seen, f"duplicate message id {m.id}"
        seen.add(m.id)
        if isinstance(m, ToolMessage):
            assert m.tool_call_id in pending, "tool result without a matching call"
            pending.pop(m.tool_call_id)
        else:
            assert not pending, f"tool calls without results: {sorted(pending)}"
            if isinstance(m, AIMessage):
                for tc in m.tool_calls:
                    pending[tc["id"]] = tc["name"]
    assert not pending, f"tool calls without results at the end: {sorted(pending)}"
