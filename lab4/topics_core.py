# Corpus freeze, partitioning, run bookkeeping and deterministic report rendering.
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

REPORTS_DIR = "_reports"
L0_INDEX = "lab3_l0"
PART_SIZE = 6
SOURCE_FIELDS = ["document_id", "path", "title", "folder", "content_hash", "fragments"]

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS runs(run_key TEXT PRIMARY KEY, workflow_id TEXT, frozen_at REAL, docs INTEGER, "
    "parts INTEGER, report_path TEXT, published_at REAL, status TEXT, covered INTEGER)",
    "CREATE TABLE IF NOT EXISTS parts(run_key TEXT, part_no INTEGER, task_id TEXT, status TEXT, "
    "PRIMARY KEY(run_key, part_no))",
    "CREATE TABLE IF NOT EXISTS attempts(run_key TEXT, job_no INTEGER, attempt INTEGER, task_id TEXT, resumed INTEGER, "
    "workflow_id TEXT, run_id TEXT, ts REAL, PRIMARY KEY(run_key, job_no, attempt))",
)


def run_key_for(workflow_id: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", workflow_id).strip("-")[:60] or "run"
    return f"{slug}-{hashlib.sha256(workflow_id.encode()).hexdigest()[:6]}"


def report_rel_path(run_key: str) -> str:
    return f"{REPORTS_DIR}/topics_{run_key}.md"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def freeze_corpus(es: Any, index: str = L0_INDEX) -> list[dict]:
    docs: list[dict] = []
    after = None
    while True:
        kw: dict[str, Any] = dict(
            index=index, size=500, sort=[{"path": "asc"}], _source_includes=SOURCE_FIELDS,
            query={"bool": {"must_not": [{"prefix": {"path": f"{REPORTS_DIR}/"}}]}})
        if after:
            kw["search_after"] = after
        hits = es.search(**kw)["hits"]["hits"]
        if not hits:
            return docs
        docs += [h["_source"] for h in hits]
        after = hits[-1]["sort"]


def split_parts(docs: list[dict], size: int = PART_SIZE) -> list[list[str]]:
    ids = [d["document_id"] for d in docs]
    return [ids[i:i + size] for i in range(0, len(ids), size)]


class TopicStore:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as c:
            for stmt in SCHEMA:
                c.execute(stmt)
            c.commit()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.root / "topics.sqlite", timeout=30)
        c.row_factory = sqlite3.Row
        return c

    def run_dir(self, run_key: str) -> Path:
        d = self.root / run_key
        d.mkdir(parents=True, exist_ok=True)
        return d

    def freeze(self, run_key: str, workflow_id: str, load_docs: Callable[[], list[dict]],
               part_size: int = PART_SIZE) -> dict:
        path = self.run_dir(run_key) / "scope.json"
        if path.exists():
            return json.loads(path.read_text("utf-8"))
        docs = load_docs()
        scope = {"run_key": run_key, "workflow_id": workflow_id, "frozen_at": time.time(),
                 "documents": docs, "parts": split_parts(docs, part_size)}
        atomic_write(path, json.dumps(scope, ensure_ascii=False, indent=1))
        with closing(self._conn()) as c:
            c.execute("INSERT OR IGNORE INTO runs(run_key, workflow_id, frozen_at, docs, parts) VALUES(?,?,?,?,?)",
                      (run_key, workflow_id, scope["frozen_at"], len(docs), len(scope["parts"])))
            c.commit()
        return scope

    def part_task(self, run_key: str, part_no: int) -> str | None:
        with closing(self._conn()) as c:
            row = c.execute("SELECT task_id FROM parts WHERE run_key=? AND part_no=?", (run_key, part_no)).fetchone()
        return row["task_id"] if row else None

    def bind_part(self, run_key: str, part_no: int, task_id: str) -> str:
        with closing(self._conn()) as c:
            c.execute("INSERT OR IGNORE INTO parts VALUES(?,?,?,?)", (run_key, part_no, task_id, "bound"))
            c.commit()
        return self.part_task(run_key, part_no) or task_id

    def save_part(self, run_key: str, part_no: int, result: dict) -> None:
        atomic_write(self.run_dir(run_key) / f"part_{part_no:02d}.json", json.dumps(result, ensure_ascii=False, indent=1))
        with closing(self._conn()) as c:
            c.execute("UPDATE parts SET status=? WHERE run_key=? AND part_no=?",
                      (result.get("status", "done"), run_key, part_no))
            c.commit()

    def load_part(self, run_key: str, part_no: int) -> dict | None:
        path = self.run_dir(run_key) / f"part_{part_no:02d}.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None

    def mark_published(self, run_key: str, report_path: str, status: str, covered: int) -> None:
        with closing(self._conn()) as c:
            c.execute("UPDATE runs SET report_path=?, status=?, covered=?, published_at=COALESCE(published_at, ?) "
                      "WHERE run_key=?", (report_path, status, covered, time.time(), run_key))
            c.commit()

    def history(self) -> list[dict]:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM runs WHERE report_path IS NOT NULL ORDER BY frozen_at").fetchall()
        return [dict(r) for r in rows]

    def scope(self, run_key: str) -> dict | None:
        path = self.run_dir(run_key) / "scope.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None

    def record_attempt(self, run_key: str, job_no: int, attempt: int, task_id: str, resumed: bool,
                       workflow_id: str, run_id: str) -> None:
        with closing(self._conn()) as c:
            c.execute("INSERT OR REPLACE INTO attempts VALUES(?,?,?,?,?,?,?,?)",
                      (run_key, job_no, attempt, task_id, int(resumed), workflow_id, run_id, time.time()))
            c.commit()

    def attempts(self, run_key: str) -> list[dict]:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM attempts WHERE run_key=? ORDER BY job_no, attempt", (run_key,)).fetchall()
        return [dict(r) for r in rows]


def coverage_of(scope: dict, topics: list[dict], failed_parts: list[int]) -> dict:
    by_id = {d["document_id"]: d for d in scope["documents"]}
    covered = {d["document_id"] for t in topics for d in t.get("documents", [])} & by_id.keys()
    unread = [d for i, d in by_id.items() if i not in covered]
    return {"total": len(by_id), "covered": len(covered), "unread": unread,
            "failed_parts": sorted(failed_parts), "complete": not unread and not failed_parts}


def _oneline(text: str, limit: int = 240) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def render_report(scope: dict, topics: list[dict], failed_parts: list[int], notes: list[str] | None = None) -> str:
    cov = coverage_of(scope, topics, failed_parts)
    paths = {d["document_id"]: d["path"] for d in scope["documents"]}
    frozen = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(scope["frozen_at"]))
    out = [f"# Corpus topic report {scope['run_key']}", "",
           f"- Run: `{scope['workflow_id']}`",
           f"- Corpus frozen at (UTC): {frozen}",
           f"- Status: {'complete' if cov['complete'] else 'PARTIAL'}",
           f"- Coverage: {cov['covered']} of {cov['total']} documents assigned to topics", "", "## Topics", ""]
    for n, t in enumerate(topics, 1):
        out += [f"### {n}. {t['title']}", "", t.get("description", ""), "", "Documents:"]
        for d in t.get("documents", []):
            p = paths.get(d["document_id"], d.get("path", "?"))
            out.append(f"- [{p}](../{p}) (`{d['document_id']}`)")
        if t.get("evidence"):
            out += ["", "L2 evidence:"]
            for e in t["evidence"]:
                p = paths.get(e["document_id"], e.get("path", "?"))
                span = f"{e['start_line']}-{e['end_line']}"
                text = e.get("excerpt") or ""
                tail = f'"{_oneline(text)}"' if text else _oneline(e.get("quote", ""))
                out.append(f"- [{p} lines {span}](../{p}) fragment `{e['fragment_id']}`: {tail}")
        out.append("")
    if not cov["complete"] or notes:
        out += ["## Not covered", ""]
        out += [f"- {d['path']} (`{d['document_id']}`): no topic assigned" for d in cov["unread"]]
        out += [f"- part {n}: analysis failed or incomplete" for n in cov["failed_parts"]]
        out += [f"- {_oneline(x)}" for x in (notes or [])]
        out.append("")
    return "\n".join(out)

LATEST_REL = f"{REPORTS_DIR}/latest.md"
HISTORY_REL = f"{REPORTS_DIR}/history.md"


def _frozen(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts))


def render_latest(entry: dict | None) -> str:
    if not entry:
        return "# Latest topic report\n\nNo report has been published yet.\n"
    k = entry["run_key"]
    return "\n".join(["# Latest topic report", "", f"- Run: `{k}`",
                      f"- Corpus frozen at (UTC): {_frozen(entry['frozen_at'])}", f"- Status: {entry['status']}",
                      f"- Coverage: {entry['covered']} of {entry['docs']} documents",
                      f"- Report: [topics_{k}.md](topics_{k}.md)", ""])


def render_history(entries: list[dict]) -> str:
    out = ["# Topic report history", ""]
    for e in sorted(entries, key=lambda e: e["frozen_at"], reverse=True):
        k = e["run_key"]
        out.append(f"- {_frozen(e['frozen_at'])} UTC: [{k}](topics_{k}.md), {e['status']}, "
                   f"{e['covered']} of {e['docs']} documents")
    return "\n".join(out + [""])


def _register(workspace: Path, rel: str, text: str, title: str, description: str, summary: str,
              upsert_fn: Callable[..., Any], index_fn: Callable[..., dict]) -> dict:
    atomic_write(Path(workspace) / "data" / rel, text)
    out = upsert_fn(Path(workspace), path=f"data/{rel}", category="reports", title=title, moved_from=None, note=None)
    rec = out.record
    doc_id = rec["document_id"] if isinstance(rec, dict) else rec.document_id
    res = index_fn(f"data/{rel}", title, description, summary)
    return {"path": rel, "document_id": doc_id, "action": out.action, "indexing_status": res.get("indexing_status")}


def publish_report(workspace: Path | str, store: TopicStore, scope: dict, topics: list[dict], failed_parts: list[int],
                   *, upsert_fn: Callable[..., Any], index_fn: Callable[..., dict],
                   notes: list[str] | None = None) -> dict:
    workspace = Path(workspace)
    key = scope["run_key"]
    cov = coverage_of(scope, topics, failed_parts)
    status = "complete" if cov["complete"] else "partial"
    summary = ("Topics: " + "; ".join(t["title"] for t in topics))[:780] if topics else \
        "No topics were identified; see the coverage section of the report."
    report = _register(
        workspace, report_rel_path(key), render_report(scope, topics, failed_parts, notes), f"Topic report {key}",
        f"Corpus topic report for run {key}: {len(topics)} topics, {cov['covered']} of {cov['total']} documents "
        f"covered ({status}).", summary.ljust(20, "."), upsert_fn, index_fn)
    store.mark_published(key, report_rel_path(key), status, cov["covered"])
    entries = store.history()
    newest = max(entries, key=lambda e: e["frozen_at"])
    latest = _register(workspace, LATEST_REL, render_latest(newest), "Latest topic report",
                       "Pointer to the most recent corpus topic report.",
                       f"The latest topic report is run {newest['run_key']} with status {newest['status']}.",
                       upsert_fn, index_fn)
    history = _register(workspace, HISTORY_REL, render_history(entries), "Topic report history",
                        "List of all published corpus topic reports, newest first.",
                        f"{len(entries)} topic reports have been published so far.", upsert_fn, index_fn)
    return {"run_key": key, "status": status, "covered": cov["covered"], "total": cov["total"],
            "report": report, "latest": latest, "history": history}

def part_documents(scope: dict, part_no: int) -> list[dict]:
    by_id = {d["document_id"]: d for d in scope["documents"]}
    return [by_id[i] for i in scope["parts"][part_no]]


def make_card(l1: dict, max_sections: int = 14) -> dict:
    return {"document_id": l1.get("document_id"), "path": l1.get("path"), "title": l1.get("title", ""),
            "description": l1.get("description", ""), "summary": str(l1.get("summary", ""))[:700],
            "toc": [{k: s.get(k) for k in ("fragment_id", "title", "start_line", "end_line")}
                    for s in (l1.get("toc") or [])[:max_sections]]}


def _card_text(d: dict, card: dict | None) -> str:
    head = f"### {d['document_id']} | {d['path']}"
    if not card:
        return head + "\n(L1 card unavailable: call l1_read for this document.)"
    sections = "\n".join(f"- {s['fragment_id']} | {s['title']} | lines {s['start_line']}-{s['end_line']}"
                         for s in card["toc"])
    return (f"{head}\nTitle: {card['title']}\nDescription: {card['description']}\nSummary: {card['summary']}\n"
            f"Sections (fragment_id | title | lines):\n{sections}")


def build_part_request(scope: dict, part_no: int, cards: dict[str, dict] | None = None) -> str:
    cards = cards or {}
    body = "\n\n".join(_card_text(d, cards.get(d["document_id"])) for d in part_documents(scope, part_no))
    return (
        f"TOPIC ANALYSIS, part {part_no + 1} of {len(scope['parts'])}. Below are the L1 cards of exactly the documents "
        f"of this part. Work only with them.\n\n{body}\n\n"
        "Procedure:\n"
        "1. Group the documents into 1-4 topics; every document belongs to exactly one topic. The cards are the L1 data: "
        "do not call l1_read unless a card is marked unavailable.\n"
        "2. In ONE round, open one L2 fragment per topic with l2_fragment (several calls at once). Take fragment_id "
        "from the section list and choose the section that best supports the topic.\n"
        "3. In ONE round, call record_finding for every topic (document_id, fragment_id, a line range inside that "
        "fragment, a short quote copied from the fragment).\n"
        "4. Right after that, give the final answer: ONLY one JSON object, no code fence, no prose: "
        '{"topics": [{"title": "...", "description": "1-2 sentences", "documents": ["<document_id>"]}], '
        '"unreadable": ["<document_id>"]}. Use "unreadable" only for documents whose text could not be read.\n'
        "Read nothing else: the budget allows about five model calls.")


def _json_with(text: str, key: str) -> dict | None:
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = dec.raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and key in obj:
            return obj
    return None


def parse_part_answer(text: str, expected_ids: list[str]) -> dict:
    obj = _json_with(text, "topics")
    if obj is None:
        return {"topics": [], "unassigned": list(expected_ids), "problem": "answer is not JSON with a topics list"}
    allowed, seen, topics = set(expected_ids), set(), []
    for t in obj.get("topics") or []:
        if not isinstance(t, dict) or not str(t.get("title", "")).strip():
            continue
        docs = []
        for i in t.get("documents") or []:
            if i in allowed and i not in seen:
                seen.add(i)
                docs.append(i)
        if docs:
            topics.append({"title": str(t["title"]).strip()[:120],
                           "description": str(t.get("description", "")).strip()[:400], "documents": docs})
    missing = [i for i in expected_ids if i not in seen]
    return {"topics": topics, "unassigned": missing,
            "problem": f"{len(missing)} documents not assigned" if missing else None}


def _ev(e: dict) -> dict:
    frag, _, span = str(e.get("locator") or "").partition(":")
    a, _, b = span.partition("-")
    start = int(a) if a.isdigit() else e.get("start_line", e.get("start"))
    end = int(b) if b.isdigit() else e.get("end_line", e.get("end"))
    return {"document_id": e.get("document_id") or e.get("source"),
            "fragment_id": e.get("fragment_id") or frag or None, "start_line": start, "end_line": end,
            "quote": e.get("quote") or e.get("claim") or ""}


def attach_evidence(topics: list[dict], evidence: list[dict], per_topic: int = 3) -> list[dict]:
    normalized = [_ev(e) for e in evidence]
    out = []
    for t in topics:
        docs = set(t["documents"])
        ev = [e for e in normalized if e["document_id"] in docs and e["fragment_id"] and e["start_line"] is not None]
        out.append({**t, "evidence": ev[:per_topic]})
    return out


def flatten_drafts(parts: dict[int, list[dict]]) -> list[dict]:
    return [{"id": f"p{p:02d}t{i}", "part": p, **t} for p in sorted(parts) for i, t in enumerate(parts[p])]


def build_merge_request(flat: list[dict]) -> str:
    lines = "\n".join(f"- {t['id']} | {t['title']} | {t['description']} | {len(t['documents'])} documents" for t in flat)
    return ("TOPIC MERGE. Below are draft topics found in separate parts of a document corpus. Merge drafts that "
            "describe the same subject into corpus-level topics. Do not read documents; the draft list is all you need.\n"
            f"{lines}\n\nFinal answer: ONLY one JSON object, no code fence, no prose: "
            '{"topics": [{"title": "...", "description": "1-2 sentences", "members": ["<draft id>"]}]}. '
            "Every draft id appears in exactly one topic.")


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def apply_merge(flat: list[dict], answer: str) -> tuple[list[dict], str | None]:
    by_id = {t["id"]: t for t in flat}
    obj = _json_with(answer, "topics")
    groups: list[tuple[str, str, list[str]]] = []
    problem = None
    if obj is None:
        problem = "merge answer is not valid JSON; drafts were merged by identical title"
        by_title: dict[str, list[str]] = {}
        for t in flat:
            by_title.setdefault(_norm(t["title"]), []).append(t["id"])
        groups = [(by_id[ids[0]]["title"], by_id[ids[0]]["description"], ids) for ids in by_title.values()]
    else:
        used: set[str] = set()
        for g in obj.get("topics") or []:
            if not isinstance(g, dict) or not str(g.get("title", "")).strip():
                continue
            mem = [m for m in (g.get("members") or []) if m in by_id and m not in used]
            if mem:
                used.update(mem)
                groups.append((str(g["title"]).strip()[:120], str(g.get("description", "")).strip()[:400], mem))
        groups += [(t["title"], t["description"], [t["id"]]) for t in flat if t["id"] not in used]
    topics = []
    for title, desc, members in groups:
        docs: list[str] = []
        ev: list[dict] = []
        for m in members:
            docs += [d for d in by_id[m]["documents"] if d not in docs]
            ev += by_id[m].get("evidence", [])
        topics.append({"title": title, "description": desc, "documents": [{"document_id": d} for d in docs],
                       "evidence": ev[:6]})
    return topics, problem