from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from lab1.prompts import build_system_prompt
from shared.config import Settings
from shared.llm import build_chat_model
from shared.tools.catalog_tool import build_all_tools


def build_agent(
    settings: Settings,
    workspace: Path | str,
    *,
    llm: Any = None,
    tools: Sequence[Any] | None = None,
    checkpointer: Any = None,
    extra_sections: Sequence[str] = (),
):
    """Return a compiled agent graph. History lives in the checkpointer, keyed by thread_id."""
    return create_agent(
        model=llm if llm is not None else build_chat_model(settings),
        tools=list(tools) if tools is not None else build_all_tools(workspace),
        system_prompt=build_system_prompt(tuple(extra_sections)),
        checkpointer=checkpointer if checkpointer is not None else InMemorySaver(),
        name="file_organizer",
    )
