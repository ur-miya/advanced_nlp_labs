import json

import pytest
from langchain.messages import RemoveMessage
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from shared.harness.budget import BudgetConfig, BudgetTracker, TokenCounter
from shared.harness.compaction import (
    CONTEXT_FLAG,
    CompactionFailed,
    CompactionMiddleware,
    LLMSummarizer,
    chunk_rendered,
    is_context_message,
    make_context_message,
    missing_sections,
    plan_cutoff,
    render_message,
)

COUNTER = TokenCounter(force_fallback=True)
CFG = BudgetConfig(context_window=262144, working_limit=4096, reserve_output=512, safety_margin=256)
VALID = "## Goal\ng\n## Constraints\nc\n## Decisions\nd\n## Facts\nf\n## Progress\np\n## Open questions\nq"


def words(n):
    return "alpha " * n


def unit(call_ids, size, name="read_range"):
    calls = [{"name": name, "args": {}, "id": cid, "type": "tool_call"} for cid in call_ids]
    return [AIMessage(content="", tool_calls=calls)] + [
        ToolMessage(content=words(size), tool_call_id=cid, name=name) for cid in call_ids
    ]


def assert_valid(messages):
    pending = set()
    for m in messages:
        if isinstance(m, ToolMessage):
            assert m.tool_call_id in pending, "orphan tool result"
            pending.discard(m.tool_call_id)
        else:
            assert not pending, "tool calls without results"
            if isinstance(m, AIMessage):
                pending.update(tc["id"] for tc in m.tool_calls)
    assert not pending


def make_body():
    return unit(["a1", "a2"], 300) + [AIMessage(content="note")] + unit(["b1"], 500) + unit(["c1", "c2", "c3"], 200)


@pytest.mark.parametrize("keep", range(0, 4000, 150))
def test_cutoff_never_splits_a_tool_call_from_its_results(keep):
    body = make_body()
    cut = plan_cutoff(body, COUNTER, keep)
    assert cut in (3, 4, 6)
    assert_valid(body[:cut])
    assert_valid(body[cut:])


def test_cutoff_extremes_and_nothing_to_compact():
    body = make_body()
    assert plan_cutoff(body, COUNTER, 10**9) == 3
    assert plan_cutoff(body, COUNTER, 0) == 6
    assert plan_cutoff(unit(["a"], 100), COUNTER, 0) == 0
    assert plan_cutoff([], COUNTER, 0) == 0
    assert plan_cutoff([HumanMessage("x")], COUNTER, 0) == 0


def test_tool_results_are_rendered_as_text_with_location():
    env = {"ok": True, "error": None, "truncated": False,
           "data": {"path": "docs/a.txt", "start_line": 5, "end_line": 9, "page_start": 2, "page_end": 2,
                    "text": "fact line"}}
    out = render_message(ToolMessage(content=json.dumps(env), tool_call_id="c", name="read_range"))
    assert "docs/a.txt lines 5-9 pages 2-2" in out and "fact line" in out and '"ok"' not in out
    env["data"]["text"] = "x" * 5000
    clipped = render_message(ToolMessage(content=json.dumps(env), tool_call_id="c", name="read_range"), 1000)
    assert "clipped 4000 chars" in clipped


def test_chunks_respect_the_token_limit():
    chunks = chunk_rendered([words(300) for _ in range(10)], COUNTER, 1000)
    assert len(chunks) > 1 and all(COUNTER.text(c) <= 1000 for c in chunks)
    assert COUNTER.text(chunk_rendered([words(5000)], COUNTER, 500)[0]) <= 500


def test_summary_sections_and_context_message():
    assert missing_sections(VALID) == []
    assert len(missing_sections("## Goal\nx")) == 5
    ctx = make_context_message("task text", VALID, 2)
    assert is_context_message(ctx) and not is_context_message(HumanMessage("task text"))
    assert ctx.content.startswith("task text") and ctx.additional_kwargs[CONTEXT_FLAG]["compactions"] == 2


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def invoke(self, messages):
        self.prompts.append(messages)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return AIMessage(content=reply)


def summarizer(llm, cfg=CFG, **kwargs):
    return LLMSummarizer(llm, BudgetTracker(cfg, COUNTER), summary_cap_tokens=300, **kwargs)


def test_summarizer_folds_in_chunks_and_every_call_fits_the_budget():
    llm = FakeLLM(VALID)
    used = []
    s = summarizer(llm, usage_hook=used.append)
    msgs = [ToolMessage(content=words(700), tool_call_id=f"c{i}", name="x") for i in range(20)]
    assert s(task="task text", summary="", messages=msgs) == VALID
    assert s.calls == len(llm.prompts) == len(used) > 3
    assert all(COUNTER.messages(p) <= CFG.prompt_limit for p in llm.prompts)
    assert "Current summary:\n" + VALID in llm.prompts[-1][1].content


def test_invalid_summary_is_retried_once_then_fails():
    llm = FakeLLM("no sections here", VALID)
    s = summarizer(llm)
    assert s(task="t", summary="", messages=[HumanMessage("hello")]) == VALID and s.calls == 2
    repaired = summarizer(FakeLLM("no sections"))(task="t", summary=VALID, messages=[HumanMessage("hello")])
    assert missing_sections(repaired) == [] and "## Facts\nf" in repaired
    with pytest.raises(CompactionFailed) as err:
        summarizer(FakeLLM("   "))(task="t", summary="", messages=[HumanMessage("hello")])
    assert err.value.reason == "summary_invalid"


def test_compaction_call_that_cannot_fit_is_refused_without_calling_the_model():
    small = BudgetConfig(262144, 1024, 256, 128)
    llm = FakeLLM(VALID)
    with pytest.raises(CompactionFailed) as err:
        summarizer(llm, small)(task="t", summary="", messages=[HumanMessage("x")])
    assert err.value.reason == "compaction_budget_too_small" and llm.prompts == []


def never(**kwargs):
    raise AssertionError("the summarizer must not be called")


def make_mw(fn, tmp_path, **kwargs):
    pauses = []
    mw = CompactionMiddleware(tracker=BudgetTracker(CFG, COUNTER), summarizer=fn, archive_dir=tmp_path,
                              system="sys", on_pause=pauses.append, **kwargs)
    return mw, pauses


def test_small_history_is_left_alone_and_soft_threshold_does_not_pause(tmp_path):
    mw, pauses = make_mw(never, tmp_path)
    assert mw.before_model({"messages": [HumanMessage("hi")]}, None) is None
    soft = [HumanMessage("task")] + unit(["a"], 1900)
    assert mw.before_model({"messages": soft}, None) is None and pauses == []


def test_hard_limit_without_a_safe_cutoff_pauses_with_a_reason(tmp_path):
    mw, pauses = make_mw(never, tmp_path)
    out = mw.before_model({"messages": [HumanMessage("task")] + unit(["a"], 2300)}, None)
    assert pauses == ["no_safe_cutoff"] and out["jump_to"] == "end"
    assert out["messages"][-1].content.startswith("Task paused: no_safe_cutoff")


def test_compaction_replaces_the_history_archives_it_and_folds_the_old_summary(tmp_path):
    seen = []

    def fn(*, task, summary, messages, run_id=None):
        seen.append((task, summary, len(messages)))
        return VALID

    mw, pauses = make_mw(fn, tmp_path, keep_tail_tokens=1000)
    msgs = [HumanMessage("task text")] + unit(["a"], 1000) + unit(["b"], 1000)
    out = mw.before_model({"messages": msgs}, None)
    assert isinstance(out["messages"][0], RemoveMessage) and pauses == []
    ctx, tail = out["messages"][1], out["messages"][2:]
    assert is_context_message(ctx) and ctx.additional_kwargs[CONTEXT_FLAG]["task"] == "task text"
    assert_valid(tail) and assert_valid([ctx, *tail])
    assert len((tmp_path / "compaction_001.jsonl").read_text(encoding="utf-8").splitlines()) == 2

    out2 = mw.before_model({"messages": [ctx, *tail] + unit(["c"], 1000)}, None)
    assert out2["messages"][1].additional_kwargs[CONTEXT_FLAG]["compactions"] == 2
    assert seen == [("task text", "", 2), ("task text", VALID, 2)]
    assert (tmp_path / "compaction_002.jsonl").exists()


def test_oversized_summary_pauses_after_compaction(tmp_path):
    def fn(*, task, summary, messages, run_id=None):
        return "## Goal\ng\n## Constraints\nc\n## Decisions\nd\n## Facts\n" + words(4000) + "\n## Progress\np\n## Open questions\nq"

    mw, pauses = make_mw(fn, tmp_path, keep_tail_tokens=1000)
    msgs = [HumanMessage("task text")] + unit(["a"], 1000) + unit(["b"], 1000)
    out = mw.before_model({"messages": msgs}, None)
    assert pauses == ["context_does_not_fit_after_compaction"] and out["jump_to"] == "end"
    assert isinstance(out["messages"][0], RemoveMessage)


def test_kept_tail_loses_stale_usage_metadata(tmp_path):
    def fn(*, task, summary, messages, run_id=None):
        return VALID

    mw, _ = make_mw(fn, tmp_path, keep_tail_tokens=1000)
    stale = AIMessage(content="", tool_calls=[{"name": "read_range", "args": {}, "id": "b", "type": "tool_call"}],
                      usage_metadata={"input_tokens": 3000, "output_tokens": 5, "total_tokens": 3005})
    msgs = ([HumanMessage("task text")] + unit(["a"], 1000)
            + [stale, ToolMessage(content=words(1000), tool_call_id="b", name="read_range")])
    out = mw.before_model({"messages": msgs}, None)
    kept = [m for m in out["messages"][2:] if isinstance(m, AIMessage)]
    assert kept and all(m.usage_metadata is None for m in kept)



def test_headings_with_colons_numbers_and_bold_are_accepted():
    text = "## Goal:\ng\n### 2. Constraints\nc\n**Decisions**\nd\n## Facts - confirmed\nf\n## Progress\np\n## Open Questions\nq"
    assert missing_sections(text) == []
    assert missing_sections("Goal: g\nFacts: f") != []


def test_repair_keeps_the_sections_of_the_reply_and_fills_the_rest_from_the_previous_summary():
    from shared.harness.compaction import repair_summary

    previous = VALID.replace("\nf\n", "\nold fact\n")
    repaired = repair_summary(previous, "## Facts\nnew fact\n## Progress\nread page 3")
    assert "## Facts\nnew fact" in repaired and "## Progress\nread page 3" in repaired
    assert "## Goal\ng" in repaired and missing_sections(repaired) == []
    assert "(none)" in repair_summary("", "## Facts\nx")
