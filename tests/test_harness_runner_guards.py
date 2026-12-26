import itertools

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from shared.harness.guardrails import GuardrailConfig, GuardrailMiddleware
from shared.harness.runner import make_pause_callback, make_state_getter, make_usage_adder, run_task
from shared.harness.scripted_model import ScriptedChatModel
from shared.harness.state import TaskStatus
from shared.harness.store import TaskStore
from shared.tools.langchain_range import build_range_tools
from shared.tracing import TraceWriter

_ids = itertools.count(1)


def call(usage=None):
    tool_call = {"name": "read_range", "args": {"path": "docs/a.txt", "start": 1, "end": 2},
                 "id": f"call_{next(_ids)}", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[tool_call], usage_metadata=usage)


def setup(tmp_path, script, cfg=None):
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    store = TaskStore(tmp_path / "h.sqlite")
    task = store.create("goal")
    model = ScriptedChatModel(script=script)
    mw = GuardrailMiddleware(config=cfg or GuardrailConfig(), workspace=tmp_path,
                             get_state=make_state_getter(store, task.task_id),
                             add_usage=make_usage_adder(store, task.task_id),
                             on_pause=make_pause_callback(store, task.task_id))
    agent = create_agent(model=model, tools=build_range_tools(tmp_path), system_prompt="sys", middleware=[mw],
                         checkpointer=InMemorySaver())
    tracer = TraceWriter(tmp_path / "t.jsonl", "s")
    return store, task, model, mw, agent, tracer


def run(store, task, agent, mw, tracer, **kwargs):
    return run_task(agent, store, task.task_id, "do it", tracer=tracer, middleware=mw, recursion_limit=60, **kwargs)


def test_a_missing_deliverable_does_not_complete_the_task(tmp_path):
    store, task, model, mw, agent, tracer = setup(tmp_path, [AIMessage(content="Done.")])
    final = run(store, task, agent, mw, tracer, completion_check=lambda: "missing out/briefing.md")
    assert final.status == TaskStatus.PAUSED and final.status_reason == "incomplete: missing out/briefing.md"
    store.close()


def test_a_complete_task_is_completed(tmp_path):
    store, task, model, mw, agent, tracer = setup(tmp_path, [AIMessage(content="Done.")])
    final = run(store, task, agent, mw, tracer, completion_check=lambda: None)
    assert final.status == TaskStatus.COMPLETED
    store.close()


def test_the_model_call_budget_pauses_the_task_before_the_next_call(tmp_path):
    cfg = GuardrailConfig(max_model_calls=2)
    store, task, model, mw, agent, tracer = setup(tmp_path, [call(), call(), call(), AIMessage(content="Done.")], cfg)
    final = run(store, task, agent, mw, tracer)
    assert final.status == TaskStatus.PAUSED and final.status_reason == "budget_model_calls_exhausted"
    assert model.cursor == 2 and final.usage.model_calls == 2
    store.close()


def test_the_token_reservation_stops_the_task_before_the_call_that_would_not_fit(tmp_path):
    cfg = GuardrailConfig(max_total_tokens=1500, reserve_output_tokens=200)
    usage = {"input_tokens": 600, "output_tokens": 100, "total_tokens": 700}
    store, task, model, mw, agent, tracer = setup(tmp_path, [call(usage), call(usage), call(usage), AIMessage(content="Done.")], cfg)
    final = run(store, task, agent, mw, tracer)
    assert final.status == TaskStatus.PAUSED and final.status_reason == "budget_tokens_exhausted"
    assert model.cursor == 2 and final.usage.input_tokens + final.usage.output_tokens == 1400
    store.close()


def test_an_external_cancel_stops_the_run_and_is_not_overwritten(tmp_path):
    holder = {}

    def cancel_then_call(messages):
        holder["store"].update(holder["task_id"], lambda s: s.transition(TaskStatus.CANCELLED, "user_request"))
        return call()

    script = [call(), cancel_then_call, AIMessage(content="Done.")]
    store, task, model, mw, agent, tracer = setup(tmp_path, script)
    holder.update(store=store, task_id=task.task_id)
    final = run(store, task, agent, mw, tracer)
    assert final.status == TaskStatus.CANCELLED and final.status_reason == "user_request"
    assert model.cursor == 2
    store.close()
