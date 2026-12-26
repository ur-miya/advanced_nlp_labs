import itertools
import json
from types import SimpleNamespace
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import Field

from lab2.scripts.make_fixtures import build_fixtures
from shared.harness.artifacts import ArtifactStore, ToolOutputMiddleware, build_artifact_tools
from shared.results import ToolResult
from shared.tools.langchain_range import build_range_tools
from shared.tracing import TraceWriter

_ids = itertools.count(1)


def request(name="read_range", call_id="c1"):
    return SimpleNamespace(tool_call={"name": name, "args": {}, "id": call_id, "type": "tool_call"})


def message(text, name="read_range", call_id="c1"):
    return ToolMessage(content=text, tool_call_id=call_id, name=name)


def envelope(text, **meta):
    return ToolResult.success({"path": "docs/a.txt", "text": text, **meta}).to_json()


def make(tmp_path, per=1000, step=2500, **kwargs):
    return ToolOutputMiddleware(ArtifactStore(tmp_path / "art"), max_result_chars=per, max_step_chars=step, **kwargs)


def call(mw, text, name="read_range", cid="c1"):
    return mw.wrap_tool_call(request(name, cid), lambda req: message(text, name, cid))


def test_store_is_idempotent_and_reads_by_offset(tmp_path):
    s = ArtifactStore(tmp_path)
    a, b = s.save("x" * 100), s.save("x" * 100)
    assert a.artifact_id == b.artifact_id and len(list(tmp_path.glob("*.txt"))) == 1
    assert s.save("y" * 100).artifact_id != a.artifact_id
    first = s.read(a.artifact_id, 0, 60)
    second = s.read(a.artifact_id, first["next_offset"], 60)
    assert first["text"] + second["text"] == "x" * 100 and second["eof"] and second["next_offset"] is None


@pytest.mark.parametrize("bad", ["../secret", "art_zz", "", "art_0123456789abcdef/../x"])
def test_store_rejects_bad_ids(tmp_path, bad):
    with pytest.raises(ValueError):
        ArtifactStore(tmp_path).read(bad)


def test_artifact_survives_a_new_store_object(tmp_path):
    ref = ArtifactStore(tmp_path).save("needle " * 50)
    assert ArtifactStore(tmp_path).read(ref.artifact_id, 7, 6)["text"] == "needle"


def test_read_artifact_tool_is_bounded_and_reports_errors(tmp_path):
    store = ArtifactStore(tmp_path)
    ref = store.save("z" * 2000)
    tool = build_artifact_tools(store, 500)[0]
    ok = json.loads(tool.invoke({"artifact_id": ref.artifact_id, "length": 5000}))
    assert ok["ok"] and len(ok["data"]["text"]) == 500 and ok["data"]["next_offset"] == 500
    assert json.loads(tool.invoke({"artifact_id": "art_0123456789abcdef"}))["error"]["code"] == "artifact_not_found"
    assert json.loads(tool.invoke({"artifact_id": ref.artifact_id, "offset": 9999}))["error"]["code"] == "offset_out_of_range"
    assert json.loads(tool.invoke({"artifact_id": "../x"}))["ok"] is False


def test_small_results_pass_unchanged(tmp_path):
    mw = make(tmp_path)
    out = call(mw, "short result")
    assert out.content == "short result"


def test_large_result_becomes_a_stub_and_the_rest_is_readable(tmp_path):
    mw = make(tmp_path)
    body = "A" * 3000 + "NEEDLE" + "B" * 100
    out = call(mw, envelope(body, start_line=5))
    data = json.loads(out.content)["data"]
    assert out.tool_call_id == "c1" and out.name == "read_range" and json.loads(out.content)["truncated"]
    assert data["shown_chars"] == 1000 == len(data["preview"]) and data["size_chars"] == len(body)
    assert data["meta"]["start_line"] == 5 and "text" not in data["meta"] and "NEEDLE" not in data["preview"]
    parts, offset = [data["preview"]], data["next_offset"]
    while offset is not None:
        chunk = mw.store.read(data["artifact_id"], offset, 700)
        parts.append(chunk["text"])
        offset = chunk["next_offset"]
    assert "".join(parts) == body


def test_step_budget_is_shared_and_reset_before_the_next_model_call(tmp_path):
    mw = make(tmp_path)
    assert call(mw, "a" * 900, cid="c1").content == "a" * 900
    assert call(mw, "b" * 900, cid="c2").content == "b" * 900
    third = json.loads(call(mw, "c" * 900, cid="c3").content)["data"]
    assert third["reason"] == "step_budget_exhausted" and third["shown_chars"] == 700
    mw.before_model({}, None)
    assert call(mw, "d" * 900, cid="c4").content == "d" * 900


def test_exempt_tool_and_commands_are_not_touched(tmp_path):
    mw = make(tmp_path)
    assert call(mw, "x" * 5000, name="read_artifact").content == "x" * 5000
    cmd = Command(update={})
    assert mw.wrap_tool_call(request(), lambda req: cmd) is cmd


def test_trace_and_callback(tmp_path):
    seen = []
    trace = tmp_path / "t.jsonl"
    mw = make(tmp_path, tracer=TraceWriter(trace, "s"), on_artifact=seen.append)
    call(mw, "q" * 3000)
    record = json.loads(trace.read_text(encoding="utf-8").splitlines()[0])
    assert record["type"] == "tool_output_limited" and record["original_chars"] == 3000 and record["shown_chars"] == 1000
    assert len(seen) == 1 and seen[0].artifact_id == record["artifact_id"]


class ScriptModel(BaseChatModel):
    script: list[Any]
    cursor: int = 0
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "script"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptModel":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        item = self.script[min(self.cursor, len(self.script) - 1)]
        self.cursor += 1
        msg = item(messages) if callable(item) else item.model_copy(update={"id": None})
        return ChatResult(generations=[ChatGeneration(message=msg)])


def tool_call(name, args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}])


def continue_reading(messages):
    last = json.loads(next(m.content for m in reversed(messages) if isinstance(m, ToolMessage)))["data"]
    return tool_call("read_artifact", {"artifact_id": last["artifact_id"], "offset": last["next_offset"], "length": 3000})


def test_agent_finds_a_fact_beyond_the_preview_through_the_artifact(tmp_path):
    root = tmp_path / "ws"
    manifest = build_fixtures(root)
    big = next(d for d in manifest["documents"] if d["path"].endswith("station_handbook.txt"))
    answer = next(f["answer"] for f in big["facts"] if f["id"] == "F5")
    store = ArtifactStore(tmp_path / "art")
    mw = ToolOutputMiddleware(store, max_result_chars=3000, max_step_chars=6000)
    script = [tool_call("read_range", {"path": big["path"], "start": 13900, "end": 14048})]
    script += [continue_reading] * 4 + [AIMessage(content="Done.")]
    model = ScriptModel(script=script)
    agent = create_agent(model=model, tools=build_range_tools(root) + build_artifact_tools(store, 3000),
                         system_prompt="sys", middleware=[mw], checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "t"}, "recursion_limit": 60}
    agent.invoke({"messages": [HumanMessage("find the audit officer")]}, config)
    tools_out = [m for m in agent.get_state(config).values["messages"] if isinstance(m, ToolMessage)]
    first = json.loads(tools_out[0].content)["data"]
    assert len(tools_out[0].content) < 4000 and first["reason"] == "result_too_large" and answer not in first["preview"]
    assert answer not in "".join(m.content for m in tools_out[:1])
    assert any(answer in json.loads(m.content)["data"]["text"] for m in tools_out[1:])
