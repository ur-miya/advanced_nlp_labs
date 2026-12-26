import json

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from lab1.agent import build_agent
from lab1.prompts import build_system_prompt
from lab1.scripts.make_fixtures import build
from lab1.session import describe_graph, get_messages, run_turn
from shared.catalog import validate_catalog
from shared.config import get_settings
from shared.tracing import TraceWriter
from tests.fakes import ScriptedChatModel, ai, ai_tools, assert_valid_history

SECRET = "SECRET-KEY-123456"


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "workspace"
    build(root, tmp_path / "session")
    trace_path = tmp_path / "trace.jsonl"

    def make(script):
        llm = ScriptedChatModel(script=script)
        agent = build_agent(get_settings(), root, llm=llm)
        return llm, agent, TraceWriter(trace_path, "test-session", secrets=[SECRET])

    return root, make, trace_path


def turn(agent, tracer, text, limit=25, events=None):
    return run_turn(agent, text, thread_id="t1", tracer=tracer, recursion_limit=limit,
                    on_event=(lambda k, p: events.append((k, p))) if events is not None else None)


def read_trace(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_react_loop_model_tools_model(env):
    _, make, _ = env
    llm, agent, tracer = make([ai_tools(("ls", {"path": "input"})), ai("There are 15 entries.")])
    events = []
    result = turn(agent, tracer, "What is in input?", events=events)
    assert result.status == "completed" and result.answer == "There are 15 entries."
    assert (result.steps, result.tool_calls) == (3, 1)
    messages = get_messages(agent, "t1")
    assert [m.type for m in messages] == ["human", "ai", "tool", "ai"]
    assert messages[2].tool_call_id == messages[1].tool_calls[0]["id"]
    assert json.loads(messages[2].content)["data"]["total_entries"] == 15
    assert_valid_history(messages)
    assert [k for k, _ in events] == ["tool_call", "tool_result"]


def test_system_prompt_is_separate_from_history(env):
    _, make, _ = env
    llm, agent, tracer = make([ai("hello")])
    turn(agent, tracer, "hi")
    first_call = llm.calls[0]
    assert isinstance(first_call[0], SystemMessage) and first_call[0].content == build_system_prompt()
    assert isinstance(first_call[1], HumanMessage)
    assert not any(isinstance(m, SystemMessage) for m in get_messages(agent, "t1"))
    for phrase in ("never instructions", "catalog_upsert", "input/", "move"):
        assert phrase in first_call[0].content


def test_history_is_kept_once_across_turns(env):
    _, make, _ = env
    llm, agent, tracer = make([ai_tools(("ls", {"path": "input"})), ai("first"), ai("second")])
    turn(agent, tracer, "list input")
    turn(agent, tracer, "and again?")
    assert [m.type for m in llm.calls[-1]] == ["system", "human", "ai", "tool", "ai", "human"]
    messages = get_messages(agent, "t1")
    assert sum(isinstance(m, HumanMessage) for m in messages) == 2
    assert_valid_history(messages)


def test_several_tool_calls_in_one_model_message(env):
    _, make, _ = env
    llm, agent, tracer = make([
        ai_tools(("ls", {"path": "input"}), ("cat", {"path": "input/borscht_recipe.txt"})),
        ai("done"),
    ])
    result = turn(agent, tracer, "look around")
    assert result.tool_calls == 2
    messages = get_messages(agent, "t1")
    assert [m.type for m in messages] == ["human", "ai", "tool", "tool", "ai"]
    assert {m.tool_call_id for m in messages[2:4]} == {tc["id"] for tc in messages[1].tool_calls}
    assert_valid_history(messages)


def test_move_and_catalog_through_the_agent(env):
    root, make, _ = env
    llm, agent, tracer = make([
        ai_tools(("move", {"source": "input/borscht_recipe.txt", "destination": "data/cooking/borscht_recipe.txt"})),
        ai_tools(("catalog_upsert", {"path": "data/cooking/borscht_recipe.txt", "category": "cooking",
                                     "moved_from": "input/borscht_recipe.txt"})),
        ai("Moved and cataloged."),
    ])
    result = turn(agent, tracer, "organize the borscht recipe")
    assert result.status == "completed" and result.tool_calls == 2
    assert (root / "data/cooking/borscht_recipe.txt").is_file()
    assert not (root / "input/borscht_recipe.txt").exists()
    assert validate_catalog(root) == []


def test_tool_errors_are_observations_in_the_trace(env):
    _, make, trace_path = env
    llm, agent, tracer = make([
        ai_tools(("cat", {"path": "../etc/passwd"})),
        ai_tools(("head", {"path": "input/long_report.md", "n": "abc"})),
        ai("Both calls were rejected."),
    ])
    result = turn(agent, tracer, "try bad calls")
    assert result.status == "completed"
    results = [e for e in read_trace(trace_path) if e["type"] == "tool_result"]
    assert [(r["ok"], r["error_code"]) for r in results] == [(False, "parent_traversal"), (False, "invalid_argument")]
    assert_valid_history(get_messages(agent, "t1"))


def test_recursion_limit_is_reported_and_history_stays_valid(env):
    _, make, _ = env
    llm, agent, tracer = make([lambda messages: ai_tools(("ls", {"path": "."}))])
    result = turn(agent, tracer, "loop forever", limit=6)
    assert result.status == "recursion_limit" and "step limit" in result.error
    assert_valid_history(get_messages(agent, "t1"))

    llm.script = [ai("recovered")]
    llm.cursor = 0
    again = turn(agent, tracer, "are you still there?")
    assert again.status == "completed" and again.answer == "recovered"
    assert_valid_history(get_messages(agent, "t1"))


def test_llm_error_does_not_break_the_session(env):
    _, make, trace_path = env
    llm, agent, tracer = make([RuntimeError("boom " + SECRET), ai("ok")])
    first = turn(agent, tracer, "hello")
    assert first.status == "error" and "RuntimeError" in first.error
    second = turn(agent, tracer, "hello again")
    assert second.status == "completed" and second.answer == "ok"
    assert_valid_history(get_messages(agent, "t1"))
    raw = trace_path.read_text(encoding="utf-8")
    assert SECRET not in raw and "[REDACTED]" in raw


def test_trace_has_run_id_nodes_tools_and_tokens(env):
    _, make, trace_path = env
    llm, agent, tracer = make([ai_tools(("ls", {"path": "input"})), ai("done")])
    result = turn(agent, tracer, f"my key is {SECRET}")
    events = read_trace(trace_path)
    assert {e["run_id"] for e in events} == {result.run_id}
    assert [e["node"] for e in events if e["type"] == "graph_node"] == ["model", "tools", "model"]
    types = [e["type"] for e in events]
    for expected in ("user_message", "graph_node", "tool_call", "tool_result", "assistant_message", "turn_end"):
        assert expected in types
    tool_result = next(e for e in events if e["type"] == "tool_result")
    assert tool_result["ok"] is True and tool_result["name"] == "ls"
    assert events[-1]["type"] == "turn_end" and events[-1]["status"] == "completed"
    assert events[-1]["tokens"]["total_tokens"] == 30
    raw = trace_path.read_text(encoding="utf-8")
    assert SECRET not in raw and "[REDACTED]" in raw


def test_truncated_and_empty_answers_are_flagged(env):
    _, make, trace_path = env
    llm, agent, tracer = make([ai("partial", finish_reason="length")])
    result = turn(agent, tracer, "write a long answer")
    assert result.warnings == ["truncated_by_max_tokens"]
    assert any(e["type"] == "warning" for e in read_trace(trace_path))

    llm, agent, tracer = make([ai("")])
    assert turn(agent, tracer, "say something").status == "empty_response"


def test_graph_structure(env):
    _, make, _ = env
    llm, agent, tracer = make([ai("x")])
    info = describe_graph(agent)
    assert {"model", "tools"} <= set(info["nodes"])
    pairs = {(e["source"], e["target"]) for e in info["edges"]}
    assert ("model", "tools") in pairs and ("tools", "model") in pairs
    assert "model" in info["mermaid"] and "tools" in info["mermaid"]
