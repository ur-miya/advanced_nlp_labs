from __future__ import annotations

from typing import Any, Callable

from langchain_core.tools import StructuredTool

from shared.harness.research import normalize_url
from shared.harness.state import EvidenceItem, TaskState
from shared.results import ToolResult

MAX_CLAIM_CHARS = 500
MAX_QUOTE_CHARS = 200


class EvidenceRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_done(item: Any) -> bool:
    status = getattr(item, "status", "")
    return str(getattr(status, "value", status)) == "done"


def add_evidence(state: TaskState, claim: str, source: str, start: int = 0, end: int = 0,
                 quote: str = "") -> tuple[TaskState, dict[str, Any]]:
    """Add one evidence item; the source must have been read by this task."""
    claim, source = (claim or "").strip(), (source or "").strip()
    quote = " ".join((quote or "").split())[:MAX_QUOTE_CHARS]
    if not claim:
        raise EvidenceRejected("empty_claim", "claim must not be empty")
    if len(claim) > MAX_CLAIM_CHARS:
        raise EvidenceRejected("claim_too_long", f"claim must be at most {MAX_CLAIM_CHARS} characters")
    if not source:
        raise EvidenceRejected("empty_source", "source must be a document_id or a URL")
    if source.lower().startswith(("http://", "https://")):
        key = normalize_url(source)
        item = next((i for i in state.url_queue if normalize_url(i.url) == key), None)
        if item is None:
            raise EvidenceRejected("source_not_in_queue", f"{source} is not in the URL queue of this task")
        if not _is_done(item):
            raise EvidenceRejected("source_not_read", f"{source} has not been read yet; fetch it first")
        stored_source = item.url
        locator = f'"{quote}"' if quote else "page"
    else:
        if start < 1 or end < start:
            raise EvidenceRejected("invalid_range", "start and end are line numbers with 1 <= start <= end")
        covering = [r for r in state.processed_ranges
                    if r.document_id == source and r.start <= start and end <= r.end]
        if not covering:
            read = sorted({r.document_id for r in state.processed_ranges})[:5]
            raise EvidenceRejected("range_not_read", f"lines {start}-{end} of {source!r} were not read; "
                                                     f"documents read so far: {read}")
        stored_source = source
        locator = f"lines {start}-{end} sha256:{covering[0].content_hash[:12]}"
        if quote:
            locator += f' "{quote}"'
    if any(e.claim == claim and e.source == stored_source and e.locator == locator for e in state.evidence):
        return state, {"saved": False, "duplicate": True, "count": len(state.evidence), "locator": locator}
    item_new = EvidenceItem(claim=claim, source=stored_source, locator=locator)
    state = state.model_copy(update={"evidence": [*state.evidence, item_new]})
    return state, {"saved": True, "duplicate": False, "count": len(state.evidence), "locator": locator}


def build_evidence_tool(get_state: Callable[[], TaskState],
                        update_state: Callable[[Callable[[TaskState], TaskState]], Any]) -> StructuredTool:
    def save_evidence(claim: str, source: str, start: int = 0, end: int = 0, quote: str = "") -> str:
        try:
            _, info = add_evidence(get_state(), claim, source, start, end, quote)
            if info["saved"]:
                update_state(lambda s: add_evidence(s, claim, source, start, end, quote)[0])
        except EvidenceRejected as exc:
            return ToolResult.fail(exc.code, exc.message).to_json()
        return ToolResult.success(info).to_json()

    return StructuredTool.from_function(
        func=save_evidence, name="save_evidence",
        description=("Save one checked fact with its source. For a file: source is the document_id, start and end are "
                     "the line numbers you have read. For a web page: source is its URL (it must have been fetched). "
                     "Sources that were not read are rejected."))
