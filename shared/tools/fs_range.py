from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from shared.paths import resolve_safe
from shared.results import ToolResult
from shared.tools import limits
from shared.tools.common import ToolFailure, check_int, tool_guard
from shared.tools.fs_read import _existing_file, _open_text

PAGE_MARKER_RE = re.compile(r"^=== PAGE (\d{4,}) / (\d{4,}) ===$")
_WORD_RE = re.compile(r"\w+")
_STOPWORDS = frozenset(
    "a an the of is are was were be in on at to for and or by with what who where which how when".split()
)
_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def document_id_for(rel_path: str) -> str:
    """Stable id derived from the workspace-relative path; the content hash detects edits."""
    return "doc_" + hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:12]


def sha256_of(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _HASH_CACHE.get(key)
    if cached:
        return cached
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    _HASH_CACHE[key] = digest.hexdigest()
    return _HASH_CACHE[key]


@tool_guard
def read_range(workspace: Path, path: Any, start: Any = None, end: Any = None) -> ToolResult:
    """Return lines start..end (1-based, inclusive), bounded by the output limits."""
    start = check_int("start", start, lo=1, hi=limits.MAX_LINE_NUMBER, default=1)
    if end is None:
        end = start + limits.DEFAULT_RANGE_LINES - 1
    end = check_int("end", end, lo=1, hi=limits.MAX_LINE_NUMBER, default=start)
    if end < start:
        raise ToolFailure("invalid_range", f"end ({end}) is before start ({start})")
    sp = _existing_file(Path(workspace), path)
    last_allowed = min(end, start + limits.MAX_RANGE_LINES - 1)

    lines: list[str] = []
    chars = 0
    page = page_start = page_end = None
    number = 0
    stopped = clipped = False
    with _open_text(sp.absolute) as fh:
        for number, raw in enumerate(fh, 1):
            if raw.startswith("=== PAGE "):
                marker = PAGE_MARKER_RE.match(raw.rstrip("\n"))
                if marker:
                    page = int(marker.group(1))
            if number < start:
                continue
            if number > last_allowed:
                stopped = True
                break
            if lines and chars + len(raw) > limits.MAX_OUTPUT_CHARS:
                stopped = True
                break
            if not lines:
                page_start = page
            if len(raw) > limits.MAX_OUTPUT_CHARS:
                raw, clipped = raw[: limits.MAX_OUTPUT_CHARS] + "\n", True
            lines.append(raw)
            chars += len(raw)
            page_end = page
    if not lines:
        raise ToolFailure("range_out_of_bounds", f"file has {number} lines; start={start} is past the end")

    last = start + len(lines) - 1
    eof = not stopped
    next_start = last + 1 if (last < end and not eof) else None
    data = {
        "path": sp.rel,
        "document_id": document_id_for(sp.rel),
        "content_hash": sha256_of(sp.absolute),
        "start_line": start,
        "end_line": last,
        "page_start": page_start,
        "page_end": page_end,
        "text": "".join(lines),
        "next_start": next_start,
        "eof": eof,
        "total_lines": number if eof else None,
    }
    truncated = next_start is not None or clipped
    if truncated:
        data["hint"] = "range truncated by the output limit; continue with start=next_start"
    return ToolResult.success(data, truncated=truncated)


@dataclass
class _Chunk:
    page: int | None
    start: int
    end: int
    lines: list[str]


def _iter_chunks(fh: Any) -> Iterator[_Chunk]:
    page: int | None = None
    start = 1
    lines: list[str] = []
    number = 0
    for number, raw in enumerate(fh, 1):
        text = raw.rstrip("\n")
        marker = PAGE_MARKER_RE.match(text) if text.startswith("=== PAGE ") else None
        if lines and (marker or len(lines) >= limits.SEARCH_CHUNK_LINES):
            yield _Chunk(page, start, number - 1, lines)
            lines, start = [], number
        if marker:
            page = int(marker.group(1))
        lines.append(text)
    if lines:
        yield _Chunk(page, start, number, lines)


def _query_terms(words: list[str]) -> list[str]:
    kept = [w for w in words if w not in _STOPWORDS] or words
    return list(dict.fromkeys(kept))[: limits.MAX_SEARCH_TERMS]


def _score(chunk: _Chunk, words: list[str], terms: list[str]) -> int | None:
    tokens: list[str] = []
    for line in chunk.lines:
        tokens.extend(_WORD_RE.findall(line.lower()))
    counts = Counter(tokens)
    score = 0
    for term in terms:
        found = counts.get(term, 0)
        if len(term) >= 4:
            found += sum(c for tok, c in counts.items() if tok != term and tok.startswith(term))
        if found == 0:
            return None
        score += 10 + min(found, 5)
    if len(words) > 1 and " ".join(words) in " ".join(tokens):
        score += 20
    return score


def _best_line(chunk: _Chunk, terms: list[str]) -> tuple[int, str]:
    best_index, best_count = 0, -1
    for index, text in enumerate(chunk.lines):
        low = text.lower()
        count = sum(1 for t in terms if t in low)
        if count > best_count:
            best_index, best_count = index, count
    return chunk.start + best_index, chunk.lines[best_index]


def _collect_files(root: Path, target: Path) -> tuple[list[Path], bool]:
    if target.is_file():
        return [target], False
    files: list[Path] = []
    for folder, dirs, names in os.walk(target, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (Path(folder) / d).is_symlink())
        for name in sorted(names):
            candidate = Path(folder) / name
            if candidate.is_symlink():
                continue
            if len(files) >= limits.MAX_SEARCH_FILES:
                return files, True
            files.append(candidate)
    return files, False


@tool_guard
def search_fulltext(workspace: Path, query: Any, path: Any = ".", max_matches: Any = None) -> ToolResult:
    """Ranked word search; a page (or a 60-line window) matches when it contains every query word."""
    if not isinstance(query, str) or not query.strip():
        raise ToolFailure("invalid_argument", "query must be a non-empty string")
    if len(query) > limits.MAX_PATTERN_CHARS:
        raise ToolFailure("invalid_argument", f"query is longer than {limits.MAX_PATTERN_CHARS} characters")
    words = _WORD_RE.findall(query.lower())
    if not words:
        raise ToolFailure("invalid_argument", "query has no searchable words")
    terms = _query_terms(words)
    max_matches = check_int(
        "max_matches", max_matches, lo=1, hi=limits.MAX_SEARCH_HITS, default=limits.DEFAULT_SEARCH_HITS
    )

    ws = Path(workspace)
    sp = resolve_safe(ws, path, must_exist=True, allow_root=True)
    root = ws.resolve()
    files, files_truncated = _collect_files(root, sp.absolute)

    matches: list[tuple[int, str, Path, _Chunk]] = []
    scanned = skipped = 0
    for file in files:
        rel = file.relative_to(root).as_posix()
        try:
            found: list[tuple[int, str, Path, _Chunk]] = []
            with _open_text(file) as fh:
                for chunk in _iter_chunks(fh):
                    score = _score(chunk, words, terms)
                    if score is not None:
                        found.append((score, rel, file, chunk))
            matches.extend(found)
            scanned += 1
        except UnicodeDecodeError:
            skipped += 1
    matches.sort(key=lambda m: (-m[0], m[1], m[3].start))

    hits: list[dict] = []
    for score, rel, file, chunk in matches[:max_matches]:
        line_no, line_text = _best_line(chunk, terms)
        hits.append({
            "path": rel,
            "document_id": document_id_for(rel),
            "content_hash": sha256_of(file),
            "page": chunk.page,
            "start_line": chunk.start,
            "end_line": chunk.end,
            "line": line_no,
            "snippet": line_text[: limits.MAX_LINE_CHARS],
            "score": score,
        })
    while hits and len(json.dumps(hits)) > limits.MAX_OUTPUT_CHARS - 1000:
        hits.pop()
    data = {
        "query": query,
        "terms": terms,
        "files_scanned": scanned,
        "skipped_files": skipped,
        "files_truncated": files_truncated,
        "total_matches": len(matches),
        "returned": len(hits),
        "remaining": len(matches) - len(hits),
        "hits": hits,
    }
    return ToolResult.success(data, truncated=len(matches) > len(hits) or files_truncated)
