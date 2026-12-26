import json
from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from shared.config import get_settings
from shared.harness.budget import (
    BudgetConfig,
    BudgetExceeded,
    BudgetTracker,
    TokenCounter,
    record_usage,
    usage_of,
)
from shared.harness.state import TaskState
from shared.tools.langchain_range import build_range_tools
from shared.tracing import TraceWriter

CFG = BudgetConfig(context_window=262144, working_limit=4096, reserve_output=512, safety_margin=256)


def words(n: int) -> str:
    return "alpha " * n


def tracker(**kwargs) -> BudgetTracker:
    return BudgetTracker(CFG, TokenCounter(force_fallback=True), **kwargs)


def ai_with_usage(text: str, input_tokens: int) -> AIMessage:
    return AIMessage(content=text, usage_metadata={"input_tokens": input_tokens, "output_tokens": 5,
                                                   "total_tokens": input_tokens + 5})


def test_config_rejects_limit_above_window_and_tiny_prompt():
    with pytest.raises(ValueError, match="exceeds the model context window"):
        BudgetConfig(context_window=1000, working_limit=2000, reserve_output=100)
    with pytest.raises(ValueError, match="prompt limit"):
        BudgetConfig(context_window=10000, working_limit=600, reserve_output=400, safety_margin=200)


def test_config_from_settings():
    s = replace(get_settings(), llm_context_window=100000, context_budget_tokens=8000, llm_max_tokens=1000)
    cfg = BudgetConfig.from_settings(s)
    assert (cfg.working_limit, cfg.reserve_output, cfg.prompt_limit) == (8000, 1000, 6744)
    with pytest.raises(ValueError):
        BudgetConfig.from_settings(replace(s, context_budget_tokens=4096, llm_max_tokens=4096))


def test_counters():
    fallback = TokenCounter(force_fallback=True)
    assert fallback.text("abcd" * 10) == 10 and not fallback.exact_tokenizer
    assert TokenCounter().text("hello world") > 0


def test_tool_schemas_and_tool_calls_are_counted(tmp_path):
    c = TokenCounter(force_fallback=True)
    tools = build_range_tools(tmp_path)
    assert c.tools(tools) > 100 and c.tools(tools[:1]) < c.tools(tools)
    call = AIMessage(content="", tool_calls=[{"name": "read_range", "args": {"path": "a"}, "id": "c1",
                                              "type": "tool_call"}])
    assert c.message(call) > c.message(AIMessage(content=""))


def test_decisions_follow_thresholds():
    t = tracker()
    assert t.check(system=words(100), messages=[HumanMessage(words(100))]).action == "allow"
    soft = t.check(messages=[HumanMessage(words(1900))])
    assert (soft.action, soft.reason) == ("compact", "above_compaction_threshold")
    assert t.check(messages=[HumanMessage(words(1900))], can_compact=False).action == "allow"
    hard = t.check(messages=[HumanMessage(words(2300))])
    assert (hard.action, hard.reason) == ("compact", "prompt_exceeds_limit")
    refused = t.check(messages=[HumanMessage(words(2300))], can_compact=False)
    assert (refused.action, refused.reason) == ("refuse", "prompt_exceeds_limit")


def test_fixed_overhead_alone_can_make_the_call_impossible():
    decision = tracker().check(system=words(2300), messages=[])
    assert (decision.action, decision.reason) == ("refuse", "fixed_overhead_exceeds_limit")


def test_server_usage_has_priority_over_the_local_estimate():
    t = tracker()
    msgs = [HumanMessage(words(1000)), ai_with_usage("ok", 3000), HumanMessage("next")]
    b = t.measure(messages=msgs)
    assert b.source == "usage+delta" and 3000 <= b.prompt_tokens <= 3100
    assert t.check(messages=msgs).action == "compact"
    assert t.check(messages=[HumanMessage("hi"), AIMessage("ok"), HumanMessage("next")]).action == "allow"


def test_calibration_is_learned_from_usage_and_reused():
    t = tracker()
    base = HumanMessage(words(400))  # 604 estimated tokens
    anchored = t.measure(messages=[base, ai_with_usage("ok", 906)])
    assert anchored.calibration == pytest.approx(1.5)
    later = t.measure(messages=[HumanMessage(words(400))])
    assert later.source == "estimate" and later.prompt_tokens == 906


def test_guard_refuses_before_the_model_is_called():
    t = tracker()
    calls = []

    def call_model(messages):
        t.guard(messages=messages, can_compact=False)
        calls.append(len(messages))

    call_model([HumanMessage(words(100))])
    with pytest.raises(BudgetExceeded) as err:
        call_model([HumanMessage(words(3000))])
    assert calls == [1] and err.value.decision.reason == "prompt_exceeds_limit"
    assert "refused" in str(err.value)


def test_every_check_is_traced(tmp_path):
    path = tmp_path / "t.jsonl"
    t = tracker(tracer=TraceWriter(path, "s1"))
    for n in (10, 1900, 3000):
        t.check(messages=[HumanMessage(words(n))], run_id="r1")
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [r["type"] for r in records] == ["budget_check"] * 3
    assert [r["call_index"] for r in records] == [1, 2, 3]
    assert [r["action"] for r in records] == ["allow", "compact", "compact"]
    assert set(records[0]["components"]) == {"system", "skills", "tools", "summary", "history"}


def test_record_usage_accumulates_in_the_task_state():
    state = TaskState.new("g")
    state = record_usage(state, ai_with_usage("x", 100))
    state = record_usage(state, AIMessage(content="no usage"))
    assert (state.usage.input_tokens, state.usage.output_tokens, state.usage.model_calls) == (100, 5, 2)
    assert usage_of(AIMessage(content="y")) is None


def test_initial_calibration_scales_the_first_estimate():
    import math

    from shared.harness.budget import DEFAULT_CALIBRATION

    t = BudgetTracker(CFG, TokenCounter(force_fallback=True), initial_calibration=DEFAULT_CALIBRATION)
    b = t.measure(messages=[HumanMessage(words(1000))])
    assert b.source == "estimate" and b.prompt_tokens == math.ceil(1504 * DEFAULT_CALIBRATION)


def test_stale_usage_anchor_is_ignored():
    b = tracker().measure(messages=[HumanMessage("hi"), ai_with_usage("ok", 5000), HumanMessage("next")])
    assert b.source == "estimate" and b.prompt_tokens < 100
