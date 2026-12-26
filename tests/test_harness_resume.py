import subprocess
import sys
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from shared.harness.guardrails import GuardrailConfig, GuardrailMiddleware
from shared.harness.lock import TaskLock, TaskLocked
from shared.harness.runner import make_pause_callback, make_state_getter, make_usage_adder, run_task
from shared.harness.scripted_model import ScriptedChatModel
from shared.harness.state import TaskStatus
from shared.harness.store import TaskStore
from shared.tracing import TraceWriter, read_trace

ROOT = Path(__file__).resolve().parents[1]


def tc(name, args, n):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{n}", "type": "tool_call"}])


def setup(tmp_path):
    calls = []

    @tool
    def note(text: str) -> str:
        """Remember a note."""
        calls.append(text)
        return "noted"

    store = TaskStore(tmp_path / "h.sqlite")
    tid = store.create("resume test").task_id
    saver = InMemorySaver()
    model = ScriptedChatModel(script=[tc("note", {"text": "a"}, 1), tc("note", {"text": "b"}, 2), AIMessage(content="Done.")])

    def build(config):
        guard = GuardrailMiddleware(config=config, workspace=tmp_path, get_state=make_state_getter(store, tid),
                                    add_usage=make_usage_adder(store, tid), on_pause=make_pause_callback(store, tid))
        agent = create_agent(model=model, tools=[note], system_prompt="sys", middleware=[guard], checkpointer=saver)
        return agent, guard

    return store, tid, calls, build, tmp_path / "t.jsonl"


def test_resume_continues_from_the_checkpoint_without_a_second_user_message(tmp_path):
    store, tid, calls, build, trace = setup(tmp_path)
    agent, guard = build(GuardrailConfig(retry_backoff_s=0.0))
    tracer = TraceWriter(trace, "s")
    first = run_task(agent, store, tid, "Take two notes.", tracer=tracer, middleware=[guard], recursion_limit=2)
    assert first.status == TaskStatus.PAUSED and first.status_reason == "step_limit_reached" and len(calls) < 2
    store.update(tid, lambda s: s.transition(TaskStatus.QUEUED, "resumed_by_user"))
    final = run_task(agent, store, tid, None, tracer=tracer, middleware=[guard], recursion_limit=20)
    assert final.status == TaskStatus.COMPLETED and calls == ["a", "b"]
    records = read_trace(trace)
    assert sum(r["type"] == "user_message" for r in records) == 1
    resumes = [r for r in records if r["type"] == "resume"]
    assert len(resumes) == 1 and resumes[0]["mode"] == "checkpoint"
    history = agent.get_state({"configurable": {"thread_id": final.thread_id}}).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    store.close()


def test_a_budget_pause_resumes_after_the_limit_is_raised_and_keeps_the_spent_usage(tmp_path):
    store, tid, calls, build, trace = setup(tmp_path)
    tracer = TraceWriter(trace, "s")
    agent, guard = build(GuardrailConfig(max_model_calls=2, retry_backoff_s=0.0))
    first = run_task(agent, store, tid, "Take two notes.", tracer=tracer, middleware=[guard])
    assert first.status == TaskStatus.PAUSED and first.usage.model_calls == 2
    store.update(tid, lambda s: s.transition(TaskStatus.QUEUED, "resumed_by_user"))
    agent2, guard2 = build(GuardrailConfig(max_model_calls=10, retry_backoff_s=0.0))
    final = run_task(agent2, store, tid, None, tracer=tracer, middleware=[guard2])
    assert final.status == TaskStatus.COMPLETED and final.usage.model_calls == 3 and calls == ["a", "b"]
    assert [r["mode"] for r in read_trace(trace) if r["type"] == "resume"] == ["resume_message"]
    store.close()


def test_a_trace_cut_by_a_kill_is_repaired_and_still_readable(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text('{"type": "a"}\n{"type": "b", "tex', encoding="utf-8")
    TraceWriter(path, "s").event("r", "c")
    assert [r["type"] for r in read_trace(path)] == ["a", "c"]


def test_the_lock_is_held_by_a_live_process_and_freed_when_it_is_killed(tmp_path):
    path = tmp_path / "t.lock"
    code = ("import sys, time\nfrom shared.harness.lock import TaskLock\n"
            "lock = TaskLock(sys.argv[1]).acquire()\nprint('locked', flush=True)\ntime.sleep(60)\n")
    proc = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, text=True, cwd=ROOT)
    try:
        assert proc.stdout.readline().strip() == "locked"
        with pytest.raises(TaskLocked):
            TaskLock(path).acquire()
    finally:
        proc.kill()
        proc.wait(timeout=10)
    TaskLock(path).acquire(timeout_s=15).release()
