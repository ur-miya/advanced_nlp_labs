import itertools
import json

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from lab2.scripts.fixture_server import FixtureServer
from shared.harness.artifacts import ArtifactStore, ToolOutputMiddleware, build_artifact_tools
from shared.harness.guardrails import GuardrailConfig, GuardrailMiddleware
from shared.harness.research import counts
from shared.harness.runner import (
    make_pause_callback,
    make_state_getter,
    make_state_updater,
    make_usage_adder,
    run_task,
)
from shared.harness.scripted_model import ScriptedChatModel
from shared.harness.state import TaskState, TaskStatus
from shared.harness.store import TaskStore
from shared.tools.langchain_research import build_research_tools
from shared.tools.langchain_tools import build_tools
from shared.tools.web_research import PageCache
from shared.tracing import TraceWriter

_ids = itertools.count(1)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("WEB_FETCH_ALLOW_PRIVATE", "1")
    with FixtureServer() as srv:
        yield srv


class Box:
    def __init__(self):
        self.state = TaskState.new("g")

    def update(self, fn):
        self.state = fn(self.state)
        return self.state

    def get(self):
        return self.state


def tools_for(server, box, tmp_path):
    built = build_research_tools(cache=PageCache(tmp_path / "cache"), update_state=box.update, get_state=box.get,
                                 searxng_url=server.base_url)
    return {t.name: t for t in built}


def call(tool, **args):
    return json.loads(tool.invoke(args))


def test_search_queues_results_with_reasons_and_skips_duplicates(server, tmp_path):
    box = Box()
    tools = tools_for(server, box, tmp_path)
    first = call(tools["web_search"], query="rag overview", max_results=5)
    assert first["ok"] and first["data"]["queued_new"] == 5 and first["data"]["http_requests"] == 1
    assert len(box.state.url_queue) == 5 and box.state.queries == ["rag overview"]
    assert box.state.url_queue[0].reason == "search result 1 for 'rag overview'"
    second = call(tools["web_search"], query="rag overview", max_results=20)
    assert len(second["data"]["results"]) == 8 and second["data"]["queued_new"] == 3 and second["data"]["already_queued"] == 5
    assert len(box.state.url_queue) == 8 and box.state.queries == ["rag overview"]


def test_fetch_marks_pages_done_or_error_with_a_reason(server, tmp_path):
    box = Box()
    tools = tools_for(server, box, tmp_path)
    ok = call(tools["web_fetch"], url=server.base_url + "/page/1")
    assert ok["ok"] and "FX-001" in ok["data"]["text"] and ok["data"]["http_requests"] == 1
    redirect = call(tools["web_fetch"], url=server.base_url + "/redirect")
    assert redirect["data"]["http_requests"] == 2
    missing = call(tools["web_fetch"], url=server.base_url + "/missing")
    flaky = call(tools["web_fetch"], url=server.base_url + "/flaky")
    assert missing["error"]["code"] == "http_error" and flaky["error"]["code"] == "http_5xx"
    by_url = {i.url.removeprefix(server.base_url): i for i in box.state.url_queue}
    assert by_url["/page/1"].status.value == "done" and "read" in by_url["/page/1"].reason
    assert by_url["/missing"].status.value == "error" and by_url["/missing"].error.startswith("http_error")
    assert by_url["/flaky"].error.startswith("http_5xx")
    listing = call(tools["research_queue"], status="error")
    assert listing["data"]["counts"]["error"] == 2 and len(listing["data"]["items"]) == 2
    assert call(tools["research_queue"], status="bogus")["ok"] is False


def test_cache_and_duplicate_content(server, tmp_path):
    box = Box()
    tools = tools_for(server, box, tmp_path)
    call(tools["web_fetch"], url=server.base_url + "/page/3")
    dup = call(tools["web_fetch"], url=server.base_url + "/same-as-3")
    assert dup["data"]["duplicate_of"].endswith("/page/3")
    again = call(tools["web_fetch"], url=server.base_url + "/page/3/?utm_source=x")
    assert again["data"]["cache_hit"] is True and again["data"]["http_requests"] == 0
    assert server.hits["/page/3"] == 1


def tc(name, args):
    call_ = {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[call_])


def run_agent(tmp_path, server, script, cfg):
    workspace = tmp_path / "ws"
    (workspace / "out").mkdir(parents=True)
    store = TaskStore(tmp_path / "h.sqlite")
    task = store.create("research")
    tid = task.task_id
    research_tools = build_research_tools(cache=PageCache(tmp_path / "cache"), update_state=make_state_updater(store, tid),
                                          get_state=make_state_getter(store, tid), searxng_url=server.base_url)
    artifacts = ArtifactStore(tmp_path / "art")
    guard = GuardrailMiddleware(config=cfg, workspace=workspace, get_state=make_state_getter(store, tid),
                                add_usage=make_usage_adder(store, tid), on_pause=make_pause_callback(store, tid))
    output = ToolOutputMiddleware(artifacts, max_result_chars=3000, max_step_chars=6000)
    tools = [t for t in build_tools(workspace) if t.name == "write"] + research_tools + build_artifact_tools(artifacts, 3000)
    agent = create_agent(model=ScriptedChatModel(script=script), tools=tools, system_prompt="sys",
                         middleware=[output, guard], checkpointer=InMemorySaver())

    def completion():
        done = counts(store.get(tid))["done"]
        return None if done >= 5 and (workspace / "out" / "review.md").exists() else f"only {done} pages read or no review"

    final = run_task(agent, store, tid, "Research the topic.", tracer=TraceWriter(tmp_path / "t.jsonl", "s"),
                     middleware=[output, guard], recursion_limit=80, completion_check=completion)
    return store, final


def test_research_without_urls_reads_five_pages_and_completes(server, tmp_path):
    base = server.base_url
    script = [tc("web_search", {"query": q}) for q in ("rag overview", "rag for long documents", "rag evaluation")]
    script += [tc("web_fetch", {"url": f"{base}/page/{i}"}) for i in range(1, 6)]
    script += [tc("write", {"path": "out/review.md", "content": "Review [" + base + "/page/1]"}), AIMessage(content="Done.")]
    store, final = run_agent(tmp_path, server, script, GuardrailConfig(retry_backoff_s=0.01))
    assert final.status == TaskStatus.COMPLETED
    assert counts(final)["done"] == 5 and len(final.queries) == 3
    assert final.usage.web_searches == 3 and final.usage.http_requests == 5 and final.usage.cache_hits == 0
    store.close()


def test_a_small_web_budget_pauses_the_task_but_keeps_queries_and_queue(server, tmp_path):
    base = server.base_url
    script = [tc("web_search", {"query": "q1"}), tc("web_search", {"query": "q2"}),
              tc("web_fetch", {"url": f"{base}/page/1"}), tc("web_fetch", {"url": f"{base}/page/2"}),
              tc("web_fetch", {"url": f"{base}/page/3"}), AIMessage(content="Done.")]
    cfg = GuardrailConfig(max_web_searches=1, max_http_requests=2, retry_backoff_s=0.01)
    store, final = run_agent(tmp_path, server, script, cfg)
    assert final.status == TaskStatus.PAUSED and final.status_reason.startswith("incomplete")
    assert final.queries == ["q1"] and counts(final) == {"pending": 4, "running": 0, "done": 2, "error": 0}
    assert final.usage.web_searches == 1 and final.usage.http_requests == 2
    store.close()


def test_page_text_is_cut_to_a_small_preview(server, tmp_path):
    box = Box()
    tools = tools_for(server, box, tmp_path)
    data = call(tools["web_fetch"], url=server.base_url + "/big")["data"]
    assert len(data["text"]) == 2000 and data["text_truncated"] is True and data["text_chars_total"] == 20000
    assert "20000 characters" in box.state.url_queue[0].reason
    small = call(tools["web_fetch"], url=server.base_url + "/page/2")["data"]
    assert small["text_truncated"] is False and "FX-002" in small["text"]


def test_a_failed_url_is_not_fetched_again(server, tmp_path):
    box = Box()
    tools = tools_for(server, box, tmp_path)
    missing = server.base_url + "/missing"
    assert call(tools["web_fetch"], url=missing)["error"]["code"] == "http_error"
    again = call(tools["web_fetch"], url=missing)
    assert again["error"]["code"] == "already_failed" and again["data"]["http_requests"] == 0
    assert server.hits["/missing"] == 1
    flaky = server.base_url + "/flaky"
    assert call(tools["web_fetch"], url=flaky)["error"]["code"] == "http_5xx"
    assert call(tools["web_fetch"], url=flaky)["error"]["code"] == "http_5xx"
    assert call(tools["web_fetch"], url=flaky)["error"]["code"] == "already_failed"
    assert server.hits["/flaky"] == 2
    assert {i.url.removeprefix(server.base_url): i.attempts for i in box.state.url_queue} == {"/missing": 1, "/flaky": 2}


def test_only_urls_from_search_results_can_be_fetched(server, tmp_path):
    box = Box()
    built = build_research_tools(cache=PageCache(tmp_path / "cache"), update_state=box.update, get_state=box.get,
                                 searxng_url=server.base_url, only_queued=True)
    tools = {t.name: t for t in built}
    call(tools["web_search"], query="rag", max_results=3)
    guessed = call(tools["web_fetch"], url=server.base_url + "/page/40")
    assert guessed["error"]["code"] == "not_in_results" and guessed["data"]["http_requests"] == 0
    assert "/page/40" not in server.hits and len(box.state.url_queue) == 3
    assert call(tools["web_fetch"], url=server.base_url + "/page/2")["ok"] is True


def test_a_refused_url_comes_with_pending_urls_and_escalates(server, tmp_path):
    box = Box()
    built = build_research_tools(cache=PageCache(tmp_path / "cache"), update_state=box.update, get_state=box.get,
                                 searxng_url=server.base_url, only_queued=True)
    tools = {t.name: t for t in built}
    call(tools["web_search"], query="rag", max_results=3)
    first = call(tools["web_fetch"], url=server.base_url + "/page/40")
    pending = first["data"]["pending_urls"]
    assert len(pending) == 3 and all(url in first["error"]["message"] for url in pending)
    assert "do not guess URLs" not in first["error"]["message"]
    call(tools["web_fetch"], url=server.base_url + "/page/41")
    third = call(tools["web_fetch"], url=server.base_url + "/page/42")
    assert "do not guess URLs" in third["error"]["message"] and "refused 3 times" in third["error"]["message"]
    assert call(tools["web_fetch"], url=pending[0])["ok"] is True
    again = call(tools["web_fetch"], url=server.base_url + "/page/43")
    assert "do not guess URLs" not in again["error"]["message"]
    assert not any(p in server.hits for p in ("/page/40", "/page/41", "/page/42", "/page/43"))
