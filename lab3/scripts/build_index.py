# Build L0/L1/L2 from the frozen manifest (reference loader) and verify the result without an LLM.
from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter
from pathlib import Path

from elasticsearch import Elasticsearch, helpers

from shared.config import get_settings
from shared.levels.chunker import chunk_text
from shared.levels.embedder import DIMS, Embedder
from shared.levels.ingest import index_document
from shared.levels.schema import L0, L1, L2, create_indices

LAB3 = Path(__file__).resolve().parents[1]
WORKSPACE = LAB3 / "workspace"
EVIDENCE = LAB3 / "evidence"
NS = uuid.UUID("3b1c0f5e-7a64-4c1e-9f3a-5d2e8a6b7c10")


def doc_id(path: str) -> str:
    from shared.catalog import find_documents, load_catalog
    if (WORKSPACE / "catalog.json").exists():
        found = find_documents(load_catalog(WORKSPACE), path=f"data/{path}")
        if found:
            return found[0].document_id
    return str(uuid.uuid5(NS, path))


def build(es, manifest: dict) -> None:
    create_indices(es, reset=True)
    emb = Embedder()
    for d in manifest["documents"]:
        r = index_document(es, emb, WORKSPACE, d["path"], doc_id(d["path"]), title=d["title"])
        print(r)
    for name in (L0, L1, L2):
        es.indices.refresh(index=name)


def verify(es, manifest: dict) -> int:
    problems: list[str] = []
    emb = Embedder()
    counts = {n: es.count(index=n)["count"] for n in (L0, L1, L2)}
    if counts[L0] != counts[L1] or counts[L0] == 0:
        problems.append(f"L0/L1 counts differ or are empty: {counts}")
    per_folder: Counter = Counter()
    total_expected = 0
    for d in manifest["documents"]:
        did = doc_id(d["path"])
        text = (WORKSPACE / "data" / d["path"]).read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        expected = chunk_text(text)
        total_expected += len(expected)
        hits = sorted((h["_source"] for h in helpers.scan(
            es, index=L2, query={"query": {"term": {"document_id": did}}}, _source_excludes=["vector"])),
            key=lambda s: s["start_line"])
        if len(hits) != len(expected):
            problems.append(f"{d['path']}: {len(hits)} fragments in L2, expected {len(expected)}")
            continue
        covered = set()
        for k, h in enumerate(hits):
            s, e = h["start_line"], h["end_line"]
            covered.update(range(s, e + 1))
            if h["text"] != "\n".join(lines[s - 1:e]):
                problems.append(f"{d['path']}: fragment text differs from lines {s}-{e}")
            if h["prev_id"] != (hits[k - 1]["fragment_id"] if k else None) or \
               h["next_id"] != (hits[k + 1]["fragment_id"] if k + 1 < len(hits) else None):
                problems.append(f"{d['path']}: broken prev/next chain at {k}")
            per_folder[h["folder"] or "(root)"] += 1
        missing = [n for n, l in enumerate(lines, 1) if l.strip() and n not in covered]
        if missing:
            problems.append(f"{d['path']}: non-blank lines not stored in L2: {missing[:5]}")
        l1 = es.get(index=L1, id=did)["_source"]
        l0 = es.get(index=L0, id=did)["_source"]
        if l0["fragments"] != len(hits) or l0["content_hash"] != d["sha256"]:
            problems.append(f"{d['path']}: L0 record does not match L2 or the manifest hash")
        if not l1["toc"] or any(t["start_line"] < 1 for t in l1["toc"]):
            problems.append(f"{d['path']}: empty or invalid L1 toc")
    if counts[L2] != total_expected:
        problems.append(f"L2 total {counts[L2]} != expected {total_expected}")
    with_vec = es.count(index=L2, query={"exists": {"field": "vector"}})["count"]
    if with_vec != counts[L2]:
        problems.append(f"{counts[L2] - with_vec} L2 fragments without a vector")
    facts = json.loads((EVIDENCE / "control_facts.json").read_text(encoding="utf-8"))["facts"]
    f1 = next(f for f in facts if f["id"] == "F1")
    f2 = next(f for f in facts if f["id"] == "F2")
    r = es.search(index=L2, query={"match": {"text": "ERR-4721"}}, size=3, _source_excludes=["vector"])
    top = [h["_source"]["path"] for h in r["hits"]["hits"]]
    ok1 = bool(top) and top[0] == f1["expected"][0]["path"]
    if not ok1:
        problems.append(f"F1 full-text top hit {top[:1]} != {f1['expected'][0]['path']}")
    r = es.search(index=L2, knn={"field": "vector", "query_vector": emb.query(f2["question"]), "k": 5,
                                  "num_candidates": 50}, _source_excludes=["vector"])
    top2 = [h["_source"]["path"] for h in r["hits"]["hits"]]
    ok2 = f2["expected"][0]["path"] in top2
    if not ok2:
        problems.append(f"F2 expected {f2['expected'][0]['path']} not in vector top-5 {top2}")
    mapping = es.indices.get_mapping(index=L2)[L2]["mappings"]
    dims = mapping["properties"]["vector"]["dims"]
    if dims != DIMS or mapping.get("_meta", {}).get("embedding_model") is None:
        problems.append("L2 vector dims or _meta mismatch")
    rep = ["# Index check", "", f"- indices: L0={counts[L0]}, L1={counts[L1]}, L2={counts[L2]}",
           f"- L2 fragments with vectors: {with_vec}/{counts[L2]} (dims {dims})",
           "- fragments per folder: " + ", ".join(f"{k}={v}" for k, v in sorted(per_folder.items())),
           f"- F1 ERR-4721 full-text top-1 correct: {ok1}",
           f"- F2 paraphrase vector top-5 contains expected document: {ok2} ({top2})",
           f"- problems: {len(problems)}"] + [f"  - {p}" for p in problems]
    tmp = EVIDENCE / "index_check.md.tmp"
    tmp.write_text("\n".join(rep) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(EVIDENCE / "index_check.md")
    print("\n".join(rep))
    return 1 if problems else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="recreate the indices and load every document")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    es = Elasticsearch(get_settings().es_url)
    manifest = json.loads((EVIDENCE / "corpus_manifest.json").read_text(encoding="utf-8"))
    if a.reset:
        build(es, manifest)
    if a.verify or not a.reset:
        raise SystemExit(verify(es, manifest))
