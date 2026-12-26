from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from elasticsearch import Elasticsearch
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from shared.config import get_settings
from shared.excerpts import DEFAULT_INDEX, ExcerptStore
from shared.results import ToolResult
from shared.tools.common import tool_guard

LAB_DIR = Path(__file__).resolve().parent


class ExcerptRange(BaseModel):
    start_line: int = Field(description="First line of the excerpt, 1-based.")
    end_line: int = Field(description="Last line of the excerpt, inclusive; at most 200 lines per excerpt.")
    summary: str | None = Field(
        default=None, description="Optional one-sentence summary; it never replaces the original text."
    )


@tool_guard
def _run(action: Callable[[], dict]) -> ToolResult:
    return ToolResult.success(action())


def build_server(store: ExcerptStore) -> FastMCP:
    server = FastMCP("excerpts")

    @server.tool()
    def upsert_excerpts(
        excerpts: list[ExcerptRange], path: str | None = None, document_id: str | None = None
    ) -> str:
        """Store exact excerpts of a cataloged document in Elasticsearch (create or update).

        Identify the document by its current path inside data/ or by document_id. Each excerpt is a line range
        (1-based, inclusive, at most 200 lines); the server reads the exact text from the file itself, so never paste
        text. Repeating the same ranges for an unchanged file updates the existing records instead of creating
        duplicates. On success the catalog status becomes 'indexed'. Errors: not_in_catalog, stale_catalog (call
        catalog_upsert first), range_out_of_bounds, nothing_to_index, es_unavailable (nothing is marked as indexed).
        """
        return _run(lambda: store.upsert([e.model_dump() for e in excerpts], path=path, document_id=document_id)).to_json()

    @server.tool()
    def search_excerpts(
        query: str, category: str | None = None, document_id: str | None = None, limit: int = 5
    ) -> str:
        """Lexical (BM25) search over stored excerpts, best matches first.

        Returns for every hit the exact text (clipped to 1500 characters), current_path, start_line, end_line,
        document_id, title, category and score. Optionally filter by category or document_id; limit is 1-20.
        Open the source file with cat or head to read more around a hit.
        """
        return _run(lambda: store.search(query, category=category, document_id=document_id, limit=limit)).to_json()

    @server.tool()
    def update_document_path(path: str | None = None, document_id: str | None = None) -> str:
        """Refresh the path, title and category of all excerpts of a document from the catalog.

        Call it after a document was moved and catalog_upsert was called with moved_from; pass the NEW path. On success
        a 'pending_sync' status becomes 'indexed'; if the call fails the status stays 'pending_sync' and the call can be
        repeated later.
        """
        return _run(lambda: store.sync_document(path=path, document_id=document_id)).to_json()

    @server.tool()
    def count_excerpts(path: str | None = None, document_id: str | None = None) -> str:
        """Count stored excerpts: of one document (path or document_id) or, without arguments, of the whole index."""

        def action() -> dict:
            if path is None and document_id is None:
                return {"count": store.count()}
            doc = store._document(path, document_id)
            return {"document_id": doc.document_id, "current_path": doc.current_path,
                    "count": store.count(document_id=doc.document_id)}

        return _run(action).to_json()

    return server


def main() -> None:
    settings = get_settings()
    workspace = Path(os.environ.get("LAB1_WORKSPACE") or LAB_DIR / "workspace")
    es = Elasticsearch(settings.es_url, request_timeout=10, max_retries=1)
    store = ExcerptStore(es, workspace, os.environ.get("ES_INDEX") or DEFAULT_INDEX,
                         analyzer=os.environ.get("ES_TEXT_ANALYZER") or "english")
    build_server(store).run(transport="stdio")


if __name__ == "__main__":
    main()
