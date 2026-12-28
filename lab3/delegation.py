from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from lab3.agent_tools import AgentCtx, coverage
from lab3.registry import Registry
from lab3.runtime import STATE_ROOT
from shared.config import ROOT
from shared.harness.lock import TaskLock, TaskLocked
from shared.harness.state import TaskStatus
from shared.levels.langchain_tools import _mk
from shared.results import ToolResult
from shared.tools.common import ToolFailure, check_int, tool_guard

MIN_CHILD_BUDGET = 20_000


class DeepArgs(BaseModel):
    request: str = Field(description="The user's assignment in natural language, with everything the subagent needs.")
    budget_tokens: int = Field(default=300_000, description="Token budget of the subagent.")


class ExhaustiveArgs(DeepArgs):
    folder: str = Field(default="", description="Corpus folder to traverse if the user named one; empty lets the subagent decide.")
    budget_tokens: int = Field(default=400_000, description="Token budget of the subagent.")


class TaskArgs(BaseModel):
    task_id: str


class ResumeArgs(TaskArgs):
    extra_budget_tokens: int = Field(default=0, description="Tokens to add to the budget before continuing.")


class NoArgs(BaseModel):
    pass


def spawn(tag: str, task_id: str, resume: bool = False) -> int:
    log = open(STATE_ROOT / tag / f"sub_{task_id[:8]}.log", "ab")
    cmd = [sys.executable, "-m", "lab3.subagent", "run", "--task-id", task_id, "--tag", tag] + (["--resume"] if resume else [])
    kw: dict[str, Any] = {}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=log, stderr=log, stdin=subprocess.DEVNULL, **kw)
    return p.pid


def _tokens(u) -> int:
    return u.input_tokens + u.output_tokens


def process_alive(rt, task_id: str) -> bool:
    lock = TaskLock(rt.state_dir / f"{task_id}.lock")
    try:
        lock.acquire(timeout_s=0.0)
    except TaskLocked:
        return True
    lock.release()
    return False


def reconcile(rt, reg: Registry) -> list[str]:
    """Mark subtasks whose process is gone as paused (process_lost) so they can be resumed."""
    lost = []
    for r in reg.children():
        if r["result"] is not None:
            continue
        if rt.store.get(r["task_id"]).status == TaskStatus.RUNNING and not process_alive(rt, r["task_id"]):
            rt.store.update(r["task_id"], lambda s: s.transition(TaskStatus.PAUSED, "process_lost"))
            rt.tracer.event(None, "subagent_process_lost", task_id=r["task_id"])
            lost.append(r["task_id"])
    return lost


def build_delegation_tools(rt, reg: Registry, parent_id: str, parent_budget: int, child_cfg: dict) -> list[StructuredTool]:
    def start(kind: str, request: str, folder: str, budget: Any) -> ToolResult:
        req = str(request or "").strip()
        if not req:
            return ToolResult.fail("invalid_argument", "request must not be empty")
        want = check_int("budget_tokens", budget, lo=MIN_CHILD_BUDGET, hi=2_000_000)
        remaining = parent_budget - _tokens(rt.store.get(parent_id).usage)
        if remaining < MIN_CHILD_BUDGET:
            return ToolResult.fail("parent_budget_exhausted", "the parent task has no budget left for a subagent")
        budget = min(want, remaining)
        child = rt.store.create(req)
        reg.add_subtask(child.task_id, parent_id, kind, req, folder, budget, child_cfg)
        pid = spawn(rt.tag, child.task_id)
        reg.set_pid(child.task_id, pid)
        rt.tracer.event(None, "delegate", kind=kind, task_id=child.task_id, parent_task_id=parent_id, request=req,
                        folder=folder, budget_tokens=budget, pid=pid)
        return ToolResult.success({"task_id": child.task_id, "kind": kind, "status": "started", "budget_tokens": budget,
                                   "note": "running in a separate process; use task_status and task_result"})

    def info(task_id: str) -> tuple[dict, Any]:
        row = reg.get_subtask(str(task_id))
        if not row:
            raise ToolFailure("not_found", f"unknown task_id {task_id!r}")
        return row, rt.store.get(row["task_id"])

    @tool_guard
    def status(task_id: str) -> ToolResult:
        reconcile(rt, reg)
        row, st = info(task_id)
        d = {"task_id": row["task_id"], "kind": row["kind"], "parent_task_id": row["parent_task_id"],
             "status": st.status.value, "status_reason": st.status_reason, "result_ready": row["result"] is not None,
             "tokens_used": _tokens(st.usage), "budget_tokens": row["budget_tokens"], "model_calls": st.usage.model_calls,
             "evidence_saved": len(st.evidence)}
        meta, _ = reg.scope(row["task_id"])
        if row["kind"] == "exhaustive" and meta:
            cov = coverage(AgentCtx(rt.corpus, rt.store, reg, row["task_id"]))
            d["coverage"] = {k: cov[k] for k in ("documents_total", "documents_fully_read", "fragments_total", "fragments_read")}
        return ToolResult.success(d)

    @tool_guard
    def result(task_id: str) -> ToolResult:
        row, st = info(task_id)
        if row["result"] is None:
            return ToolResult.success({"task_id": row["task_id"], "ready": False, "status": st.status.value,
                                       "note": "no result yet; check task_status later"})
        return ToolResult.success({"ready": True, **json.loads(row["result"])})

    @tool_guard
    def resume(task_id: str, extra_budget_tokens: Any = 0) -> ToolResult:
        reconcile(rt, reg)
        row, st = info(task_id)
        extra = check_int("extra_budget_tokens", extra_budget_tokens, lo=0, hi=2_000_000, default=0)
        if st.status != TaskStatus.PAUSED:
            return ToolResult.fail("not_paused", f"the task is {st.status.value}; only paused tasks can be resumed")
        reg.set_budget(row["task_id"], row["budget_tokens"] + extra)
        reg.clear_result(row["task_id"])
        pid = spawn(rt.tag, row["task_id"], resume=True)
        reg.set_pid(row["task_id"], pid)
        import time as _time
        for _ in range(300):
            if rt.store.get(row["task_id"]).status != TaskStatus.PAUSED:
                break
            _time.sleep(0.1)
        rt.tracer.event(None, "delegate_resume", task_id=row["task_id"], parent_task_id=parent_id, extra_budget=extra, pid=pid)
        return ToolResult.success({"task_id": row["task_id"], "status": "resumed", "budget_tokens": row["budget_tokens"] + extra})

    @tool_guard
    def listing() -> ToolResult:
        reconcile(rt, reg)
        rows = []
        for r in reg.children():
            st = rt.store.get(r["task_id"])
            rows.append({"task_id": r["task_id"], "kind": r["kind"], "status": st.status.value,
                         "result_ready": r["result"] is not None, "request": r["request"][:100]})
        return ToolResult.success({"tasks": rows})

    return [
        _mk(lambda request, budget_tokens=300_000: start("deep", request, "", budget_tokens).to_json(), "delegate_deep",
            DeepArgs, "Start a deep-search subagent for a complex question. Pass the user's request in natural language. "
            "Returns a task_id immediately; the work runs in the background."),
        _mk(lambda request, folder="", budget_tokens=400_000: start("exhaustive", request, folder, budget_tokens).to_json(),
            "delegate_exhaustive", ExhaustiveArgs, "Start an exhaustive-search subagent that reads or scans EVERY document of a scope "
            "without top-k. Pass the user's request in natural language (and the folder if named). Returns a task_id immediately."),
        _mk(lambda task_id: status(task_id).to_json(), "task_status", TaskArgs, "Status, spending and coverage of a subagent task."),
        _mk(lambda task_id: result(task_id).to_json(), "task_result", TaskArgs,
            "Result of a finished subagent task: status, conclusions, evidence references, open questions, usage, coverage."),
        _mk(lambda task_id, extra_budget_tokens=0: resume(task_id, extra_budget_tokens).to_json(), "task_resume", ResumeArgs,
            "Continue a paused (partial) subagent task, optionally with extra token budget."),
        _mk(lambda: listing().to_json(), "list_tasks", NoArgs, "All subagent tasks with their status."),
    ]
