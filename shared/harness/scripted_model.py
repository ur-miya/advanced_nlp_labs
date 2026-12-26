from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class ScriptedChatModel(BaseChatModel):
    """Returns the scripted messages in order; the last one repeats. An item may be a function of the prompt."""

    script: list[Any]
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # type: ignore[override]
        self.seen.append(list(messages))
        item = self.script[min(self.cursor, len(self.script) - 1)]
        self.cursor += 1
        message = item(messages) if callable(item) else item.model_copy(update={"id": None})
        return ChatResult(generations=[ChatGeneration(message=message)])
