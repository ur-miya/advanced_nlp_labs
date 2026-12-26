from __future__ import annotations

from shared.harness.state import EvidenceItem, ProcessedRange, TaskState


def add_range(state: TaskState, *, document_id: str, content_hash: str, start: int, end: int,
              unit: str = "line") -> TaskState:
    if start < 1 or end < start:
        raise ValueError(f"invalid range {start}-{end}")
    key = (document_id, content_hash, unit)
    same = [r for r in state.processed_ranges if (r.document_id, r.content_hash, r.unit) == key]
    other = [r for r in state.processed_ranges if (r.document_id, r.content_hash, r.unit) != key]
    merged: list[list[int]] = []
    for s, e in sorted([(r.start, r.end) for r in same] + [(start, end)]):
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    ranges = other + [
        ProcessedRange(document_id=document_id, content_hash=content_hash, start=s, end=e, unit=unit)
        for s, e in merged
    ]
    ranges.sort(key=lambda r: (r.document_id, r.content_hash, r.unit, r.start))
    return state.model_copy(update={"processed_ranges": ranges})


def covers(state: TaskState, *, document_id: str, content_hash: str, start: int, end: int,
           unit: str = "line") -> bool:
    return any(
        (r.document_id, r.content_hash, r.unit) == (document_id, content_hash, unit)
        and r.start <= start and end <= r.end
        for r in state.processed_ranges
    )


def stale_ranges(state: TaskState, current_hashes: dict[str, str]) -> list[ProcessedRange]:
    """Ranges recorded for an older version of a document (its hash has changed since)."""
    return [
        r for r in state.processed_ranges
        if r.document_id in current_hashes and current_hashes[r.document_id] != r.content_hash
    ]


def record_read(state: TaskState, data: dict) -> TaskState:
    """Record the lines returned by a successful read_range call."""
    if not data.get("end_line"):
        return state
    return add_range(state, document_id=data["document_id"], content_hash=data["content_hash"],
                     start=data["start_line"], end=data["end_line"])


def evidence_from_hit(hit: dict, claim: str) -> EvidenceItem:
    page = f"page {hit['page']} " if hit.get("page") is not None else ""
    locator = f"{hit['path']} {page}lines {hit['start_line']}-{hit['end_line']} sha256:{hit['content_hash'][:12]}"
    return EvidenceItem(claim=claim, source=hit["document_id"], locator=locator)
