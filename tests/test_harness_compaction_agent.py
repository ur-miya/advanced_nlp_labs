import itertools
import json
from pathlib import Path
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from lab2.scripts.make_fixtures import TASK_FILE, build_fixtures
from shared.harness.budget import BudgetConfig, BudgetTracker, TokenCounter
from shared.harness.compaction import CompactionMiddleware, is_context_message
from shared.harness.runner import make_compaction_callback, make_pause_callback, run_task
from shared.harness.state import TaskStatus
from shared.harness.store import TaskStore
from shared.tools.langchain_range import build_range_tools
from shared.tracing import TraceWriter, message_text

COUNTER = TokenCounter(force_fallback=True)
CFG = BudgetConfig(context_window=262144, working_limit=4096, reserve_output=512, safety_margin=256)
TASK = TASK_FILE.read_text(encoding="utf-8")
_ids = itertools.count(1)


class ScriptModel(BaseChatModel):
    script: list[Any]
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "script"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptModel":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        item = self.script[min(self.cursor, len(self.script) - 1)]
        self.cursor += 1
        return ChatResult(generations=[ChatGeneration(message=item.model_copy(update={"id": None}))])


def ai_call(path, start, end):
    call = {"name": "read_range", "args": {"path": path, "start": start, "end": end},
            "id": f"call_{next(_ids)}", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[call])


def assert_valid(messages):
    pending = set()
    for m in messages:
        if isinstance(m, ToolMessage):
            assert m.tool_call_id in pending
            pending.discard(m.tool_call_id)
        else:
            assert not pending
            if isinstance(m, AIMessage):
                pending.update(tc["id"] for tc in m.tool_calls)
    assert not pending


def fact_summarizer(answers):
    def summarize(*, task, summary, messages, run_id=None):
        facts = [ln for ln in summary.splitlines() if ln.startswith("- ")]
        for m in messages:
            if isinstance(m, ToolMessage):
                for ln in json.loads(m.content)["data"]["text"].splitlines():
                    line = "- " + ln[:200]
                    if any(a in ln for a in answers) and line not in facts:
                        facts.append(line)
        return ("## Goal\ng\n## Constraints\nc\n## Decisions\nd\n## Facts\n" + "\n".join(facts)
                + "\n## Progress\np\n## Open questions\nq")
    return summarize


def huge_summarizer(*, task, summary, messages, run_id=None):
    return "## Goal\ng\n## Constraints\nc\n## Decisions\nd\n## Facts\n" + "alpha " * 4000 + "\n## Progress\np\n## Open questions\nq"


def script_for(big):
    reads = []
    for i, fact in enumerate(big["facts"]):
        reads.append((fact["line"] - 12, fact["line"] + 14))
        if i in (0, 1):
            reads.append((1000 + i * 3000, 1026 + i * 3000))
    return [ai_call(big["path"], s, e) for s, e in reads] + [AIMessage(content="Done.")]


def build(tmp_path, root, script, summarizer, *, cfg=CFG, tracer=None, on_pause=None, on_compaction=None):
    comps, pauses = [], []

    def record(info):
        comps.append(info)
        if on_compaction:
            on_compaction(info)

    def pause(reason):
        pauses.append(reason)
        if on_pause:
            on_pause(reason)

    model = ScriptModel(script=script)
    mw = CompactionMiddleware(tracker=BudgetTracker(cfg, COUNTER, tracer=tracer), summarizer=summarizer,
                              archive_dir=tmp_path / "archive", system="sys", keep_tail_tokens=1000,
                              on_pause=pause, on_compaction=record, tracer=tracer)
    agent = create_agent(model=model, tools=build_range_tools(root), system_prompt="sys", middleware=[mw],
                         checkpointer=InMemorySaver())
    return agent, model, mw, comps, pauses


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    root = tmp_path_factory.mktemp("ws")
    manifest = build_fixtures(root)
    big = next(d for d in manifest["documents"] if d["path"].endswith("station_handbook.txt"))
    return root, big


def run(agent, text=TASK):
    config = {"configurable": {"thread_id": "t"}, "recursion_limit": 100}
    agent.invoke({"messages": [HumanMessage(text)]}, config)
    return agent.get_state(config).values["messages"]


def test_two_compactions_in_one_run_keep_the_task_and_the_facts(tmp_path, fixtures):
    root, big = fixtures
    answers = [f["answer"] for f in big["facts"]]
    trace = tmp_path / "t.jsonl"
    agent, model, mw, comps, pauses = build(tmp_path, root, script_for(big), fact_summarizer(answers),
                                            tracer=TraceWriter(trace, "s"))
    messages = run(agent)
    assert pauses == [] and len(comps) >= 2
    assert is_context_message(messages[0]) and messages[0].content.startswith(TASK)
    assert messages[0].additional_kwargs["harness_context"]["task"] == TASK
    assert all(a in "\n".join(message_text(m) for m in messages) for a in answers)
    for seen in model.seen:
        assert_valid(seen)
        assert COUNTER.messages(seen) <= CFG.prompt_limit
    assert "HB-7731-QX" in Path(comps[0]["artifact"].path).read_text(encoding="utf-8")
    records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    compactions = [r for r in records if r["type"] == "compaction"]
    assert len(compactions) >= 2 and all(r["tokens_after"] < r["tokens_before"] for r in compactions)
    assert sum(r["type"] == "budget_check" for r in records) >= len(model.seen) + len(compactions)


def test_oversized_summary_pauses_the_agent(tmp_path, fixtures):
    root, big = fixtures
    script = script_for(big)
    agent, model, mw, comps, pauses = build(tmp_path, root, script, huge_summarizer)
    messages = run(agent)
    assert pauses == ["context_does_not_fit_after_compaction"]
    assert model.cursor < len(script) and messages[-1].content.startswith("Task paused")


def test_single_oversized_result_pauses_with_a_reason(tmp_path, fixtures):
    root, big = fixtures
    small = BudgetConfig(262144, 1024, 256, 128)
    agent, model, mw, comps, pauses = build(tmp_path, root, [ai_call(big["path"], 50, 80), AIMessage(content="Done.")],
                                            fact_summarizer([]), cfg=small)
    run(agent, "Read it.")
    assert pauses == ["no_safe_cutoff"]


def test_run_task_keeps_the_task_state_in_step_with_the_agent(tmp_path, fixtures):
    root, big = fixtures
    answers = [f["answer"] for f in big["facts"]]
    with TaskStore(tmp_path / "h.sqlite") as store:
        task = store.create("goal")
        tracer = TraceWriter(tmp_path / "t.jsonl", "s")
        agent, model, mw, comps, pauses = build(
            tmp_path, root, script_for(big), fact_summarizer(answers), tracer=tracer,
            on_pause=make_pause_callback(store, task.task_id),
            on_compaction=make_compaction_callback(store, task.task_id))
        final = run_task(agent, store, task.task_id, TASK, tracer=tracer, middleware=mw, recursion_limit=100)
        assert final.status == TaskStatus.COMPLETED
        assert final.usage.tool_calls == 7 and final.usage.model_calls == 8 and final.usage.steps > 7
        assert final.processed_ranges and final.summary.startswith("## Goal")
        assert len(final.artifacts) == len(comps) >= 2


def test_run_task_marks_the_task_paused_not_completed(tmp_path, fixtures):
    root, big = fixtures
    with TaskStore(tmp_path / "h.sqlite") as store:
        task = store.create("goal")
        tracer = TraceWriter(tmp_path / "t.jsonl", "s")
        agent, model, mw, comps, pauses = build(
            tmp_path, root, script_for(big), huge_summarizer, tracer=tracer,
            on_pause=make_pause_callback(store, task.task_id),
            on_compaction=make_compaction_callback(store, task.task_id))
        final = run_task(agent, store, task.task_id, TASK, tracer=tracer, middleware=mw, recursion_limit=100)
        assert final.status == TaskStatus.PAUSED
        assert final.status_reason == "context_does_not_fit_after_compaction"
