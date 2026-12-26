from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.catalog import CatalogError, upsert_document
from shared.results import ToolResult
from shared.tools.common import ToolFailure, tool_guard
from shared.tools.langchain_tools import _validation_error, build_tools


@tool_guard
def catalog_upsert(
    workspace: Path, path: Any, category: Any, title: Any = None, moved_from: Any = None, note: Any = None
) -> ToolResult:
    try:
        outcome = upsert_document(
            workspace, path=path, category=category, title=title, moved_from=moved_from, note=note
        )
    except CatalogError as exc:
        raise ToolFailure(exc.code, exc.message)
    data = {"action": outcome.action, "document": outcome.record, "same_content_as": outcome.same_content_as}
    return ToolResult.success(data)


class CatalogUpsertArgs(BaseModel):
    path: str = Field(description="File inside data/ that was already moved there, e.g. 'data/cooking/borscht.txt'.")
    category: str = Field(description="Short lowercase topic name, e.g. 'machine_learning' or 'cooking'.")
    title: str | None = Field(default=None, description="Optional title; derived from the first heading or line if omitted.")
    moved_from: str | None = Field(
        default=None, description="Previous path (e.g. 'input/a.md') so that the document keeps its id."
    )
    note: str | None = Field(
        default=None, description="Optional short explanation, e.g. why a document is ambiguous; empty files get one automatically."
    )


def build_catalog_tools(workspace: Path | str) -> list[StructuredTool]:
    ws = Path(workspace)

    def _catalog_upsert(
        path: str, category: str, title: str | None = None, moved_from: str | None = None, note: str | None = None
    ) -> str:
        return catalog_upsert(ws, path, category, title, moved_from, note).to_json()

    return [
        StructuredTool.from_function(
            func=_catalog_upsert,
            name="catalog_upsert",
            description=(
                "Helper (in addition to the eight core tools): create or update the catalog record "
                "(workspace/catalog.json) of a file that is already inside data/. Computes sha256 and keeps a stable "
                "document_id; call it after every move and pass moved_from. Returns action (created, updated or "
                "unchanged), the record and same_content_as (paths of other documents with identical content). "
                "Empty files stay in the catalog with an explanatory note. Do not edit catalog.json by hand."
            ),
            args_schema=CatalogUpsertArgs,
            handle_validation_error=_validation_error,
        )
    ]


def build_all_tools(workspace: Path | str) -> list[StructuredTool]:
    return build_tools(workspace) + build_catalog_tools(workspace)
