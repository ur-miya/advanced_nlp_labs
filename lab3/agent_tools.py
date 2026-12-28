# Tool sets of the deep and the exhaustive agents: evidence, plan, frozen scope, coverage by processed ranges.
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from lab3.registry import Registry
from shared.harness.state import EvidenceItem, ProcessedRange
from shared.levels import tools as T
from shared.levels.langchain_tools import (FragArgs, NoArgs, ReadArgs, ScanArgs, _mk, build_navigation_tools,
                                           build_search_tools)
from shared.levels.schema import L0, L2
from shared.results import ToolResult
from shared.tools.common import ToolFailure, check_int, tool_guard


@dataclass
class AgentCtx:
    corpus: T.Corpus
    store: Any
    registry: Registry
    task_id: str
    update_state: Callable | None = None


def merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


class EvidenceArgs(BaseModel):
    claim: str = Field(description="The statement this source supports, in your own words.")
    document_id: str
    fragment_id: str = Field(description="fragment_id of the L2 fragment that contains the lines.")
    start_line: int
    end_line: int
    quote: str = Field(default="", description="Optional exact words from those lines; checked against the source.")


class QuestionArgs(BaseModel):
    question: str = Field(description="A question the sources could not answer.")


class PlanArgs(BaseModel):
    steps: list[str] = Field(description="Sub-questions or steps of the investigation, one short sentence each.")


class FreezeArgs(BaseModel):
    folder: str = Field(default="", description="Corpus folder that defines the scope; empty is the whole corpus.")
    mode: str = Field(default="read_all", description="read_all: every L2 fragment of every document must be read; "
                      "scan: a complete untruncated L2 scan (all pages) is enough, for pure find-every-mention tasks.")


class TrackedScanArgs(BaseModel):
    level: str = Field(description="L1 or L2.")
    method: str = Field(description="fulltext (all words must occur) or grep (literal or regex).")
    query: str
    cursor: str | None = Field(default=None, description="next_cursor of the previous page; repeat until done is true.")
    page_size: int = Field(default=50, description="Matches per page, 1-100.")
    case_sensitive: bool = False
    regex: bool = False


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


@tool_guard
def save_evidence(x: AgentCtx, claim: str, document_id: str, fragment_id: str, start_line: Any, end_line: Any,
                  quote: str = "") -> ToolResult:
    if not str(claim).strip():
        raise ToolFailure("invalid_argument", "claim must not be empty")
    s = check_int("start_line", start_line, lo=1, hi=10_000_000)
    e = check_int("end_line", end_line, lo=1, hi=10_000_000)
    frag = T._get(x.corpus, L2, str(fragment_id), ["vector"])
    if frag["document_id"] != document_id:
        raise ToolFailure("mismatch", "fragment_id belongs to another document")
    if not (frag["start_line"] <= s <= e <= frag["end_line"]):
        raise ToolFailure("range_outside_fragment", f"fragment covers lines {frag['start_line']}-{frag['end_line']}")
    if quote and _norm(quote) not in _norm(" ".join(T._lines(x.corpus, frag["path"])[s - 1:e])):
        _txt = " ".join(T._lines(x.corpus, frag["path"])[s - 1:e])
        raise ToolFailure("quote_not_found", "copy the quote verbatim from lines %d-%d; those lines read: %s" % (s, e, _txt[:500]))
    item = EvidenceItem(claim=claim.strip(), source=document_id, locator=f"{fragment_id}:{s}-{e}")
    box: dict = {}

    def mut(st):
        if any((i.source, i.locator, i.claim) == (item.source, item.locator, item.claim) for i in st.evidence):
            box["dup"] = True
            return st
        return st.model_copy(update={"evidence": [*st.evidence, item]})

    new = x.update_state(mut)
    return ToolResult.success({"saved": not box.get("dup"), "locator": item.locator, "path": frag["path"],
                               "evidence_total": len(new.evidence)})


@tool_guard
def save_open_question(x: AgentCtx, question: str) -> ToolResult:
    q = str(question).strip()
    if not q:
        raise ToolFailure("invalid_argument", "question must not be empty")
    new = x.update_state(lambda st: st if f"OPEN: {q}" in st.plan else st.model_copy(update={"plan": [*st.plan, f"OPEN: {q}"][:40]}))
    return ToolResult.success({"open_questions": [p[6:] for p in new.plan if p.startswith("OPEN: ")]})


@tool_guard
def save_plan(x: AgentCtx, steps: list[str]) -> ToolResult:
    steps = [str(s).strip() for s in steps if str(s).strip()][:20]
    if not steps:
        raise ToolFailure("invalid_argument", "steps must not be empty")
    new = x.update_state(lambda st: st.model_copy(update={"plan": [*steps, *[p for p in st.plan if p.startswith("OPEN: ")]]}))
    return ToolResult.success({"plan": [p for p in new.plan if not p.startswith("OPEN: ")]})


def _record_ranges(x: AgentCtx, document_id: str, content_hash: str, start: int, end: int) -> None:
    key = (document_id, content_hash)

    def mut(st):
        mine = [(r.start, r.end) for r in st.processed_ranges if (r.document_id, r.content_hash) == key] + [(start, end)]
        rest = [r for r in st.processed_ranges if (r.document_id, r.content_hash) != key]
        merged = [ProcessedRange(document_id=document_id, content_hash=content_hash, start=a, end=b)
                  for a, b in merge_ranges(mine)]
        return st.model_copy(update={"processed_ranges": rest + merged})

    x.update_state(mut)


def _coverage_raw(x: AgentCtx) -> dict:
    meta, docs = x.registry.scope(x.task_id)
    state = x.store.get(x.task_id)
    by_doc: dict = {}
    for r in state.processed_ranges:
        by_doc.setdefault((r.document_id, r.content_hash), []).append((r.start, r.end))
    unread, total, read, full = [], 0, 0, 0
    for d in docs:
        spans = T._spans(x.corpus, d["document_id"])
        ranges = merge_ranges(by_doc.get((d["document_id"], d["content_hash"]), []))
        miss = [(s, e) for s, e, _ in spans if not any(a <= s and e <= b for a, b in ranges)]
        total += len(spans)
        read += len(spans) - len(miss)
        if miss:
            unread.append({"document_id": d["document_id"], "path": d["path"], "unread_ranges": miss})
        else:
            full += 1
    return {"folder": (meta or {}).get("folder"), "mode": (meta or {}).get("mode"), "documents_total": len(docs),
            "documents_fully_read": full, "fragments_total": total, "fragments_read": read, "unread": unread,
            "scans": x.registry.scans(x.task_id)}


@tool_guard
def freeze_scope(x: AgentCtx, folder: Any = "", mode: Any = "read_all") -> ToolResult:
    mode = str(mode or "read_all")
    if mode not in ("read_all", "scan"):
        raise ToolFailure("invalid_argument", "mode must be read_all or scan")
    meta, docs = x.registry.scope(x.task_id)
    if meta:
        return ToolResult.success({"already_frozen": True, "folder": meta["folder"] or "(all)", "mode": meta["mode"],
                                   "documents": len(docs), "fragments": sum(d["fragments"] for d in docs)})
    folder = T._folder(folder)
    flt = T._scope(folder, "")
    r = x.corpus.es.search(index=L0, query={"bool": {"filter": flt}} if flt else {"match_all": {}}, size=T.WINDOW,
                           sort=[{"path": "asc"}],
                           _source_includes=["document_id", "path", "content_hash", "fragments"])
    docs = [h["_source"] for h in r["hits"]["hits"]]
    if not docs:
        raise ToolFailure("empty_scope", f"no documents in folder {folder!r}")
    x.registry.freeze(x.task_id, folder, mode, docs)
    return ToolResult.success({"folder": folder or "(all)", "mode": mode, "documents": len(docs),
                               "fragments": sum(d["fragments"] for d in docs),
                               "paths": [d["path"] for d in docs]})


@tool_guard
def scope_status(x: AgentCtx) -> ToolResult:
    meta, _ = x.registry.scope(x.task_id)
    if not meta:
        raise ToolFailure("scope_not_frozen", "call freeze_scope first")
    cov = coverage(x)
    nxt = cov.pop("unread")
    cov["unread_documents"] = len(nxt)
    cov["next_unread"] = [{**u, "unread_ranges": u["unread_ranges"][:6]} for u in nxt[:4]]
    cov["next_step"] = ("write the final answer now" if cov["covered"] else
                        "continue scan with next_cursor until done is true" if cov["mode"] == "scan" else
                        "continue with l2_read on next_unread")
    return ToolResult.success(cov)


@tool_guard
def tracked_read(x: AgentCtx, document_id: Any, start_line: Any = 1, end_line: Any = None) -> ToolResult:
    res = T.l2_read(x.corpus, document_id, start_line, end_line)
    if res.ok:
        _record_ranges(x, str(document_id), res.data["content_hash"], res.data["start_line"], res.data["end_line"])
    return res


@tool_guard
def tracked_fragment(x: AgentCtx, fragment_id: Any, neighbors: Any = 0) -> ToolResult:
    res = T.l2_fragment(x.corpus, fragment_id, neighbors)
    if res.ok:
        frag = res.data["fragment"]
        h = T._get(x.corpus, L0, frag["document_id"])["content_hash"]
        for f in [*res.data["before"], frag, *res.data["after"]]:
            _record_ranges(x, f["document_id"], h, f["start_line"], f["end_line"])
    return res


@tool_guard
def tracked_scan(x: AgentCtx, level: Any, method: Any, query: Any, cursor: Any = None, page_size: Any = 50,
                 case_sensitive: Any = False, regex: Any = False) -> ToolResult:
    meta, _ = x.registry.scope(x.task_id)
    if not meta:
        raise ToolFailure("scope_not_frozen", "call freeze_scope first")
    res = T.scan(x.corpus, level, method, query, meta["folder"] or "", "", cursor, page_size, case_sensitive, regex)
    if res.ok:
        key = f"{str(level).upper()}/{str(method).lower()}/{query}/{int(bool(case_sensitive))}/{int(bool(regex))}"
        x.registry.record_scan(x.task_id, key, bool(cursor), res.data.get("next_cursor"), res.data["done"],
                               res.data.get("documents_scanned_this_page") or 0)
    return res


def scan_covered(cov: dict) -> bool:
    return any(str(s["key"]).startswith("L2/") and s["done"] and (s["docs_scanned"] or 0) >= cov["documents_total"]
               for s in cov["scans"])


def coverage(x: AgentCtx) -> dict:
    cov = _coverage_raw(x)
    if cov["mode"] == "scan":
        cov["covered"] = scan_covered(cov)
        cov["coverage_basis"] = ("scan mode: covered means a complete L2 scan searched every document of the scope; "
                                 "reading fragments is not required")
        cov["unread"] = []
    else:
        cov["covered"] = cov["documents_fully_read"] == cov["documents_total"]
        cov["coverage_basis"] = "read_all mode: every fragment of every document must be read with l2_read"
    return cov


def exhaustive_check(x: AgentCtx) -> Callable[[], str | None]:
    def check() -> str | None:
        meta, docs = x.registry.scope(x.task_id)
        if not meta:
            return "The scope is not frozen yet: call freeze_scope, then traverse every document."
        cov = coverage(x)
        if meta["mode"] == "read_all":
            if cov["documents_fully_read"] == cov["documents_total"]:
                return None
            u = cov["unread"]
            return (f"{len(u)} of {cov['documents_total']} documents are not fully read, for example "
                    f"{[d['path'] for d in u[:3]]}. Use scope_status and continue with l2_read.")
        done = scan_covered(cov)
        return None if done else "No complete L2 scan yet: continue scan with next_cursor until done is true."
    return check


@tool_guard
def budget_status(x: AgentCtx) -> ToolResult:
    row = x.registry.get_subtask(x.task_id)
    st = x.store.get(x.task_id)
    used = st.usage.input_tokens + st.usage.output_tokens
    return ToolResult.success({"tokens_used": used, "budget_tokens": row["budget_tokens"],
                               "percent_used": round(100 * used / row["budget_tokens"], 1),
                               "model_calls": st.usage.model_calls, "evidence_saved": len(st.evidence)})


def _evidence_tools(x: AgentCtx) -> list[StructuredTool]:
    return [
        _mk(lambda claim, document_id, fragment_id, start_line, end_line, quote="":
            save_evidence(x, claim, document_id, fragment_id, start_line, end_line, quote).to_json(),
            "record_finding", EvidenceArgs,
            "Record a verified finding (evidence reference): the claim, document_id, fragment_id and line range (the range must lie inside "
            "the fragment; an optional quote is checked against the source)."),
        _mk(lambda question: save_open_question(x, question).to_json(), "save_open_question", QuestionArgs,
            "Record a question the sources could not answer."),
        _mk(lambda: budget_status(x).to_json(), "budget_status", NoArgs,
            "Tokens used so far, the budget of this task and the percentage; check it after every round."),
    ]


def _deep_tools_raw(x: AgentCtx) -> list[StructuredTool]:
    c = x.corpus
    return (build_navigation_tools(c) + build_search_tools(c) + _evidence_tools(x) +
            [_mk(lambda steps: save_plan(x, steps).to_json(), "save_plan", PlanArgs,
                 "Store the decomposition of the investigation into sub-questions.")])


def _exhaustive_tools_raw(x: AgentCtx) -> list[StructuredTool]:
    nav = [t for t in build_navigation_tools(x.corpus) if t.name not in ("l2_read", "l2_fragment")]
    return nav + [
        _mk(lambda document_id, start_line=1, end_line=None: tracked_read(x, document_id, start_line, end_line).to_json(),
            "l2_read", ReadArgs, "L2: read original source lines (at most 120 lines per call); every read is recorded in the "
            "durable visited registry. Follow next_start."),
        _mk(lambda fragment_id, neighbors=0: tracked_fragment(x, fragment_id, neighbors).to_json(),
            "l2_fragment", FragArgs, "L2: read one fragment and optional neighbours; recorded as visited."),
        _mk(lambda folder="", mode="read_all": freeze_scope(x, folder, mode).to_json(), "freeze_scope", FreezeArgs,
            "Fix the finite scope of this task from L0 (all documents of a folder). Call it once, first."),
        _mk(lambda: scope_status(x).to_json(), "scope_status", NoArgs,
            "Coverage of the frozen scope: documents and fragments read, scans and cursors, next unread ranges."),
        _mk(lambda level, method, query, cursor=None, page_size=50, case_sensitive=False, regex=False:
            tracked_scan(x, level, method, query, cursor, page_size, case_sensitive, regex).to_json(),
            "scan", TrackedScanArgs, "Complete traversal of the frozen scope: EVERY match page by page (no top-k, no ranking, "
            "no vector). Continue with next_cursor until done is true."),
    ] + _evidence_tools(x)


def _budget_pct(x: AgentCtx) -> float:
    row = x.registry.get_subtask(x.task_id)
    st = x.store.get(x.task_id)
    return 100.0 * (st.usage.input_tokens + st.usage.output_tokens) / row["budget_tokens"]


def _with_budget(x: AgentCtx, tools: list[StructuredTool], soft: float, hard: float | None = None) -> list[StructuredTool]:
    import json as _json

    allowed = {"record_finding", "save_open_question", "save_plan", "budget_status"}
    for t in tools:
        if t.name in allowed:
            continue

        def wrapped(*a, _f=t.func, **k):
            pct = None
            try:
                pct = _budget_pct(x)
            except Exception:
                pass
            if pct is not None and hard is not None and pct >= hard:
                return _json.dumps({"ok": False, "error": {"code": "budget_reserved", "message": (
                    f"{pct:.0f}% of your token budget is used. Reading and searching are closed. Record the findings you "
                    "still hold with record_finding, then write the final answer now.")}}, ensure_ascii=False)
            out = _f(*a, **k)
            try:
                d = _json.loads(out)
                if isinstance(d, dict) and pct is not None:
                    d["budget_used_pct"] = round(pct, 1)
                    if pct >= soft:
                        d["instruction"] = (f"{pct:.0f}% of your token budget is used: stop searching, record remaining "
                                            "findings with record_finding and write the final answer.")
                    return _json.dumps(d, ensure_ascii=False)
            except Exception:
                pass
            return out

        t.func = wrapped
    return tools


def deep_tools(x: AgentCtx) -> list[StructuredTool]:
    return _with_budget(x, _deep_tools_raw(x), 35.0, 45.0)


def exhaustive_tools(x: AgentCtx) -> list[StructuredTool]:
    return _with_budget(x, _exhaustive_tools_raw(x), 75.0)
