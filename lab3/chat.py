# Conversational CLI of the main agent: every user turn is a harness task. 
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Iterator

from langchain_core.messages import AIMessage

from lab1.session import get_messages
from lab3.agent_tools import AgentCtx
from lab3.delegation import build_delegation_tools, reconcile
from lab3.prompts import MAIN_PROMPT
from lab3.registry import Registry
from lab3.runtime import guard, open_agent_runtime
from shared.harness.runner import run_task
from shared.harness.state import TERMINAL_STATUSES
from shared.levels.langchain_tools import build_navigation_tools, build_search_tools
from shared.tracing import message_text

EXIT = {"exit", "quit", "/exit", "/quit"}
HELP = "Commands: exit | /tasks (subagent tasks) | !wait [seconds] (wait for running subagents) | /trace"


def _turns(scripts: list[str] | None) -> Iterator[tuple[str, bool]]:
    if scripts:
        for s in scripts:
            for raw in Path(s).read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if line and not line.startswith("#"):
                    yield line, True
        return
    while True:
        try:
            yield input("you> "), False
        except (EOFError, KeyboardInterrupt):
            print()
            return


def _tasks(rt, reg: Registry) -> None:
    rows = reg.children()
    if not rows:
        print("no subagent tasks")
    for r in rows:
        st = rt.store.get(r["task_id"])
        print(f"  {r['task_id']}  {r['kind']:<10} {st.status.value:<9} result={'yes' if r['result'] else 'no':<3} {r['request'][:60]}")


def _wait(rt, reg: Registry, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        busy = [r for r in reg.children() if r["result"] is None and
                rt.store.get(r["task_id"]).status.value not in {s.value for s in TERMINAL_STATUSES} | {"paused"}]
        if not busy:
            break
        time.sleep(2)
    _tasks(rt, reg)


def main(a) -> int:
    rt = open_agent_runtime(a.tag, trace_name="trace_main", working_limit=a.working_limit, max_tokens=a.max_tokens)
    reg = Registry(rt.state_dir / "subtasks.sqlite")
    sess_file = rt.state_dir / "session.txt"
    session = sess_file.read_text().strip() if sess_file.exists() and not a.new_session else uuid.uuid4().hex
    sess_file.write_text(session)
    child_cfg = {"working_limit": a.working_limit, "max_tokens": a.max_tokens, "recursion_limit": 400}
    turn_budget = a.turn_budget
    print(f"Lab 3 main agent (session {session[:8]}). {HELP}")
    try:
        for line, echo in _turns(a.script):
            if echo:
                print(f"you> {line}")
            low = line.strip().lower()
            if low in EXIT:
                break
            lost = reconcile(rt, reg)
            if lost:
                print(f"[recovered: the process of subagent task(s) {', '.join(t[:8] for t in lost)} is gone; "
                      "status set to paused, resume with task_resume]")
            if low == "/tasks":
                _tasks(rt, reg)
                continue
            if low == "/trace":
                print(rt.tracer.path if hasattr(rt.tracer, "path") else rt.state_dir / "trace_main.jsonl")
                continue
            if low.startswith("!wait"):
                parts = low.split()
                _wait(rt, reg, float(parts[1]) if len(parts) > 1 else 900.0)
                continue
            if not line.strip():
                continue
            task = rt.store.create(f"chat turn: {line[:100]}")
            rt.store.update(task.task_id, lambda s: s.model_copy(update={"thread_id": session}))
            tools = (build_navigation_tools(rt.corpus) + build_search_tools(rt.corpus) +
                     build_delegation_tools(rt, reg, task.task_id, turn_budget, child_cfg))
            agent, mw, _ = rt.make_agent(task.task_id, tools, MAIN_PROMPT, guard(a.max_tokens, turn_budget, model_calls=80, tool_calls=160))
            final = run_task(agent, rt.store, task.task_id, line, tracer=rt.tracer, middleware=mw, recursion_limit=150,
                             completion_check=None)
            answer = ""
            for m in reversed(get_messages(agent, session)):
                if isinstance(m, AIMessage) and not m.tool_calls:
                    answer = message_text(m).strip()
                    break
            print(f"agent> {answer or '(no answer)'}")
            u = final.usage
            print(f"[turn {task.task_id[:8]} {final.status.value} tokens={u.input_tokens}+{u.output_tokens} calls={u.model_calls}/{u.tool_calls}]")
    finally:
        rt.close()
    return 0
