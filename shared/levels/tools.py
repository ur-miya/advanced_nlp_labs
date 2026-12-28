from __future__ import annotations

import base64
import bisect
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from elasticsearch import NotFoundError

from shared.levels.schema import L0, L1, L2
from shared.results import ToolResult
from shared.tools.common import ToolFailure, check_bool, check_int, clip, tool_guard

SEARCH_MAX, GREP_MAX, SCAN_PAGE_MAX, LIST_MAX = 20, 50, 100, 100
READ_MAX_LINES, READ_MAX_CHARS, SNIPPET = 120, 8000, 300
WINDOW = 10000


@dataclass
class Corpus:
    es: Any
    embedder: Any
    workspace: Path


def _level(value: Any) -> str:
    s = str(value or "").strip().upper()
    if s not in ("L1", "L2"):
        raise ToolFailure("invalid_argument", "level must be L1 or L2")
    return s


def _method(value: Any, allowed: tuple[str, ...]) -> str:
    s = str(value or "").strip().lower()
    if s not in allowed:
        raise ToolFailure("method_not_allowed", f"method must be one of {', '.join(allowed)}")
    return s


def _enc(obj: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode()


def _dec(cursor: Any) -> Any:
    if not cursor:
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(str(cursor).encode()).decode())
    except Exception:  # noqa: BLE001
        raise ToolFailure("invalid_cursor", "cursor is not valid; use next_cursor from the previous page")


def _folder(value: Any) -> str:
    f = str(value or "").strip().strip("/")
    if ".." in f.split("/") or f.startswith(("/", "\\")) or ":" in f:
        raise ToolFailure("invalid_argument", "folder must be a relative corpus folder such as 'agents'")
    return f


def _scope(folder: str, document_id: str) -> list[dict]:
    flt: list[dict] = []
    if document_id:
        flt.append({"term": {"document_id": document_id}})
    if folder:
        flt.append({"bool": {"should": [{"term": {"folder": folder}}, {"prefix": {"folder": folder + "/"}}],
                             "minimum_should_match": 1}})
    return flt


def _docs(c: Corpus, folder: str, document_id: str) -> list[dict]:
    flt = _scope(folder, document_id)
    q = {"bool": {"filter": flt}} if flt else {"match_all": {}}
    r = c.es.search(index=L0, query=q, size=WINDOW, sort=[{"path": "asc"}],
                    _source_includes=["document_id", "path", "title", "folder", "fragments", "sections"])
    return [h["_source"] for h in r["hits"]["hits"]]


def _lines(c: Corpus, rel: str) -> list[str]:
    base = (Path(c.workspace) / "data").resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise ToolFailure("not_found", f"source file is missing: {rel}")
    return p.read_text(encoding="utf-8", errors="replace").splitlines()


def _spans(c: Corpus, document_id: str) -> list[tuple[int, int, str]]:
    r = c.es.search(index=L2, query={"term": {"document_id": document_id}}, size=WINDOW,
                    sort=[{"start_line": "asc"}], _source_includes=["start_line", "end_line", "fragment_id"])
    return [(h["_source"]["start_line"], h["_source"]["end_line"], h["_source"]["fragment_id"])
            for h in r["hits"]["hits"]]


def _frag_at(spans: list[tuple[int, int, str]], line: int) -> str | None:
    i = bisect.bisect_right([s[0] for s in spans], line) - 1
    return spans[i][2] if i >= 0 and spans[i][0] <= line <= spans[i][1] else None


def _pattern(query: str, case_sensitive: bool, regex: bool) -> re.Pattern:
    if not str(query or "").strip():
        raise ToolFailure("invalid_argument", "query must not be empty")
    try:
        return re.compile(query if regex else re.escape(query), 0 if case_sensitive else re.IGNORECASE)
    except re.error as exc:
        raise ToolFailure("invalid_pattern", f"invalid regular expression: {exc}")


def _open_hint(document_id: str, start: int | None = None, end: int | None = None) -> dict:
    hint = {"l1": f"l1_read(document_id='{document_id}')"}
    if start is not None:
        hint["l2"] = f"l2_read(document_id='{document_id}', start_line={start}, end_line={end})"
    return hint


def _get(c: Corpus, index: str, key: str, excludes: list[str] | None = None) -> dict:
    try:
        return c.es.get(index=index, id=key, _source_excludes=excludes or [])["_source"]
    except NotFoundError:
        raise ToolFailure("not_found", f"no record {key!r} in {index}")


# ---------------------------------------------------------------- navigation
@tool_guard
def l0_overview(c: Corpus) -> ToolResult:
    r = c.es.search(index=L0, size=0, track_total_hits=True, aggs={"f": {"terms": {"field": "folder", "size": 500},
                    "aggs": {"frag": {"sum": {"field": "fragments"}}}}})
    folders = [{"folder": b["key"] or "(root)", "documents": b["doc_count"], "fragments": int(b["frag"]["value"])}
               for b in r["aggregations"]["f"]["buckets"]]
    folders.sort(key=lambda x: x["folder"])
    return ToolResult.success({"documents": r["hits"]["total"]["value"], "folders": folders,
                               "next": "l0_list(folder=...) lists the documents of a folder; l1_read(document_id) opens one"})


@tool_guard
def l0_list(c: Corpus, folder: Any = "", recursive: Any = True, cursor: Any = None, limit: Any = 50) -> ToolResult:
    folder = _folder(folder)
    recursive = check_bool("recursive", recursive, True)
    limit = check_int("limit", limit, lo=1, hi=LIST_MAX, default=50)
    after = _dec(cursor)
    flt = _scope(folder, "") if recursive else ([{"term": {"folder": folder}}])
    q = {"bool": {"filter": flt}} if flt else {"match_all": {}}
    kw: dict[str, Any] = {"search_after": [after]} if after else {}
    r = c.es.search(index=L0, query=q, size=limit + 1, sort=[{"path": "asc"}], track_total_hits=True,
                    _source_includes=["document_id", "path", "title", "sections", "fragments"], **kw)
    hits = [h["_source"] for h in r["hits"]["hits"]]
    more = len(hits) > limit
    hits = hits[:limit]
    return ToolResult.success({"folder": folder or "(root)", "total": r["hits"]["total"]["value"], "documents": hits,
                               "next_cursor": _enc(hits[-1]["path"]) if more else None, "done": not more})


@tool_guard
def l1_read(c: Corpus, document_id: Any) -> ToolResult:
    src = _get(c, L1, str(document_id), ["summary_vector", "structure_vector", "structure_text"])
    src["next"] = "l2_read(document_id, start_line, end_line) or l2_fragment(fragment_id) from toc entries"
    return ToolResult.success(src)


@tool_guard
def l2_list(c: Corpus, document_id: Any, cursor: Any = None, limit: Any = 50) -> ToolResult:
    limit = check_int("limit", limit, lo=1, hi=LIST_MAX, default=50)
    after = _dec(cursor)
    kw: dict[str, Any] = {"search_after": [after]} if after is not None else {}
    r = c.es.search(index=L2, query={"term": {"document_id": str(document_id)}}, size=limit + 1,
                    sort=[{"start_line": "asc"}], track_total_hits=True,
                    _source_includes=["fragment_id", "section_idx", "section_title", "part", "start_line", "end_line"], **kw)
    hits = [h["_source"] for h in r["hits"]["hits"]]
    if r["hits"]["total"]["value"] == 0:
        raise ToolFailure("not_found", f"no fragments for document {document_id!r}")
    more = len(hits) > limit
    hits = hits[:limit]
    return ToolResult.success({"document_id": document_id, "total": r["hits"]["total"]["value"], "fragments": hits,
                               "next_cursor": _enc(hits[-1]["start_line"]) if more else None, "done": not more})


@tool_guard
def l2_read(c: Corpus, document_id: Any, start_line: Any = 1, end_line: Any = None) -> ToolResult:
    start = check_int("start_line", start_line, lo=1, hi=10_000_000, default=1)
    end = check_int("end_line", end_line, lo=1, hi=10_000_000, default=start + READ_MAX_LINES - 1)
    if end < start:
        raise ToolFailure("invalid_range", f"end_line ({end}) is before start_line ({start})")
    l0 = _get(c, L0, str(document_id))
    lines = _lines(c, l0["path"])
    if start > len(lines):
        raise ToolFailure("range_out_of_bounds", f"document has {len(lines)} lines; start_line={start} is past the end")
    last = min(end, start + READ_MAX_LINES - 1, len(lines))
    out, chars = [], 0
    for n in range(start, last + 1):
        if out and chars + len(lines[n - 1]) + 1 > READ_MAX_CHARS:
            last = n - 1
            break
        out.append(lines[n - 1])
        chars += len(lines[n - 1]) + 1
    spans = [s for s in _spans(c, str(document_id)) if s[0] <= last and s[1] >= start]
    return ToolResult.success({
        "document_id": document_id, "path": l0["path"], "content_hash": l0["content_hash"], "start_line": start,
        "end_line": start + len(out) - 1, "total_lines": len(lines), "text": "\n".join(out),
        "next_start": start + len(out) if start + len(out) <= len(lines) else None,
        "fragments": [{"fragment_id": s[2], "start_line": s[0], "end_line": s[1]} for s in spans]},
        truncated=start + len(out) - 1 < min(end, len(lines)))


@tool_guard
def l2_fragment(c: Corpus, fragment_id: Any, neighbors: Any = 0) -> ToolResult:
    n = check_int("neighbors", neighbors, lo=0, hi=3, default=0)
    frag = _get(c, L2, str(fragment_id), ["vector"])
    before, after = [], []
    cur = frag
    for _ in range(n):
        if not cur.get("prev_id"):
            break
        cur = _get(c, L2, cur["prev_id"], ["vector"])
        before.insert(0, cur)
    cur = frag
    for _ in range(n):
        if not cur.get("next_id"):
            break
        cur = _get(c, L2, cur["next_id"], ["vector"])
        after.append(cur)
    return ToolResult.success({"fragment": frag, "before": before, "after": after,
                               "back": f"l1_read(document_id='{frag['document_id']}')"})


# -------------------------------------------------------------------- search
def _fmt_l2(src: dict, score: float | None, snippet: str | None = None) -> dict:
    text, _ = clip(snippet or src.get("text", ""), SNIPPET)
    h = {"level": "L2", "document_id": src["document_id"], "fragment_id": src["fragment_id"], "path": src["path"],
         "section": src.get("section_title"), "start_line": src["start_line"], "end_line": src["end_line"],
         "text": text, "open": _open_hint(src["document_id"], src["start_line"], src["end_line"])}
    if score is not None:
        h["score"] = round(float(score), 4)
    return h


def _fmt_l1(src: dict, score: float | None, snippet: str | None = None) -> dict:
    text, _ = clip(snippet or src.get("summary", ""), SNIPPET)
    h = {"level": "L1", "document_id": src["document_id"], "path": src["path"], "title": src["title"],
         "text": text, "open": _open_hint(src["document_id"])}
    if score is not None:
        h["score"] = round(float(score), 4)
    return h


def _grep(c: Corpus, level: str, pat: re.Pattern, docs: list[dict], after: list | None, budget: int) -> dict:
    hits: list[dict] = []
    scanned, more = 0, False
    for d in docs:
        if after and d["path"] < after[0]:
            continue
        scanned += 1
        if level == "L2":
            lines = _lines(c, d["path"])
            spans = None
            first = after[1] + 1 if after and d["path"] == after[0] else 1
            for n in range(first, len(lines) + 1):
                if not pat.search(lines[n - 1]):
                    continue
                if len(hits) >= budget:
                    more = True
                    break
                spans = spans if spans is not None else _spans(c, d["document_id"])
                fid = _frag_at(spans, n)
                text, _ = clip(lines[n - 1].strip(), SNIPPET)
                hits.append({"level": "L2", "document_id": d["document_id"], "fragment_id": fid, "path": d["path"],
                             "line": n, "start_line": n, "end_line": n, "text": text,
                             "open": _open_hint(d["document_id"], max(1, n - 3), n + 3)})
        else:
            src = _get(c, L1, d["document_id"], ["summary_vector", "structure_vector", "structure_text"])
            items = [("title", None, src["title"]), ("description", None, src["description"])]
            items += [("summary", None, s) for s in str(src["summary"]).splitlines() or [""]]
            items += [("toc", t["fragment_id"], f"{t['title']} (lines {t['start_line']}-{t['end_line']})")
                      for t in src["toc"]]
            first = after[1] + 1 if after and d["path"] == after[0] else 0
            for k, (loc, fid, text) in enumerate(items):
                if k < first or not pat.search(text):
                    continue
                if len(hits) >= budget:
                    more = True
                    break
                clipped, _ = clip(text, SNIPPET)
                hits.append({"level": "L1", "document_id": d["document_id"], "fragment_id": fid, "path": d["path"],
                             "line": k, "location": loc, "text": clipped, "open": _open_hint(d["document_id"])})
        if more:
            break
    last = [hits[-1]["path"], hits[-1]["line"]] if hits else None
    return {"hits": hits, "more": more, "scanned": scanned, "last": last}


def _fulltext(c: Corpus, level: str, query: str, flt: list[dict], size: int, operator: str,
              after: list | None = None, ranked: bool = True) -> tuple[list[dict], int]:
    if level == "L2":
        must = {"match": {"text": {"query": query, "operator": operator}}}
        body: dict[str, Any] = {"highlight": {"fields": {"text": {"fragment_size": 200, "number_of_fragments": 1}}}}
        sort = None if ranked else [{"path": "asc"}, {"start_line": "asc"}]
    else:
        must = {"multi_match": {"query": query, "operator": operator,
                                "fields": ["title^3", "description", "summary", "toc_text"]}}
        body = {}
        sort = None if ranked else [{"path": "asc"}]
    kw: dict[str, Any] = dict(body)
    if sort:
        kw["sort"] = sort
    if after:
        kw["search_after"] = after
    r = c.es.search(index=L2 if level == "L2" else L1, query={"bool": {"must": [must], "filter": flt}},
                    size=size, track_total_hits=True, _source_excludes=["vector", "summary_vector", "structure_vector",
                    "structure_text"], **kw)
    out = []
    for h in r["hits"]["hits"]:
        snip = (h.get("highlight", {}).get("text") or [None])[0]
        snip = re.sub(r"</?em>", "", snip) if snip else None
        row = (_fmt_l2 if level == "L2" else _fmt_l1)(h["_source"], h.get("_score") if ranked else None, snip)
        row["_sort"] = h.get("sort")
        out.append(row)
    return out, r["hits"]["total"]["value"]


@tool_guard
def search(c: Corpus, level: Any, method: Any, query: Any, folder: Any = "", document_id: Any = "",
           limit: Any = 10, case_sensitive: Any = False, regex: Any = False) -> ToolResult:
    level, method = _level(level), _method(method, ("fulltext", "grep", "vector"))
    folder, document_id = _folder(folder), str(document_id or "")
    q = str(query or "").strip()
    if not q:
        raise ToolFailure("invalid_argument", "query must not be empty")
    flt = _scope(folder, document_id)
    if method == "grep":
        n = check_int("limit", limit, lo=1, hi=GREP_MAX, default=10)
        res = _grep(c, level, _pattern(q, check_bool("case_sensitive", case_sensitive), check_bool("regex", regex)),
                    _docs(c, folder, document_id), None, n)
        return ToolResult.success({"level": level, "method": "grep", "hits": res["hits"],
                                   "more_matches_exist": res["more"]}, truncated=res["more"])
    n = check_int("limit", limit, lo=1, hi=SEARCH_MAX, default=10)
    if method == "fulltext":
        hits, total = _fulltext(c, level, q, flt, n, "or")
    else:
        qv = c.embedder.query(q)
        filt = {"bool": {"filter": flt}} if flt else None
        if level == "L2":
            knn: Any = {"field": "vector", "query_vector": qv, "k": n, "num_candidates": max(50, n * 10)}
            if filt:
                knn["filter"] = filt
        else:
            knn = [{"field": f, "query_vector": qv, "k": n, "num_candidates": max(50, n * 10),
                    **({"filter": filt} if filt else {})} for f in ("summary_vector", "structure_vector")]
        r = c.es.search(index=L2 if level == "L2" else L1, knn=knn, size=n,
                        _source_excludes=["vector", "summary_vector", "structure_vector", "structure_text"])
        hits = [(_fmt_l2 if level == "L2" else _fmt_l1)(h["_source"], h["_score"]) for h in r["hits"]["hits"]]
        total = len(hits)
    for h in hits:
        h.pop("_sort", None)
    return ToolResult.success({"level": level, "method": method, "hits": hits, "total_matches": total},
                              truncated=total > len(hits))


# ---------------------------------------------------------------- exhaustive
@tool_guard
def scan(c: Corpus, level: Any, method: Any, query: Any, folder: Any = "", document_id: Any = "",
         cursor: Any = None, page_size: Any = 50, case_sensitive: Any = False, regex: Any = False) -> ToolResult:
    """Complete traversal: every match in scope, page by page. No top-k, no vector, no ranking."""
    level, method = _level(level), _method(method, ("fulltext", "grep"))
    folder, document_id = _folder(folder), str(document_id or "")
    size = check_int("page_size", page_size, lo=1, hi=SCAN_PAGE_MAX, default=50)
    after = _dec(cursor)
    q = str(query or "").strip()
    if not q:
        raise ToolFailure("invalid_argument", "query must not be empty")
    docs = _docs(c, folder, document_id)
    meta = {"level": level, "method": method, "scope": {"folder": folder or "(all)", "document_id": document_id or None,
            "documents_in_scope": len(docs)}}
    if method == "grep":
        res = _grep(c, level, _pattern(q, check_bool("case_sensitive", case_sensitive), check_bool("regex", regex)),
                    docs, after, size)
        return ToolResult.success({**meta, "hits": res["hits"], "documents_scanned_this_page": res["scanned"],
                                   "next_cursor": _enc(res["last"]) if res["more"] else None, "done": not res["more"]})
    flt = _scope(folder, document_id)
    hits, total = _fulltext(c, level, q, flt, size + 1, "and", after=after, ranked=False)
    more = len(hits) > size
    hits = hits[:size]
    nxt = _enc(hits[-1]["_sort"]) if more else None
    for h in hits:
        h.pop("_sort", None)
    return ToolResult.success({**meta, "hits": hits, "matches_total_in_scope_from_cursor": total,
                               "next_cursor": nxt, "done": not more,
                               "semantics": "every fragment (L2) or document (L1) containing all query words"})
