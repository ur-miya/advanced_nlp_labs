from __future__ import annotations

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from elasticsearch import Elasticsearch

from lab2.agent import build_task_agent
from lab2.tools import build_lab2_tools
from lab3.prompts import INGEST_EXTRA, INGEST_PROMPT
from shared.catalog import find_documents, load_catalog
from shared.config import ROOT, get_settings
from shared.harness.artifacts import ArtifactStore
from shared.harness.checkpointing import open_checkpointer
from shared.harness.guardrails import ActionLog, GuardrailConfig
from shared.harness.lock import TaskLock, TaskLocked
from shared.harness.runner import (make_artifact_callback, make_compaction_callback, make_pause_callback,
                                   make_state_getter, make_state_updater, make_usage_adder, make_usage_hook, run_task)
from shared.harness.state import TaskStatus
from shared.harness.store import TaskStore
from shared.levels.chunker import chunk_text
from shared.levels.embedder import Embedder
from shared.levels.langchain_tools import build_navigation_tools
from shared.levels.schema import L0, L1, L2, create_indices
from shared.levels.tools import Corpus
from shared.mcp_bridge import McpBridge
from shared.skills import build_skill_tools, discover_skills, skills_prompt_section
from shared.tools.catalog_tool import build_catalog_tools
from shared.tools.langchain_tools import build_tools
from shared.tracing import TraceWriter

LAB3 = ROOT / "lab3"
WORKSPACE = LAB3 / "workspace"
EVIDENCE = LAB3 / "evidence"
STATE_ROOT = LAB3 / "state"


def mcp_connections(settings, workspace: Path) -> dict:
    return {"corpus_index": {"transport": "stdio", "command": sys.executable, "args": ["-m", "lab3.mcp_server"],
                             "cwd": str(ROOT), "env": {"LAB3_WORKSPACE": str(workspace), "ES_URL": settings.es_url}}}


def open_runtime(tag: str, *, working_limit: int, max_tokens: int, fresh: bool = False,
                 workspace: Path = WORKSPACE, max_total_tokens: int = 600_000) -> SimpleNamespace:
    settings = replace(get_settings(), context_budget_tokens=working_limit, llm_max_tokens=max_tokens,
                       llm_enable_thinking=False)
    es = Elasticsearch(settings.es_url, request_timeout=30)
    if not es.ping():
        raise SystemExit(f"error: Elasticsearch is not reachable at {settings.es_url}")
    state_dir = STATE_ROOT / tag
    if fresh:
        shutil.rmtree(state_dir, ignore_errors=True)
        (workspace / "catalog.json").unlink(missing_ok=True)
        create_indices(es, reset=True)
    else:
        create_indices(es)
    state_dir.mkdir(parents=True, exist_ok=True)
    (workspace / "input").mkdir(parents=True, exist_ok=True)
    (workspace / "out").mkdir(parents=True, exist_ok=True)
    tracer = TraceWriter(state_dir / "trace.jsonl", f"lab3-{tag}", secrets=[settings.llm_api_key])
    bridge = McpBridge(mcp_connections(settings, workspace))
    mcp_tools = bridge.start()
    skills = [s for s in discover_skills(ROOT / "lab1" / "skills") if s.name == "organize_files"] + \
        discover_skills(LAB3 / "skills")
    corpus = Corpus(es, Embedder(), workspace)
    move_tool = [t for t in build_tools(workspace) if t.name == "move"]
    tools = (build_lab2_tools(workspace) + move_tool + build_catalog_tools(workspace) + mcp_tools
             + build_navigation_tools(corpus) + build_skill_tools(skills))
    prompt = INGEST_PROMPT + INGEST_EXTRA + skills_prompt_section(skills)
    store = TaskStore(state_dir / "harness.sqlite")
    saver = open_checkpointer(state_dir / "checkpoints.sqlite")
    cfg = GuardrailConfig(max_model_calls=250, max_tool_calls=500, max_total_tokens=max_total_tokens,
                          reserve_output_tokens=max_tokens, max_wall_seconds=7200.0,
                          write_allowed_prefixes=("out/", "data/", "input/"))
    holder: dict = {}

    def make_agent(task_id: str):
        return build_task_agent(
            settings, workspace, working_limit=working_limit, archive_dir=state_dir / "archive", checkpointer=saver,
            tracer=tracer, usage_hook=make_usage_hook(store, task_id),
            artifact_store=ArtifactStore(state_dir / "artifacts"), on_artifact=make_artifact_callback(store, task_id),
            guardrail_config=cfg, get_state=make_state_getter(store, task_id), add_usage=make_usage_adder(store, task_id),
            update_state=make_state_updater(store, task_id), action_log=ActionLog(state_dir / "actions.sqlite"),
            on_pause=make_pause_callback(store, task_id), on_compaction=make_compaction_callback(store, task_id),
            tools_override=tools, system_prompt=prompt)

    def close() -> None:
        saver.conn.close()
        store.close()
        bridge.close()

    tracer.event(None, "ingest_runtime", tools=[t.name for t in tools], working_limit=working_limit)
    return SimpleNamespace(settings=settings, es=es, state_dir=state_dir, tracer=tracer, store=store, saver=saver,
                           make_agent=make_agent, close=close, tools=tools, workspace=workspace, holder=holder)


def scope_files(workspace: Path, scope: str) -> list[str]:
    base = workspace / "data" / scope
    return sorted(p.relative_to(workspace).as_posix() for p in base.rglob("*") if p.is_file() and p.stat().st_size > 0)


def indexed_check(workspace: Path, paths: list[str]) -> Callable[[], str | None]:
    def check() -> str | None:
        cat = load_catalog(workspace)
        missing = [p for p in paths if not any(d.current_path == p and d.indexing_status == "indexed"
                                               for d in cat.documents)]
        return None if not missing else f"{len(missing)} documents are not indexed yet, for example {missing[:3]}"
    return check


def folder_goal(scope: str, paths: list[str]) -> str:
    return (f"Ingest the corpus folder `data/{scope}/` (with subfolders) using the skill ingest_corpus. The {len(paths)} "
            "non-empty files are already organized under data/. For EVERY file: register it with catalog_upsert "
            "(category = folder path with '/' replaced by '_'), read it in ranges, write a title, a one-sentence "
            "description and a 2-3 sentence summary, and call index_document. Do not skip files and do not touch "
            "files outside this folder. Finish with a short answer.")


def input_goal(existing: list[str], n: int) -> str:
    return (f"{n} new documents are in `input/`. Organize and ingest them using the skills organize_files and "
            f"ingest_corpus. Move every file into a topic folder under data/ (existing folders: {', '.join(existing)}); "
            "documents about metrics, tracing, logging and alerting belong to `data/observability/`. Keep the file "
            "names. Register each file with catalog_upsert (pass moved_from), write a title, description and summary "
            "from what you read, and call index_document. When done input/ must be empty. Finish with a short answer.")


def run_task_for(rt: SimpleNamespace, goal: str, check: Callable[[], str | None], *, resume_id: str | None = None,
                 recursion_limit: int = 400):
    if resume_id:
        task = rt.store.get(resume_id)
        if task.status == TaskStatus.PAUSED:
            task = rt.store.update(resume_id, lambda s: s.transition(TaskStatus.QUEUED, "resume"))
    else:
        task = rt.store.create(goal)
    lock = TaskLock(rt.state_dir / f"{task.task_id}.lock")
    try:
        lock.acquire(timeout_s=0.0)
    except TaskLocked as exc:
        raise SystemExit(f"error: {exc}")
    print(f"task_id={task.task_id}", flush=True)
    agent, middleware, _ = rt.make_agent(task.task_id)
    try:
        return run_task(agent, rt.store, task.task_id, None if resume_id else goal, tracer=rt.tracer,
                        middleware=middleware, recursion_limit=recursion_limit, completion_check=check)
    finally:
        lock.release()


def post_check(rt: SimpleNamespace, paths: list[str], hashes: dict[str, str], tag: str) -> int:
    ws, es = rt.workspace, rt.es
    cat = load_catalog(ws)
    rows, problems = [], []
    for p in paths:
        recs = find_documents(cat, path=p)
        if not recs:
            problems.append(f"{p}: not in catalog")
            continue
        r = recs[0]
        twins = [d["current_path"] for d in catalog_docs(ws)
                 if d["content_hash"] == r.content_hash and d["document_id"] != r.document_id]
        if twins:
            problems.append(f"{p}: duplicates the content of {twins[:3]}")
        text = (ws / p).read_text(encoding="utf-8", errors="replace")
        expected = len(chunk_text(text))
        l2 = es.count(index=L2, query={"term": {"document_id": r.document_id}})["count"]
        try:
            l1 = es.get(index=L1, id=r.document_id)["_source"]
            l0 = es.get(index=L0, id=r.document_id)["_source"]
        except Exception:  # noqa: BLE001
            problems.append(f"{p}: missing L0 or L1 record")
            continue
        if r.indexing_status != "indexed":
            problems.append(f"{p}: catalog status {r.indexing_status}")
        if l2 != expected:
            problems.append(f"{p}: L2 has {l2} fragments, expected {expected}")
        if l1.get("summary_source") != "llm":
            problems.append(f"{p}: L1 summary is not written by the agent")
        rel = p[len("data/"):]
        if rel in hashes and not r.content_hash.endswith(hashes[rel]):
            problems.append(f"{p}: file hash differs from the frozen manifest")
        rows.append(f"| {p} | {r.document_id} | {r.category} | {l2} | {l1.get('summary_source')} |")
    rep = [f"# Ingest check: {tag}", "", f"- documents checked: {len(paths)}", f"- problems: {len(problems)}"]
    rep += [f"  - {x}" for x in problems] + ["", "| path | document_id | category | L2 | L1 summary |", "|---|---|---|---|---|"] + rows
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    out = EVIDENCE / f"ingest_{tag.replace('/', '_')}.md"
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text("\n".join(rep) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)
    print(f"checked {len(paths)} documents, problems: {len(problems)} -> {out.relative_to(ROOT)}")
    for x in problems[:10]:
        print("  -", x)
    return 1 if problems else 0


def manifest_hashes() -> dict[str, str]:
    m = json.loads((EVIDENCE / "corpus_manifest.json").read_text(encoding="utf-8"))
    return {d["path"]: d["sha256"] for d in m["documents"] + m["new_files"]}


def sha256_file(path: Path) -> str:
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def catalog_docs(workspace: Path) -> list[dict]:
    box = json.loads((workspace / "catalog.json").read_text(encoding="utf-8"))["documents"]
    return list(box) if isinstance(box, list) else list(box.values())


def catalog_hashes(workspace: Path) -> dict[str, str]:
    return {d["content_hash"].split(":")[-1]: d["document_id"] for d in catalog_docs(workspace)}


def catalog_status(workspace: Path) -> dict[str, tuple[str, str, str]]:
    return {d["content_hash"].split(":")[-1]: (d["document_id"], d["indexing_status"], d["current_path"])
            for d in catalog_docs(workspace)}
