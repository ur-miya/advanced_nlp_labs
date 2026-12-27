import json
import os
import time
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage

from shared.harness.compaction import PAUSE_FLAG
from shared.harness.guardrails import ActionLog, GuardrailConfig, GuardrailMiddleware
from shared.harness.state import TaskState, TaskStatus, Usage
from shared.results import ToolResult


class Holder:
    def __init__(self, **usage):
        self.state = TaskState.new("g").model_copy(update={"status": TaskStatus.RUNNING, "usage": Usage(**usage)})

    def get(self):
        return self.state

    def add(self, delta):
        u = self.state.usage
        self.state = self.state.model_copy(update={"usage": u.model_copy(update={k: getattr(u, k) + v for k, v in delta.items()})})

    def set_status(self, status):
        self.state = self.state.model_copy(update={"status": status})


def make(tmp_path, holder=None, **kwargs):
    holder = holder or Holder()
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "out").mkdir(exist_ok=True)
    pauses, sleeps = [], []
    cfg = kwargs.pop("config", GuardrailConfig(retry_backoff_s=0.5, tool_timeout_s=5))
    mw = GuardrailMiddleware(config=cfg, workspace=tmp_path, get_state=holder.get, add_usage=holder.add,
                             on_pause=pauses.append, sleep=sleeps.append, **kwargs)
    return mw, holder, pauses, sleeps


def request(name, args=None, cid="c1"):
    return SimpleNamespace(tool_call={"name": name, "args": args or {}, "id": cid, "type": "tool_call"})


def ok_message(req, **data):
    return ToolMessage(content=ToolResult.success(data or {"v": 1}).to_json(), tool_call_id=req.tool_call["id"],
                       name=req.tool_call["name"])


def code_of(msg):
    return json.loads(msg.content)["error"]["code"]


def test_paths_outside_the_task_root_are_blocked_before_the_tool_runs(tmp_path):
    mw, *_ = make(tmp_path)
    calls = []

    def handler(req):
        calls.append(1)
        return ok_message(req)

    for bad in ("/etc/passwd", "../secret.txt", "docs/../../x", "C:/Windows/win.ini", "..\\x"):
        out = mw.wrap_tool_call(request("read_range", {"path": bad}), handler)
        assert code_of(out) == "path_outside_task_root", bad
    assert calls == []
    assert mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), handler).status != "error"
    assert calls == [1]


def test_symlink_escape_is_blocked(tmp_path):
    mw, *_ = make(tmp_path)
    outside = tmp_path.parent / (tmp_path.name + "_outside")
    outside.mkdir()
    try:
        os.symlink(outside, tmp_path / "docs" / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    out = mw.wrap_tool_call(request("read_range", {"path": "docs/link/secret.txt"}), lambda r: ok_message(r))
    assert code_of(out) == "path_outside_task_root"


def test_writes_are_allowed_only_under_out(tmp_path):
    mw, *_ = make(tmp_path)
    handler = lambda r: ok_message(r)  # noqa: E731
    assert code_of(mw.wrap_tool_call(request("write", {"path": "docs/a.txt", "content": "x"}), handler)) == "write_outside_allowed_area"
    assert mw.wrap_tool_call(request("write", {"path": "out/a.md", "content": "x"}, "c2"), handler).status != "error"


@pytest.mark.parametrize("usage,reason", [
    ({"model_calls": 5}, "budget_model_calls_exhausted"),
    ({"tool_calls": 10}, "budget_tool_calls_exhausted"),
    ({"input_tokens": 700, "output_tokens": 50}, "budget_tokens_exhausted"),
])
def test_budgets_stop_before_the_model_is_called(tmp_path, usage, reason):
    cfg = GuardrailConfig(max_model_calls=5, max_tool_calls=10, max_total_tokens=1000, reserve_output_tokens=200)
    mw, holder, pauses, _ = make(tmp_path, Holder(**usage), config=cfg, estimate_prompt=lambda msgs: 100)
    out = mw.before_model({"messages": []}, None)
    assert out["jump_to"] == "end" and pauses == [reason]
    assert out["messages"][-1].additional_kwargs[PAUSE_FLAG] == reason
    ok_mw, *_ = make(tmp_path, Holder(model_calls=4, tool_calls=9, input_tokens=500, output_tokens=50), config=cfg,
                     estimate_prompt=lambda msgs: 100)
    assert ok_mw.before_model({"messages": []}, None) is None


@pytest.mark.parametrize("status", [TaskStatus.PAUSED, TaskStatus.CANCELLED])
def test_external_pause_or_cancel_stops_the_agent_without_overwriting_the_status(tmp_path, status):
    mw, holder, pauses, _ = make(tmp_path)
    holder.set_status(status)
    out = mw.before_model({"messages": []}, None)
    assert out["jump_to"] == "end" and pauses == []
    blocked = mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), lambda r: ok_message(r))
    assert code_of(blocked) == f"stopped_by_{status.value}"


def test_tool_budget_blocks_the_step_that_crosses_the_limit(tmp_path):
    cfg = GuardrailConfig(max_tool_calls=3)
    mw, *_ = make(tmp_path, Holder(tool_calls=4), config=cfg)
    out = mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), lambda r: ok_message(r))
    assert code_of(out) == "budget_tool_calls_exhausted"


def flaky(codes):
    sequence, calls = list(codes), []

    def handler(req):
        calls.append(1)
        code = sequence.pop(0)
        body = ToolResult.success({"v": 1}) if code is None else ToolResult.fail(code, "x")
        return ToolMessage(content=body.to_json(), tool_call_id=req.tool_call["id"], name=req.tool_call["name"])
    return handler, calls


def test_idempotent_tools_are_retried_with_exponential_backoff(tmp_path):
    mw, _, _, sleeps = make(tmp_path)
    handler, calls = flaky(["timeout", "http_5xx", None])
    assert json.loads(mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), handler).content)["ok"]
    assert len(calls) == 3 and sleeps == [0.5, 1.0]
    handler, calls = flaky(["timeout"] * 3)
    assert code_of(mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}, "c2"), handler)) == "timeout"
    assert len(calls) == 3


def test_other_errors_and_non_idempotent_tools_are_not_retried(tmp_path):
    mw, _, _, sleeps = make(tmp_path)
    handler, calls = flaky(["not_found"])
    mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), handler)
    assert len(calls) == 1
    handler, calls = flaky(["timeout"])
    mw.wrap_tool_call(request("write", {"path": "out/a.md", "content": "x"}, "c2"), handler)
    assert len(calls) == 1 and sleeps == []


def test_a_slow_tool_ends_with_a_timeout_error(tmp_path):
    cfg = GuardrailConfig(tool_timeout_s=0.05, retry_attempts=1)
    mw, *_ = make(tmp_path, config=cfg)

    def slow(req):
        time.sleep(0.4)
        return ok_message(req)

    out = mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), slow)
    assert code_of(out) == "tool_timeout" and out.status == "error"


def test_the_same_call_is_not_executed_twice_after_a_resume(tmp_path):
    log = ActionLog(tmp_path / "state" / "actions.sqlite")
    mw, *_ = make(tmp_path, action_log=log)
    calls = []

    def handler(req):
        calls.append(req.tool_call["id"])
        return ok_message(req, written=1)

    args = {"path": "out/a.md", "content": "x", "mode": "append"}
    first = mw.wrap_tool_call(request("write", args, "c1"), handler)
    again = mw.wrap_tool_call(request("write", args, "c1"), handler)
    assert calls == ["c1"] and again.content == first.content
    mw.wrap_tool_call(request("write", args, "c2"), handler)
    assert calls == ["c1", "c2"]
    log.close()
    mw2, *_ = make(tmp_path, action_log=ActionLog(tmp_path / "state" / "actions.sqlite"))
    assert mw2.wrap_tool_call(request("write", args, "c1"), handler).content == first.content
    assert calls == ["c1", "c2"]


def test_reads_are_executed_again_and_not_logged(tmp_path):
    log = ActionLog(tmp_path / "actions.sqlite")
    mw, *_ = make(tmp_path, action_log=log)
    calls = []

    def handler(req):
        calls.append(1)
        return ok_message(req)

    for _ in range(2):
        mw.wrap_tool_call(request("read_range", {"path": "docs/a.txt"}), handler)
    assert len(calls) == 2


def test_web_budget_counts_searches_and_requests_separately(tmp_path):
    cfg = GuardrailConfig(max_web_searches=2, max_http_requests=4, retry_backoff_s=0.1)
    mw, holder, _, _ = make(tmp_path, config=cfg)
    handler = lambda r: ok_message(r)  # noqa: E731
    for i in range(2):
        assert mw.wrap_tool_call(request("web_search", {"query": "q"}, f"s{i}"), handler).status != "error"
    assert code_of(mw.wrap_tool_call(request("web_search", {"query": "q"}, "s3"), handler)) == "web_budget_exhausted"
    assert holder.state.usage.web_searches == 2 and holder.state.usage.http_requests == 0
    mw.wrap_tool_call(request("web_fetch", {"url": "http://x"}, "f1"), lambda r: ok_message(r, http_requests=3))
    assert holder.state.usage.http_requests == 3


def test_cache_hits_do_not_use_the_budget_and_retries_do(tmp_path):
    mw, holder, _, _ = make(tmp_path)
    mw.wrap_tool_call(request("web_fetch", {"url": "http://x"}, "f1"), lambda r: ok_message(r, cache_hit=True))
    assert holder.state.usage.cache_hits == 1 and holder.state.usage.http_requests == 0
    handler, calls = flaky(["timeout", "timeout", None])
    mw.wrap_tool_call(request("web_fetch", {"url": "http://y"}, "f2"), handler)
    assert len(calls) == 3 and holder.state.usage.http_requests == 3


def test_save_evidence_may_name_a_web_page_but_other_paths_stay_checked(tmp_path):
    made = make(tmp_path)
    middleware = made[0] if isinstance(made, tuple) else made
    page = {"claim": "x", "source": "https://arxiv.org/abs/2506.00054"}
    assert middleware._check_paths("save_evidence", page) is None
    assert middleware._check_paths("save_evidence", {"claim": "x", "source": "notes.txt"}) is None
    assert middleware._check_paths("save_evidence", {"claim": "x", "source": "../outside.txt"})[0] == "path_outside_task_root"
    assert middleware._check_paths("save_evidence", {"claim": "x", "source": "C:/outside.txt"})[0] == "path_outside_task_root"
    assert middleware._check_paths("copy", {"source": "https://arxiv.org/abs/2506.00054"})[0] == "path_outside_task_root"
