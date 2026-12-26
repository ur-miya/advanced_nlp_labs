from __future__ import annotations

import functools
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elasticsearch import ApiError, Elasticsearch, TransportError

from shared.catalog import CatalogError, DocumentRecord, load_catalog, set_indexing_status
from shared.paths import resolve_safe
from shared.tools.common import ToolArgumentError, ToolFailure, clip, sha256_file

DEFAULT_INDEX = "lab1_excerpts"
MAX_EXCERPTS_PER_CALL = 50
MAX_EXCERPT_LINES = 200
MAX_EXCERPT_CHARS = 8000
MAX_SUMMARY_CHARS = 500
MAX_SEARCH_LIMIT = 20
RESULT_TEXT_CHARS = 1500
_NAMESPACE = uuid.UUID("5d3b1e0a-6c1f-4b8e-9d0a-2f6a7c8b9e10")

SETTINGS = {"number_of_shards": 1, "number_of_replicas": 0}
def build_mappings(analyzer: str = "english") -> dict:
    return {
        "dynamic": "strict",
        "properties": {
            "excerpt_id": {"type": "keyword"},
            "document_id": {"type": "keyword"},
            "current_path": {"type": "keyword"},
            "title": {"type": "text", "analyzer": analyzer,
                      "fields": {"keyword": {"type": "keyword", "ignore_above": 256}}},
            "category": {"type": "keyword"},
            "text": {"type": "text", "analyzer": analyzer},
            "summary": {"type": "text", "analyzer": analyzer},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
            "content_hash": {"type": "keyword"},
            "indexed_at": {"type": "date"},
        },
    }


def make_excerpt_id(document_id: str, content_hash: str, start_line: int, end_line: int) -> str:
    return str(uuid.uuid5(_NAMESPACE, f"{document_id}|{content_hash}|{start_line}|{end_line}"))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _translate_es_errors(method):
    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except TransportError as exc:
            raise ToolFailure(
                "es_unavailable",
                f"Elasticsearch is not reachable ({type(exc).__name__}); nothing was marked as indexed.",
            ) from exc
        except ApiError as exc:
            raise ToolFailure("es_error", f"Elasticsearch rejected the request: HTTP {exc.status_code} {exc.error}") from exc

    return wrapper


class ExcerptStore:
    def __init__(self, es: Elasticsearch, workspace: Path | str, index: str = DEFAULT_INDEX,
                 analyzer: str = "english") -> None:
        self.es = es
        self.analyzer = analyzer
        self.workspace = Path(workspace)
        self.index = index

    def ensure_index(self) -> None:
        if self.es.indices.exists(index=self.index):
            return
        try:
            self.es.indices.create(index=self.index, settings=SETTINGS, mappings=build_mappings(self.analyzer))
        except ApiError as exc:
            if "resource_already_exists" not in str(exc):
                raise

    def _document(self, path: str | None, document_id: str | None) -> DocumentRecord:
        if (path is None) == (document_id is None):
            raise ToolArgumentError("provide exactly one of path or document_id")
        try:
            catalog = load_catalog(self.workspace)
        except CatalogError as exc:
            raise ToolFailure(exc.code, exc.message)
        for doc in catalog.documents:
            if (path is not None and doc.current_path == path) or (document_id is not None and doc.document_id == document_id):
                return doc
        what = f"path {path!r}" if path is not None else f"document_id {document_id!r}"
        raise ToolFailure("not_in_catalog", f"no catalog record for {what}; organize the file and call catalog_upsert first")

    def _prepare(self, doc: DocumentRecord, ranges: Any) -> list[dict]:
        if not isinstance(ranges, list) or not ranges:
            raise ToolArgumentError("excerpts must be a non-empty list of {start_line, end_line, summary?}")
        if len(ranges) > MAX_EXCERPTS_PER_CALL:
            raise ToolArgumentError(f"at most {MAX_EXCERPTS_PER_CALL} excerpts per call")
        file = resolve_safe(self.workspace, doc.current_path, must_exist=True).absolute
        if sha256_file(file) != doc.content_hash:
            raise ToolFailure(
                "stale_catalog",
                "the file changed after it was cataloged; call catalog_upsert for it first",
                {"path": doc.current_path},
            )
        try:
            lines = file.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            raise ToolFailure("not_utf8", "the file is not valid UTF-8 text", {"path": doc.current_path})
        if not lines:
            raise ToolFailure("nothing_to_index", "the file is empty", {"path": doc.current_path})

        prepared: dict[str, dict] = {}
        for i, item in enumerate(ranges, start=1):
            if not isinstance(item, dict):
                raise ToolArgumentError(f"excerpts[{i}] must be an object")
            start, end = item.get("start_line"), item.get("end_line")
            if not (_is_int(start) and _is_int(end)):
                raise ToolArgumentError(f"excerpts[{i}]: start_line and end_line must be integers")
            if not 1 <= start <= end <= len(lines):
                raise ToolFailure(
                    "range_out_of_bounds",
                    f"excerpts[{i}]: lines {start}-{end} are outside 1-{len(lines)}",
                    {"total_lines": len(lines)},
                )
            if end - start + 1 > MAX_EXCERPT_LINES:
                raise ToolArgumentError(f"excerpts[{i}]: at most {MAX_EXCERPT_LINES} lines per excerpt")
            text = "\n".join(lines[start - 1 : end])
            if not text.strip():
                raise ToolFailure("empty_excerpt", f"excerpts[{i}]: lines {start}-{end} are blank", {"total_lines": len(lines)})
            if len(text) > MAX_EXCERPT_CHARS:
                raise ToolArgumentError(f"excerpts[{i}]: longer than {MAX_EXCERPT_CHARS} characters; choose a shorter range")
            summary = item.get("summary")
            if summary is not None and (not isinstance(summary, str) or len(summary) > MAX_SUMMARY_CHARS):
                raise ToolArgumentError(f"excerpts[{i}]: summary must be a string of at most {MAX_SUMMARY_CHARS} characters")
            excerpt_id = make_excerpt_id(doc.document_id, doc.content_hash, start, end)
            record = {
                "excerpt_id": excerpt_id,
                "document_id": doc.document_id,
                "current_path": doc.current_path,
                "title": doc.title,
                "category": doc.category,
                "text": text,
                "start_line": start,
                "end_line": end,
                "content_hash": doc.content_hash,
            }
            if summary and summary.strip():
                record["summary"] = summary.strip()
            prepared[excerpt_id] = record
        return list(prepared.values())

    def _mark_failed(self, doc: DocumentRecord) -> None:
        if doc.indexing_status != "not_indexed":
            return
        try:
            set_indexing_status(self.workspace, doc.document_id, "failed")
        except CatalogError:
            pass

    def _set_status(self, doc: DocumentRecord, status: str) -> str:
        try:
            return set_indexing_status(self.workspace, doc.document_id, status)["indexing_status"]
        except CatalogError as exc:
            raise ToolFailure(exc.code, exc.message)

    @_translate_es_errors
    def upsert(self, excerpts: Any, *, path: str | None = None, document_id: str | None = None) -> dict:
        doc = self._document(path, document_id)
        prepared = self._prepare(doc, excerpts)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        operations: list[dict] = []
        for item in prepared:
            operations.append({"index": {"_index": self.index, "_id": item["excerpt_id"]}})
            operations.append({**item, "indexed_at": now})
        try:
            self.ensure_index()
            response = self.es.bulk(operations=operations, refresh=True)
        except (TransportError, ApiError):
            self._mark_failed(doc)
            raise
        failed = [it for it in response["items"] if "error" in it["index"]]
        if failed:
            self._mark_failed(doc)
            reason = failed[0]["index"]["error"].get("reason")
            raise ToolFailure("es_write_failed", f"Elasticsearch rejected {len(failed)} excerpt(s): {reason}")
        results = [
            {
                "excerpt_id": it["index"]["_id"],
                "start_line": item["start_line"],
                "end_line": item["end_line"],
                "result": it["index"]["result"],
            }
            for it, item in zip(response["items"], prepared)
        ]
        status = self._set_status(doc, "indexed")
        return {
            "document_id": doc.document_id,
            "current_path": doc.current_path,
            "index": self.index,
            "excerpts": results,
            "created": sum(r["result"] == "created" for r in results),
            "updated": sum(r["result"] == "updated" for r in results),
            "excerpts_for_document": self.count(document_id=doc.document_id),
            "indexing_status": status,
        }

    @_translate_es_errors
    def search(self, query: Any, *, category: str | None = None, document_id: str | None = None, limit: Any = 5) -> dict:
        if not isinstance(query, str) or not query.strip():
            raise ToolArgumentError("query must be a non-empty string")
        if len(query) > 500:
            raise ToolArgumentError("query is too long (500 characters at most)")
        if not _is_int(limit) or not 1 <= limit <= MAX_SEARCH_LIMIT:
            raise ToolArgumentError(f"limit must be an integer from 1 to {MAX_SEARCH_LIMIT}")
        filters: list[dict] = []
        if category:
            filters.append({"term": {"category": category}})
        if document_id:
            filters.append({"term": {"document_id": document_id}})
        response = self.es.search(
            index=self.index,
            ignore_unavailable=True,
            size=limit,
            track_total_hits=True,
            query={
                "bool": {
                    "must": [{"multi_match": {"query": query, "fields": ["title^3", "text^2", "summary^2"],
                                              "minimum_should_match": "50%"}}],
                    "filter": filters,
                }
            },
        )
        hits = []
        for hit in response["hits"]["hits"]:
            src = hit["_source"]
            text, cut = clip(src["text"], RESULT_TEXT_CHARS)
            hits.append(
                {
                    "excerpt_id": src["excerpt_id"],
                    "document_id": src["document_id"],
                    "current_path": src["current_path"],
                    "title": src["title"],
                    "category": src["category"],
                    "start_line": src["start_line"],
                    "end_line": src["end_line"],
                    "text": text,
                    "text_truncated": cut,
                    "summary": src.get("summary"),
                    "content_hash": src["content_hash"],
                    "score": round(hit["_score"], 3),
                }
            )
        return {"query": query, "total": response["hits"]["total"]["value"], "returned": len(hits), "hits": hits}

    @_translate_es_errors
    def sync_document(self, *, path: str | None = None, document_id: str | None = None) -> dict:
        doc = self._document(path, document_id)
        base = {"document_id": doc.document_id, "current_path": doc.current_path}
        if not self.es.indices.exists(index=self.index):
            return {**base, "updated": 0, "stale_excerpts": 0, "indexing_status": doc.indexing_status,
                    "note": "the document has no excerpts in the index"}
        response = self.es.update_by_query(
            index=self.index,
            conflicts="proceed",
            refresh=True,
            query={"term": {"document_id": doc.document_id}},
            script={
                "lang": "painless",
                "source": (
                    "ctx._source.current_path = params.current_path; "
                    "ctx._source.title = params.title; ctx._source.category = params.category"
                ),
                "params": {"current_path": doc.current_path, "title": doc.title, "category": doc.category},
            },
        )
        updated = int(response.get("updated", 0))
        stale = int(
            self.es.count(
                index=self.index,
                query={
                    "bool": {
                        "filter": [{"term": {"document_id": doc.document_id}}],
                        "must_not": [{"term": {"content_hash": doc.content_hash}}],
                    }
                },
            )["count"]
        )
        status = doc.indexing_status
        if updated and not stale:
            status = self._set_status(doc, "indexed")
        result = {**base, "updated": updated, "stale_excerpts": stale, "indexing_status": status}
        if not updated:
            result["note"] = "the document has no excerpts in the index"
        elif stale:
            result["note"] = "some excerpts belong to an older version of the file and were not refreshed"
        return result

    @_translate_es_errors
    def count(self, *, document_id: str | None = None) -> int:
        query = {"term": {"document_id": document_id}} if document_id else {"match_all": {}}
        return int(self.es.count(index=self.index, query=query, ignore_unavailable=True)["count"])
