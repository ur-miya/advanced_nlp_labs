import json
import threading
import time
from types import SimpleNamespace

from langchain_core.messages import ToolMessage

from shared.harness.guardrails import GuardrailConfig, GuardrailMiddleware
from shared.results import ToolResult


def make_guard(tmp_path, used, cfg):
    usage = SimpleNamespace(web_searches=0, http_requests=used, cache_hits=0, tool_calls=0)
    state = SimpleNamespace(status=SimpleNamespace(value="running"), usage=usage)

    def add(delta):
        for key, value in delta.items():
            setattr(usage, key, getattr(usage, key) + value)

    guard = GuardrailMiddleware(config=cfg, workspace=tmp_path, get_state=lambda: state, add_usage=add,
                                sleep=lambda seconds: None)
    return guard, usage


def request(call_id):
    return SimpleNamespace(tool_call={"id": call_id, "name": "web_fetch", "args": {"url": "https://e.test/a"}})


def answer(call_id, result):
    return ToolMessage(content=result.to_json(), tool_call_id=call_id, name="web_fetch")


def test_parallel_calls_cannot_both_take_the_last_request(tmp_path):
    guard, usage = make_guard(tmp_path, used=2, cfg=GuardrailConfig(max_http_requests=3, retry_backoff_s=0.0))

    def handler(req):
        time.sleep(0.2)
        return answer(req.tool_call["id"], ToolResult.success({"http_requests": 1}))

    results = {}
    threads = [threading.Thread(target=lambda i=i: results.__setitem__(i, guard.wrap_tool_call(request(f"c{i}"), handler)))
               for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    blocked = [r for r in results.values() if (json.loads(r.content).get("error") or {}).get("code") == "web_budget_exhausted"]
    assert len(blocked) == 1 and usage.http_requests == 3


def test_a_retry_without_budget_keeps_the_real_error(tmp_path):
    guard, usage = make_guard(tmp_path, used=0, cfg=GuardrailConfig(max_http_requests=1, retry_attempts=3, retry_backoff_s=0.0))
    calls = []

    def handler(req):
        calls.append(1)
        return answer(req.tool_call["id"], ToolResult.fail("timeout", "slow", {"http_requests": 1}))

    final = guard.wrap_tool_call(request("c1"), handler)
    assert json.loads(final.content)["error"]["code"] == "timeout"
    assert len(calls) == 1 and usage.http_requests == 1
