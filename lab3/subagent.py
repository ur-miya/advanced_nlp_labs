# Subagent process: `python -m lab3.subagent run --task-id ID --tag TAG [--resume]`.
from __future__ import annotations

import argparse
import json
import os
import sys

from langchain_core.messages import AIMessage

from lab3.agent_tools import AgentCtx, coverage, deep_tools, exhaustive_check, exhaustive_tools
from lab3.prompts import DEEP_PROMPT, EXHAUSTIVE_PROMPT
from lab3.registry import Registry
from lab3.runtime import STATE_ROOT, guard, open_agent_runtime
from lab1.session import get_messages
from shared.harness.lock import TaskLock, TaskLocked
from shared.harness.runner import make_state_updater, make_usage_adder, run_task
from shared.harness.state import TaskStatus
from shared.tracing import message_text

NUMERIC = ("input_tokens", "output_tokens", "model_calls", "tool_calls", "steps", "cache_hits")


def _answer(agent, thread_id: str) -> str:
    for m in reversed(get_messages(agent, thread_id)):
        if isinstance(m, AIMessage) and not m.tool_calls:
            return message_text(m).strip()
    return ""


def run(task_id: str, tag: str, resume: bool) -> int:
    reg = Registry(STATE_ROOT / tag / "subtasks.sqlite")
    row = reg.get_subtask(task_id)
    if not row:
        print(f"error: unknown subtask {task_id}", file=sys.stderr)
        return 2
    cfg = json.loads(row["cfg"])
    rt = open_agent_runtime(tag, trace_name=f"trace_{row['kind']}_{task_id[:8]}", working_limit=cfg["working_limit"],
                            max_tokens=cfg["max_tokens"])
    final = None
    try:
        reg.set_pid(task_id, os.getpid())
        x = AgentCtx(rt.corpus, rt.store, reg, task_id, make_state_updater(rt.store, task_id))
        if row["kind"] == "deep":
            tools, prompt, check = deep_tools(x), DEEP_PROMPT, None
        else:
            tools, prompt, check = exhaustive_tools(x), EXHAUSTIVE_PROMPT, exhaustive_check(x)
        prompt += (f"\n\n## Task metadata\n- corpus_id: lab3\n- task_id: {task_id}\n- parent_task_id: {row['parent_task_id']}\n"
                   f"- token budget: {row['budget_tokens']}\n" + (f"- suggested scope folder: {row['folder']}\n" if row["folder"] else ""))
        agent, mw, _ = rt.make_agent(task_id, tools, prompt, guard(cfg["max_tokens"], row["budget_tokens"]))
        state = rt.store.get(task_id)
        if resume and state.status == TaskStatus.PAUSED:
            rt.store.update(task_id, lambda s: s.transition(TaskStatus.QUEUED, "resume"))
        lock = TaskLock(rt.state_dir / f"{task_id}.lock")
        try:
            lock.acquire(timeout_s=0.0)
        except TaskLocked as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 3
        rt.tracer.event(None, "subagent_start", task_id=task_id, parent_task_id=row["parent_task_id"], kind=row["kind"],
                        resume=resume, request=row["request"])
        try:
            final = run_task(agent, rt.store, task_id, None if resume else row["request"], tracer=rt.tracer, middleware=mw,
                             recursion_limit=cfg.get("recursion_limit", 400), completion_check=check)
        finally:
            lock.release()
        st = rt.store.get(task_id)
        status = {"completed": "completed", "paused": "partial"}.get(st.status.value, st.status.value)
        result = {"task_id": task_id, "parent_task_id": row["parent_task_id"], "kind": row["kind"], "status": status,
                  "status_reason": st.status_reason, "conclusions": _answer(agent, st.thread_id)[:8000],
                  "evidence": [e.model_dump() for e in st.evidence][:60],
                  "open_questions": [p[6:] for p in st.plan if p.startswith("OPEN: ")],
                  "usage": st.usage.model_dump()}
        if row["kind"] == "exhaustive" and reg.scope(task_id)[0]:
            cov = coverage(x)
            unread = cov.pop("unread")
            result["coverage"] = {**cov, "unread_documents": len(unread),
                                  "remaining": [{"path": u["path"], "unread_ranges": u["unread_ranges"][:10]} for u in unread[:30]]}
        reg.set_result(task_id, result)
        forwarded = json.loads(row["forwarded"] or "{}")
        delta = {k: getattr(st.usage, k) - forwarded.get(k, 0) for k in NUMERIC}
        make_usage_adder(rt.store, row["parent_task_id"])(delta)
        reg.set_forwarded(task_id, {k: getattr(st.usage, k) for k in NUMERIC})
        rt.tracer.event(None, "subagent_done", task_id=task_id, status=status, usage=result["usage"], forwarded=delta)
        return 0 if status in ("completed", "partial") else 1
    finally:
        rt.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab3.subagent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task-id", required=True)
    r.add_argument("--tag", default="main")
    r.add_argument("--resume", action="store_true")
    a = ap.parse_args(argv)
    return run(a.task_id, a.tag, a.resume)


if __name__ == "__main__":
    raise SystemExit(main())
