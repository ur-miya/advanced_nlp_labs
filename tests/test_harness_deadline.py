from types import SimpleNamespace

import httpx
import openai

from shared.harness.guardrails import GuardrailConfig, GuardrailMiddleware
from shared.harness.runner import is_transient_model_error
from shared.harness.state import TaskStatus


def _middleware(tmp_path, wall_seconds, limit):
    usage = SimpleNamespace(model_calls=0, tool_calls=0, input_tokens=0, output_tokens=0, wall_seconds=wall_seconds)
    snap = SimpleNamespace(status=TaskStatus.RUNNING, usage=usage)
    paused = []
    middleware = GuardrailMiddleware(config=GuardrailConfig(max_wall_seconds=limit), workspace=tmp_path,
                                     get_state=lambda: snap, add_usage=lambda d: None, on_pause=paused.append)
    return middleware, paused


def test_deadline_pauses_before_the_next_model_call(tmp_path):
    middleware, paused = _middleware(tmp_path, 100.0, 100.0)
    result = middleware.before_model({"messages": []}, None)
    assert result["jump_to"] == "end"
    assert paused == ["deadline_reached"]


def test_time_below_the_limit_and_a_disabled_limit_do_not_stop(tmp_path):
    middleware, paused = _middleware(tmp_path, 99.0, 100.0)
    assert middleware.before_model({"messages": []}, None) is None
    middleware, paused = _middleware(tmp_path, 10_000.0, 0)
    assert middleware.before_model({"messages": []}, None) is None
    assert paused == []


def test_only_transient_model_errors_are_resumable():
    request = httpx.Request("POST", "http://model.invalid/v1")
    limited = openai.RateLimitError("slow down", response=httpx.Response(429, request=request), body=None)
    bad = openai.BadRequestError("bad", response=httpx.Response(400, request=request), body=None)
    assert is_transient_model_error(openai.APIConnectionError(request=request))
    assert is_transient_model_error(openai.APITimeoutError(request))
    assert is_transient_model_error(limited)
    assert not is_transient_model_error(bad)
    assert not is_transient_model_error(ValueError("tool failure"))
