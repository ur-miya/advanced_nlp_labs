from __future__ import annotations

import json
import threading

from elasticsearch import Elasticsearch
from temporalio import activity
from temporalio.exceptions import ApplicationError

from lab3 import ingest_runner as R
from lab3.mcp_server import IndexService
from lab4.activities import _start_heartbeats
from lab4.topics_agent import (MERGE_BUDGET, MERGE_JOB, PART_BUDGET, TOPICS_ROOT, add_excerpts, load_cards,
                               open_topics_runtime, run_job, validate_merge, validate_part)
from lab4.topics_core import (TopicStore, apply_merge, atomic_write, attach_evidence, build_merge_request,
                              build_part_request, flatten_drafts, freeze_corpus, parse_part_answer, publish_report,
                              run_key_for)
from lab4.workflows import TOPICS_FREEZE, TOPICS_MERGE, TOPICS_PART, TOPICS_PUBLISH
from shared.catalog import upsert_document
from shared.config import get_settings
from shared.harness.lock import TaskLocked
from shared.levels.embedder import Embedder
from shared.tools.common import ToolFailure

PART_MAX_ATTEMPTS = 4


def _attempt() -> int:
    try:
        return activity.info().attempt
    except RuntimeError:
        return PART_MAX_ATTEMPTS

def _part_meta(a: dict) -> dict:
    u = a.get("usage") or {}
    return {"part_no": a["part_no"], "status": a["status"], "task_id": a["task_id"], "topics": len(a["topics"]),
            "unassigned": len(a["unassigned"]), "tokens": u.get("input_tokens", 0) + u.get("output_tokens", 0)}


def _attempt_recorder(store: TopicStore, run_key: str, job_no: int):
    info = activity.info()
    return lambda tid, resumed: store.record_attempt(run_key, job_no, info.attempt, tid, resumed,
                                                     info.workflow_id, info.workflow_run_id)


@activity.defn(name=TOPICS_FREEZE)
def topics_freeze_activity(workflow_id: str) -> dict:
    run_key = run_key_for(workflow_id)
    es = Elasticsearch(get_settings().es_url, request_timeout=30)
    scope = TopicStore(TOPICS_ROOT).freeze(run_key, workflow_id, lambda: freeze_corpus(es))
    return {"run_key": run_key, "documents": len(scope["documents"]), "parts": len(scope["parts"])}


@activity.defn(name=TOPICS_PART)
def topics_part_activity(run_key: str, part_no: int) -> dict:
    store = TopicStore(TOPICS_ROOT)
    cached = store.load_part(run_key, part_no)
    if cached:
        return _part_meta(cached)
    scope = store.scope(run_key)
    if scope is None:
        raise ApplicationError(f"run {run_key} has no frozen scope", type="NonRetryable", non_retryable=True)
    ids = scope["parts"][part_no]
    stop = threading.Event()
    _start_heartbeats(stop)
    rt = None
    try:
        rt = open_topics_runtime(f"trace_{run_key}_p{part_no:02d}")
        request = build_part_request(scope, part_no, load_cards(rt, ids))
        res = run_job(rt, store, run_key, part_no, request, PART_BUDGET, validate_part(ids),
                      on_attempt=_attempt_recorder(store, run_key, part_no))
        if res["status"] not in ("completed", "paused"):
            raise ApplicationError(f"part {part_no} ended as {res['status']}: {res['status_reason']}",
                                   type="PartFailed")
        if res["status"] == "paused" and "model_unavailable" in (res["status_reason"] or ""):
            raise ApplicationError(f"part {part_no}: {res['status_reason']}", type="ModelUnavailable")
        parsed = (parse_part_answer(res["answer"], ids) if res["status"] == "completed"
                  else {"topics": [], "unassigned": list(ids), "problem": res["status_reason"]})
        topics = add_excerpts(rt, attach_evidence(parsed["topics"], res["evidence"]))
    except SystemExit as exc:
        raise ApplicationError(f"runtime unavailable: {exc}", type="RuntimeUnavailable") from exc
    except TaskLocked as exc:
        raise ApplicationError(str(exc), type="TaskLocked") from exc
    finally:
        stop.set()
        if rt is not None:
            rt.close()
    incomplete = not (res["status"] == "completed" and not parsed["problem"])
    if incomplete and _attempt() < PART_MAX_ATTEMPTS:
        raise ApplicationError(f"part {part_no} incomplete: {parsed['problem']}", type="PartIncomplete")
    artifact = {"part_no": part_no, "status": "done" if res["status"] == "completed" and not parsed["problem"] else "partial",
                "task_id": res["task_id"], "harness_status": res["status"], "topics": topics,
                "unassigned": parsed["unassigned"], "problem": parsed["problem"], "usage": res["usage"]}
    store.save_part(run_key, part_no, artifact)
    return _part_meta(artifact)


@activity.defn(name=TOPICS_MERGE)
def topics_merge_activity(run_key: str) -> dict:
    store = TopicStore(TOPICS_ROOT)
    target = store.run_dir(run_key) / "analysis.json"
    if target.exists():
        return json.loads(target.read_text("utf-8"))["meta"]
    scope = store.scope(run_key)
    parts = {}
    for n in range(len(scope["parts"])):
        got = store.load_part(run_key, n)
        if got and got["topics"]:
            parts[n] = got["topics"]
    flat = flatten_drafts(parts)
    problem, merge_task = None, None
    if len(flat) <= 1:
        topics, _ = apply_merge(flat, '{"topics": []}')
    else:
        stop = threading.Event()
        _start_heartbeats(stop)
        rt = None
        try:
            rt = open_topics_runtime(f"trace_{run_key}_merge")
            res = run_job(rt, store, run_key, MERGE_JOB, build_merge_request(flat), MERGE_BUDGET, validate_merge,
                          on_attempt=_attempt_recorder(store, run_key, MERGE_JOB))
            merge_task = res["task_id"]
            if res["status"] == "paused" and "model_unavailable" in (res["status_reason"] or ""):
                raise ApplicationError(f"merge: {res['status_reason']}", type="ModelUnavailable")
            topics, problem = apply_merge(flat, res["answer"] if res["status"] == "completed" else "")
        except SystemExit as exc:
            raise ApplicationError(f"runtime unavailable: {exc}", type="RuntimeUnavailable") from exc
        except TaskLocked as exc:
            raise ApplicationError(str(exc), type="TaskLocked") from exc
        finally:
            stop.set()
            if rt is not None:
                rt.close()
    meta = {"run_key": run_key, "topics": len(topics), "drafts": len(flat), "merge_task_id": merge_task,
            "merge_problem": problem}
    atomic_write(target, json.dumps({"topics": topics, "notes": [problem] if problem else [], "meta": meta},
                                    ensure_ascii=False, indent=1))
    return meta


@activity.defn(name=TOPICS_PUBLISH)
def topics_publish_activity(run_key: str, failed_parts: list[int]) -> dict:
    store = TopicStore(TOPICS_ROOT)
    scope = store.scope(run_key)
    analysis = json.loads((store.run_dir(run_key) / "analysis.json").read_text("utf-8"))
    notes = list(analysis.get("notes", []))
    for n in range(len(scope["parts"])):
        got = store.load_part(run_key, n)
        if got and got.get("problem"):
            notes.append(f"part {n}: {got['problem']}")
    stop = threading.Event()
    _start_heartbeats(stop)
    try:
        es = Elasticsearch(get_settings().es_url, request_timeout=30)
        svc = IndexService(R.WORKSPACE, es, Embedder())
        out = publish_report(R.WORKSPACE, store, scope, analysis["topics"], failed_parts,
                             upsert_fn=upsert_document, index_fn=svc.index, notes=notes)
    except ToolFailure as exc:
        raise ApplicationError(f"publication failed: {exc}", type="PublishFailed") from exc
    finally:
        stop.set()
    return {"run_key": run_key, "status": out["status"], "covered": out["covered"], "total": out["total"],
            "report_path": out["report"]["path"], "report_document_id": out["report"]["document_id"]}