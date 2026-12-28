from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from elasticsearch import helpers

from shared.levels.chunker import chunk_text, fragment_id
from shared.levels.schema import L0, L1, L2


def _stub_summary(frags) -> str:
    pick = frags[1] if len(frags) > 1 else frags[0]
    body = " ".join(l.strip() for l in pick.text.splitlines() if l.strip() and not l.startswith("#"))
    return body[:300]


def index_document(es, embedder, workspace: Path | str, rel_path: str, document_id: str, *,
                   title: str | None = None, description: str | None = None,
                   summary: str | None = None) -> dict[str, Any]:
    raw = (Path(workspace) / "data" / rel_path).read_bytes()
    text = raw.decode("utf-8", errors="replace")
    frags = chunk_text(text)
    if not frags:
        return {"document_id": document_id, "path": rel_path, "fragments": 0, "skipped": "no text"}
    folder = rel_path.rpartition("/")[0]
    title = title or next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), Path(rel_path).stem)
    summary_source = "llm" if summary else "stub"
    summary = summary or _stub_summary(frags)
    description = description or f"{title} ({folder or 'root'})"
    ids = [fragment_id(document_id, f.start_line, f.end_line) for f in frags]
    vectors = embedder.passages([f.text for f in frags])
    toc, toc_seen = [], set()
    for f, fid in zip(frags, ids):
        if f.section_idx not in toc_seen:
            toc_seen.add(f.section_idx)
            toc.append({"fragment_id": fid, "section_idx": f.section_idx, "title": f.section_title,
                        "start_line": f.start_line, "end_line": f.end_line})
    toc_text = "\n".join(f"{t['title']} (lines {t['start_line']}-{t['end_line']})" for t in toc)
    structure = f"{title}\n{description}\n{summary}\n{toc_text}"
    sv, st = embedder.passages([f"{title}. {summary}", f"{title}. {toc_text}"])
    actions = []
    for k, (f, fid, vec) in enumerate(zip(frags, ids, vectors)):
        actions.append({"_index": L2, "_id": fid, "_source": {
            "fragment_id": fid, "document_id": document_id, "path": rel_path, "folder": folder,
            "section_idx": f.section_idx, "section_title": f.section_title, "part": f.part,
            "start_line": f.start_line, "end_line": f.end_line,
            "prev_id": ids[k - 1] if k else None, "next_id": ids[k + 1] if k + 1 < len(ids) else None,
            "text": f.text, "vector": vec}})
    actions.append({"_index": L1, "_id": document_id, "_source": {
        "document_id": document_id, "path": rel_path, "folder": folder, "title": title,
        "description": description, "summary": summary, "summary_source": summary_source,
        "toc_text": toc_text, "structure_text": structure, "toc": toc,
        "summary_vector": sv, "structure_vector": st}})
    actions.append({"_index": L0, "_id": document_id, "_source": {
        "document_id": document_id, "path": rel_path, "folder": folder, "title": title,
        "content_hash": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "lines": len(text.splitlines()),
        "sections": len(toc), "fragments": len(frags)}})
    helpers.bulk(es, actions)
    return {"document_id": document_id, "path": rel_path, "fragments": len(frags), "sections": len(toc)}
