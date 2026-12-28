from __future__ import annotations

import hashlib
import os
from pathlib import Path

from elastic_transport import ConnectionError as EsConnectionError
from elastic_transport import TransportError
from elasticsearch import ApiError, Elasticsearch
from mcp.server.fastmcp import FastMCP
from pydantic import Field

from shared.catalog import CatalogError, find_documents, load_catalog, set_indexing_status
from shared.config import get_settings
from shared.levels.embedder import Embedder
from shared.levels.ingest import index_document
from shared.levels.schema import L0, L1, L2, create_indices
from shared.results import ToolResult
from shared.tools.common import ToolFailure, tool_guard


class IndexService:
    def __init__(self, workspace: Path, es: Elasticsearch, embedder: Embedder) -> None:
        self.workspace, self.es, self.embedder = Path(workspace), es, embedder

    def index(self, path: str, title: str | None, description: str | None, summary: str | None) -> dict:
        p = str(path or "").replace("\\", "/").strip()
        if p.startswith("./"):
            p = p[2:]
        if not p.startswith("data/"):
            raise ToolFailure("path_not_in_data", f"only documents under data/ can be indexed: {p!r}")
        try:
            recs = find_documents(load_catalog(self.workspace), path=p)
        except CatalogError as exc:
            raise ToolFailure(exc.code, exc.message)
        if not recs:
            raise ToolFailure("not_in_catalog", f"no catalog record for {p!r}; call catalog_upsert first")
        rec = recs[0]
        base = (self.workspace / "data").resolve()
        file = (self.workspace / p).resolve()
        if not file.is_relative_to(base) or not file.is_file():
            raise ToolFailure("not_found", f"file is missing: {p!r}")
        if not rec.content_hash.endswith(hashlib.sha256(file.read_bytes()).hexdigest()):
            raise ToolFailure("stale_catalog", "the file changed after it was cataloged; call catalog_upsert and retry")
        if summary is not None and not 20 <= len(summary) <= 800:
            raise ToolFailure("invalid_argument", "summary must be 20-800 characters")
        if description is not None and not 10 <= len(description) <= 300:
            raise ToolFailure("invalid_argument", "description must be 10-300 characters")
        if title is not None and not 1 <= len(title) <= 200:
            raise ToolFailure("invalid_argument", "title must be 1-200 characters")
        try:
            create_indices(self.es)
            res = index_document(self.es, self.embedder, self.workspace, p[len("data/"):], rec.document_id,
                                 title=title or rec.title, description=description, summary=summary)
            if res.get("skipped"):
                raise ToolFailure("nothing_to_index", "the file has no text")
            self.es.indices.refresh(index=[L0, L1, L2])
        except (TransportError, ApiError) as exc:
            set_indexing_status(self.workspace, rec.document_id, "failed")
            code = "es_unavailable" if isinstance(exc, EsConnectionError) else "es_error"
            raise ToolFailure(code, f"{type(exc).__name__}; the document is marked failed")
        status = set_indexing_status(self.workspace, rec.document_id, "indexed")["indexing_status"]
        return {**res, "indexing_status": status, "summary_source": "llm" if summary else "stub"}

    def counts(self) -> dict:
        try:
            return {n: self.es.count(index=n)["count"] for n in (L0, L1, L2)}
        except (TransportError, ApiError) as exc:
            raise ToolFailure("es_unavailable", f"{type(exc).__name__}")


def build_server(svc: IndexService) -> FastMCP:
    server = FastMCP("corpus_index")

    @tool_guard
    def _index(path: str, title: str | None, description: str | None, summary: str | None) -> ToolResult:
        return ToolResult.success(svc.index(path, title, description, summary))

    @tool_guard
    def _counts() -> ToolResult:
        return ToolResult.success(svc.counts())

    @server.tool()
    def index_document(
        path: str = Field(description="Path of a cataloged document, for example data/agents/subagents.md."),
        title: str | None = Field(default=None, description="Document title; defaults to the catalog title."),
        description: str | None = Field(default=None, description="One sentence (10-300 characters) saying what the document is."),
        summary: str | None = Field(default=None, description="Two or three sentences (20-800 characters) summarizing the content."),
    ) -> str:
        """Index one cataloged document into L0 (catalog record), L1 (title, description, summary, table of
        contents) and L2 (all source fragments with line ranges and embeddings). The server reads and splits
        the file itself; send only title, description and summary. Safe to repeat. Errors: not_in_catalog,
        stale_catalog, nothing_to_index, es_unavailable, es_error."""
        return _index(path, title, description, summary).to_json()

    @server.tool()
    def level_counts() -> str:
        """Number of records in the L0, L1 and L2 indices."""
        return _counts().to_json()

    return server


def main() -> None:
    settings = get_settings()
    es = Elasticsearch(os.environ.get("ES_URL", settings.es_url))
    build_server(IndexService(Path(os.environ["LAB3_WORKSPACE"]), es, Embedder())).run()


if __name__ == "__main__":
    main()
