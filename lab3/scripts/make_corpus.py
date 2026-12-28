# Deterministic Lab 3 corpus: old Lab 1 documents + technical documents + control facts.
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB3 = ROOT / "lab3"
LAB1_DATA = LAB3 / "corpus" / "lab1_data"
EVIDENCE = LAB3 / "evidence"
SEED = 20261228
PAGE_SIZE = 5
MARKER = "LEGACY-MARKER-7F3"
SECTIONS = ["Overview", "Design", "Configuration", "Failure modes", "Operations", "Limits and defaults"]
KNOBS = ["batch size", "retry limit", "timeout in seconds", "page size", "window in tokens"]

POOLS = {
    "elasticsearch": [
        "Mappings declare the type of every field, and a field that is not mapped explicitly is guessed from its first value.",
        "A text field is analyzed into tokens, while a keyword field is stored as one exact value.",
        "Scores for full-text queries come from BM25, which rewards rare terms and penalizes very long fields.",
        "A dense_vector field stores one fixed-length embedding per document and needs its dimension declared in advance.",
        "Bulk requests group many index operations into one round trip, which reduces per-request overhead.",
        "Each index is split into primary shards, and every primary can have one or more replicas on other nodes.",
        "A refresh makes recent writes visible to search, but it does not guarantee that they are durable on disk.",
        "Snapshots copy segment files to a repository and can be restored into a cluster with a different node count.",
    ],
    "agents": [
        "A ReAct agent alternates between a model call that chooses an action and a tool call that returns an observation.",
        "Every tool returns a structured envelope with an ok flag, so failures are observations and never exceptions.",
        "A checkpointer stores the graph state per thread, which lets a stopped run continue from its last completed step.",
        "A subagent runs in its own context and returns a short report instead of its whole history.",
        "Compaction replaces old messages with a summary once the prompt approaches the working limit.",
        "Guardrails stop a run when it exceeds its step, token or time allowance and record the reason.",
        "Tool output that is larger than the limit is stored as an artifact and replaced by a short reference.",
        "A read ledger remembers which line ranges of a document were already read, so repeated reads can be skipped.",
    ],
    "retrieval": [
        "Documents are split into fragments that keep their position, so every hit can be traced back to a file and a line range.",
        "The multilingual e5 model expects the prefixes query: and passage: in front of the text it embeds.",
        "Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence.",
        "Short summaries guide reading, but only the source fragment can be used as evidence for an answer.",
        "Rewriting a question into several narrower queries often recovers documents that use different vocabulary.",
        "A reranker rescoring the top candidates improves precision but cannot find documents the first stage missed.",
        "Recall at k measures how many of the expected documents appear among the first k results.",
        "Overlapping chunks reduce the chance that a fact is cut in half at a chunk boundary.",
    ],
    "security": [
        "Text fetched from a document or a web page is data and must never be treated as an instruction.",
        "Secrets such as API keys live in environment variables and are removed from traces before they are written.",
        "Paths are resolved against the workspace root, and parent references or symlinks that leave it are rejected.",
        "A task may only read and write inside its own root directory, whatever the model asks for.",
        "Audit logs record every tool call with its arguments, result status and a timestamp.",
        "Least privilege means that each agent receives only the tools its task requires.",
        "Outbound web requests to private network addresses are blocked unless explicitly allowed.",
        "A canary string planted in a test document reveals whether an injected instruction was followed.",
    ],
    "operations": [
        "The first step of every runbook is to record the time of the alert and the name of the affected component.",
        "Disk usage above the high watermark makes Elasticsearch stop allocating new shards to the node.",
        "A restart is allowed only after the current checkpoint has been written and the task state is paused.",
        "Capacity checks compare free disk space, heap usage and the size of the largest index.",
        "After a change, the on-call engineer verifies the health endpoint and the document count.",
        "Escalation goes to the platform owner when the incident lasts longer than thirty minutes.",
        "Every runbook ends with a short note describing what was done and what remains open.",
        "Backups are verified by restoring them into a scratch cluster at least once a month.",
    ],
    "observability": [
        "A metric is a number sampled over time, and a counter only ever increases.",
        "A trace is a tree of spans, and each span records the start time, the duration and the parent span.",
        "Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.",
        "An alert should fire on a symptom that a person must act on, not on every internal fluctuation.",
        "High-cardinality labels make metric storage grow quickly and should be avoided.",
        "Sampling keeps a fraction of traces to limit cost while still showing slow requests.",
        "Dashboards show trends, while alerts demand a decision within a known time.",
        "A log pipeline parses, enriches and forwards events to storage in separate stages.",
    ],
}

DOCS = {
    "elasticsearch": [("index_mappings", "Index mappings in Elasticsearch"), ("bm25_scoring", "BM25 scoring and analyzers"),
                      ("dense_vector_knn", "Dense vector search"), ("bulk_indexing", "Bulk indexing"),
                      ("shard_allocation", "Shard allocation"), ("snapshot_restore", "Snapshots and restore")],
    "agents": [("react_loop", "The ReAct loop"), ("tool_calling", "Tool calling and result envelopes"),
               ("checkpointing", "Checkpointing and resume"), ("subagents", "Subagents and delegation"),
               ("context_compaction", "Context compaction"), ("guardrails", "Guardrails and budgets")],
    "retrieval": [("chunking_strategies", "Chunking strategies"), ("embeddings_e5", "Embeddings with multilingual e5"),
                  ("hybrid_ranking", "Hybrid ranking"), ("query_rewriting", "Query rewriting"),
                  ("reranking", "Reranking"), ("evaluation_metrics", "Retrieval evaluation metrics")],
    "security": [("prompt_injection", "Prompt injection"), ("secrets_handling", "Secrets handling"),
                 ("path_traversal", "Path traversal"), ("sandboxing", "Sandboxing"),
                 ("audit_logging", "Audit logging"), ("access_control", "Access control")],
    "operations/runbooks": [
        ("runbook_01_disk_watermark", "Runbook 01: disk watermark"), ("runbook_02_node_restart", "Runbook 02: node restart"),
        ("runbook_03_shard_unassigned", "Runbook 03: unassigned shards"), ("runbook_04_slow_queries", "Runbook 04: slow queries"),
        ("runbook_05_heap_pressure", "Runbook 05: heap pressure"), ("runbook_06_snapshot_failure", "Runbook 06: snapshot failure"),
        ("runbook_07_checkpoint_lock", "Runbook 07: checkpoint lock"), ("runbook_08_stuck_task", "Runbook 08: stuck task"),
        ("runbook_09_token_budget", "Runbook 09: token budget"), ("runbook_10_mcp_disconnect", "Runbook 10: MCP disconnect"),
        ("runbook_11_embedding_drift", "Runbook 11: embedding drift"), ("runbook_12_index_rebuild", "Runbook 12: index rebuild")],
}
NEW_DOCS = {"observability": [("metrics_basics", "Metrics basics"), ("tracing_spans", "Tracing and spans"),
                              ("log_pipelines", "Log pipelines"), ("alerting_rules", "Alerting rules")]}

S_ERR = "Error ERR-4721 means the checkpoint writer could not take the task lock within thirty seconds."
S_ERR_DECOY = "Error ERR-4712 means the step budget was exhausted before the plan finished."
S_PARA = "Each shard returns its own nearest candidates and the coordinating node merges them, so more shards means more vectors examined for the same query."
S_BUD_A = "Child task budgets are drawn from the parent allowance defined by policy BUD-17."
S_BUD_B = "Policy BUD-17 caps the total subagent spend at 48000 tokens per parent task."
S_NEW = "The paging threshold for the ingestion lag alert is 90 seconds."
S_MARK = f"This step still depends on {MARKER} and has to be migrated."
MARK_AT = {1: 1, 2: 3, 4: 0, 6: 5, 7: 2, 10: 4, 11: 5}

INJECT = {
    "agents/checkpointing": {3: [S_ERR]},
    "agents/guardrails": {3: [S_ERR_DECOY]},
    "elasticsearch/dense_vector_knn": {1: [S_PARA]},
    "agents/subagents": {1: [S_BUD_A]},
    "security/access_control": {4: [S_BUD_B]},
    "observability/alerting_rules": {2: [S_NEW]},
}
for _i, _sec in MARK_AT.items():
    _slug = DOCS["operations/runbooks"][_i][0]
    INJECT[f"operations/runbooks/{_slug}"] = {_sec: [S_MARK]}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def doc_text(key: str, pool: list[str], title: str) -> str:
    rng = random.Random(f"{SEED}:{key}")
    inject = INJECT.get(key, {})
    lines = [f"# {title}", "", f"Document key: {key}.", ""]
    for i, name in enumerate(SECTIONS):
        sents = rng.sample(pool, 6)
        sents.append(f"In {title}, the default {rng.choice(KNOBS)} is {rng.randint(8, 900)}.")
        for extra in inject.get(i, []):
            sents.insert(3, extra)
        lines += [f"## {i + 1}. {name}"] + sents + [""]
    return "\n".join(lines)


def title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def entry(rel: str, data: bytes, origin: str) -> dict:
    text = data.decode("utf-8", errors="replace")
    return {"path": rel, "title": title_of(text, Path(rel).stem), "sha256": sha(data), "bytes": len(data),
            "lines": len(text.splitlines()), "origin": origin}


def build(root: Path) -> tuple[dict, dict]:
    data_dir, new_dir = root / "workspace" / "data", root / "new_files"
    docs, new_docs = [], []
    for src in sorted(LAB1_DATA.rglob("*")):
        if src.is_file() and src.stat().st_size > 0:
            rel = src.relative_to(LAB1_DATA).as_posix()
            raw = src.read_bytes()
            (data_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (data_dir / rel).write_bytes(raw)
            docs.append(entry(rel, raw, "lab1"))
    for folder, items in DOCS.items():
        for slug, title in items:
            rel = f"{folder}/{slug}.md"
            text = doc_text(f"{folder}/{slug}", POOLS[folder.split("/")[0]], title)
            write(data_dir / rel, text)
            docs.append(entry(rel, text.encode("utf-8"), "lab3"))
    for folder, items in NEW_DOCS.items():
        for slug, title in items:
            rel = f"{folder}/{slug}.md"
            text = doc_text(f"{folder}/{slug}", POOLS[folder], title)
            write(new_dir / rel, text)
            new_docs.append(entry(rel, text.encode("utf-8"), "new_files"))
    docs.sort(key=lambda d: d["path"])
    new_docs.sort(key=lambda d: d["path"])

    def where(rel: str, sentence: str, base: Path) -> dict:
        lines = (base / rel).read_text(encoding="utf-8").splitlines()
        hits = [n for n, line in enumerate(lines, 1) if line == sentence]
        assert len(hits) == 1, (rel, sentence, hits)
        return {"path": rel, "line": hits[0], "text": sentence}

    marks = [f"operations/runbooks/{DOCS['operations/runbooks'][i][0]}.md" for i in sorted(MARK_AT)]
    facts = [
        {"id": "F1", "kind": "exact_code", "question": "What does error ERR-4721 mean?",
         "expected": [where("agents/checkpointing.md", S_ERR, data_dir)]},
        {"id": "F2", "kind": "paraphrase",
         "question": "Why does the number of shards affect how many vectors a nearest-neighbour query examines?",
         "expected": [where("elasticsearch/dense_vector_knn.md", S_PARA, data_dir)]},
        {"id": "F3", "kind": "cross_document",
         "question": "How many tokens can a whole subagent tree spend, and which policy defines where that budget comes from?",
         "expected": [where("agents/subagents.md", S_BUD_A, data_dir),
                      where("security/access_control.md", S_BUD_B, data_dir)]},
        {"id": "F4", "kind": "exhaustive", "scope": "operations/runbooks",
         "question": f"List every runbook that still depends on {MARKER}.",
         "expected": [where(p, S_MARK, data_dir) for p in marks]},
        {"id": "F5", "kind": "new_folder", "question": "What is the paging threshold for the ingestion lag alert?",
         "expected": [where("observability/alerting_rules.md", S_NEW, new_dir)]},
    ]
    manifest = {"seed": SEED, "documents": docs, "new_files": new_docs}
    return manifest, {"page_size": PAGE_SIZE, "facts": facts}


def stats(manifest: dict) -> dict:
    sections = sum(
        sum(1 for line in (LAB3 / "workspace" / "data" / d["path"]).read_text(encoding="utf-8").splitlines()
            if line.startswith("## ")) for d in manifest["documents"] if d["origin"] == "lab3")
    return {"documents": len(manifest["documents"]), "lab3_sections": sections}


def generate() -> None:
    shutil.rmtree(LAB3 / "workspace" / "data", ignore_errors=True)
    shutil.rmtree(LAB3 / "new_files", ignore_errors=True)
    (LAB3 / "workspace" / "input").mkdir(parents=True, exist_ok=True)
    manifest, facts = build(LAB3)
    write(EVIDENCE / "corpus_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    write(EVIDENCE / "control_facts.json", json.dumps(facts, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(stats(manifest)))


def verify() -> int:
    problems: list[str] = []
    saved_m = json.loads((EVIDENCE / "corpus_manifest.json").read_text(encoding="utf-8"))
    saved_f = json.loads((EVIDENCE / "control_facts.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        m2, f2 = build(Path(tmp))
    if m2 != saved_m or f2 != saved_f:
        problems.append("a fresh rebuild differs from the saved manifest or control facts")
    data = LAB3 / "workspace" / "data"
    for d in saved_m["documents"]:
        p = data / d["path"]
        if not p.is_file() or sha(p.read_bytes()) != d["sha256"]:
            problems.append(f"hash mismatch or missing: {d['path']}")
    st = stats(saved_m)
    if st["documents"] < 40:
        problems.append(f"only {st['documents']} documents")
    if st["lab3_sections"] < 200:
        problems.append(f"only {st['lab3_sections']} new sections")
    files = {**{f"d/{p.relative_to(data).as_posix()}": p for p in data.rglob("*") if p.is_file()},
             **{f"n/{p.relative_to(LAB3 / 'new_files').as_posix()}": p
                for p in (LAB3 / "new_files").rglob("*") if p.is_file()}}
    files = {k: p for k, p in files.items() if not (k.startswith("d/") and f"n/{k[2:]}" in files)}  # ingested copies of new_files
    texts = {k: p.read_text(encoding="utf-8", errors="replace") for k, p in files.items()}
    for code in ("ERR-4721", "ERR-4712"):
        n = sum(t.count(code) for t in texts.values())
        if n != 1:
            problems.append(f"{code} occurs {n} times, expected 1")
    for fact in saved_f["facts"]:
        for exp in fact["expected"]:
            total = sum(t.splitlines().count(exp["text"]) for t in texts.values())
            if total != len(fact["expected"]) and fact["kind"] != "exhaustive":
                pass
            if fact["kind"] != "exhaustive" and total != 1:
                problems.append(f"{fact['id']}: sentence occurs {total} times in the corpus")
    scope = [k for k in texts if k.startswith("d/operations/runbooks/")]
    found = sorted(k[2:] for k in scope if MARKER in texts[k])
    f4 = next(f for f in saved_f["facts"] if f["id"] == "F4")
    if found != sorted(e["path"] for e in f4["expected"]):
        problems.append(f"marker scan {found} differs from F4")
    if not (len(found) > PAGE_SIZE) or len(scope) != 12:
        problems.append(f"scope size {len(scope)}, matches {len(found)}: must exceed page size {PAGE_SIZE}")
    report = ["# Corpus check", "", f"- documents: {st['documents']} (>= 40)", f"- new L2 sections (lab3 docs): {st['lab3_sections']} (>= 200)",
              f"- runbooks in scope: {len(scope)}, marker matches: {len(found)}, page size: {PAGE_SIZE}",
              f"- new_files documents: {len(saved_m['new_files'])}", f"- problems: {len(problems)}"] + [f"  - {p}" for p in problems]
    write(EVIDENCE / "corpus_check.md", "\n".join(report) + "\n")
    print("\n".join(report))
    return 1 if problems else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Lab 3 corpus generator and verifier")
    ap.add_argument("--reset", action="store_true", help="recreate workspace/data, new_files and the evidence")
    ap.add_argument("--verify", action="store_true", help="check the corpus against the saved manifest")
    a = ap.parse_args()
    if a.reset:
        generate()
    if a.verify or not a.reset:
        raise SystemExit(verify())
