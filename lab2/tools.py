from __future__ import annotations

from pathlib import Path

from langchain_core.tools import StructuredTool

from shared.harness.artifacts import ArtifactStore, build_artifact_tools
from shared.tools.langchain_range import build_range_tools
from shared.tools.langchain_tools import build_tools

KEEP_FROM_BASE = {"ls", "write"}


def build_lab2_tools(workspace: Path | str, artifact_store: ArtifactStore | None = None,
                     max_result_chars: int = 3000) -> list[StructuredTool]:
    base = [t for t in build_tools(workspace) if t.name in KEEP_FROM_BASE]
    tools = base + build_range_tools(workspace)
    if artifact_store is not None:
        tools += build_artifact_tools(artifact_store, max_result_chars)
    return tools
