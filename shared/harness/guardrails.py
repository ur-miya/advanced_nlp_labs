from __future__ import annotations

import concurrent.futures
import contextvars
import hashlib
import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from shared.harness.compaction import PAUSE_FLAG
from shared.harness.state import TaskState, TaskStatus, utc_now
from shared.paths import resolve_safe
from shared.results import ToolResult
from shared.tracing import TraceWriter, message_text

WEB_KINDS = {"web_search": "web_searches", "web_fetch": "http_requests"}
PATH_ARGS = ("path", "source", "destination")
WRITE_PATH_ARGS = ("path", "destination")


@dataclass(frozen=True)
class GuardrailConfig:
    max_model_calls: int = 60
    max_tool_calls: int = 120
    max_total_tokens: int = 400_000
    reserve_output_tokens: int = 1024
    max_web_searches: int = 10
    max_http_requests: int = 30
    tool_timeout_s: float = 60.0
    retry_attempts: int = 3
    retry_backoff_s: float = 1.0
    max_wall_seconds: float = 3600.0
    retry_codes: frozenset = frozenset({"timeout", "connection_error", "http_5xx", "rate_limited", "tool_timeout"})
    idempotent_tools: frozenset = frozenset({"ls", "read_range", "search_fulltext", "read_artifact", "web_search", "web_fetch"})
    write_tools: frozenset = frozenset({"write", "move"})
    write_allowed_prefixes: tuple = ("out/",)


def action_key(call: dict) -> str:
    payload = json.dumps({"id": call.get("id"), "name": call.get("name"), "args": call.get("args")},
                         sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ActionLog:
    """Durable record of executed non-idempotent tool calls, keyed by the call id, name and arguments."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), isolation_level=None, check_same_thread=False, timeout=30)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("CREATE TABLE IF NOT EXISTS actions (key TEXT PRIMARY KEY, tool TEXT NOT NULL, "
                           "args TEXT NOT NULL, result TEXT NOT NULL, ts TEXT NOT NULL)")

    def get(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT result FROM actions WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def put(self, key: str, tool: str, args: Any, result: str) -> None:
        with self._lock:
            self._conn.execute("INSERT OR IGNORE INTO actions VALUES (?, ?, ?, ?, ?)",
                               (key, tool, json.dumps(args, ensure_ascii=False, default=str), result, utc_now()))

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _error_code(result: Any) -> str | None:
    if not isinstance(result, ToolMessage):
        return None
    try:
        env = json.loads(message_text(result))
    except ValueError:
        return None
    if isinstance(env, dict) and env.get("ok") is False:
        return (env.get("error") or {}).get("code")
    return None


class GuardrailMiddleware(AgentMiddleware):
    def __init__(self, *, config: GuardrailConfig, workspace: Path | str,
                 get_state: Callable[[], TaskState], add_usage: Callable[[dict], None],
                 action_log: ActionLog | None = None,
                 estimate_prompt: Callable[[Sequence[BaseMessage]], int] | None = None,
                 tracer: TraceWriter | None = None, on_pause: Callable[[str], None] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        super().__init__()
        self.config = config
        self.workspace = Path(workspace)
        self.get_state = get_state
        self.add_usage = add_usage
        self.log = action_log
        self.estimate_prompt = estimate_prompt
        self.tracer = tracer
        self.on_pause = on_pause
        self.sleep = sleep
        self.run_id: str | None = None
        self._web_lock = threading.Lock()
        self._reserved = {"web_searches": 0, "http_requests": 0}

    def _trace(self, type_: str, **fields: Any) -> None:
        if self.tracer is not None:
            self.tracer.event(self.run_id, type_, **fields)

    def _stop(self, reason: str, *, pause: bool = True) -> dict[str, Any]:
        self._trace("guardrail_stop", reason=reason)
        if pause and self.on_pause is not None:
            self.on_pause(reason)
        notice = AIMessage(content=f"Task paused: {reason}.", additional_kwargs={PAUSE_FLAG: reason})
        return {"messages": [notice], "jump_to": "end"}

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        snap = self.get_state()
        if snap.status in (TaskStatus.PAUSED, TaskStatus.CANCELLED):
            return self._stop(f"stopped_by_{snap.status.value}", pause=False)
        cfg, usage = self.config, snap.usage
        if usage.model_calls >= cfg.max_model_calls:
            return self._stop("budget_model_calls_exhausted")
        if usage.tool_calls >= cfg.max_tool_calls:
            return self._stop("budget_tool_calls_exhausted")
        if cfg.max_wall_seconds and getattr(usage, "wall_seconds", 0.0) >= cfg.max_wall_seconds:
            return self._stop("deadline_reached")
        estimate = self.estimate_prompt(list(state["messages"])) if self.estimate_prompt else 0
        remaining = cfg.max_total_tokens - (usage.input_tokens + usage.output_tokens)
        if estimate + cfg.reserve_output_tokens > remaining:
            self._trace("budget_reservation", estimate=estimate, reserve=cfg.reserve_output_tokens, remaining=remaining)
            return self._stop("budget_tokens_exhausted")
        return None

    def _blocked(self, call: dict, code: str, message: str) -> ToolMessage:
        self._trace("guardrail_blocked", tool=call.get("name"), call_id=call.get("id"), reason=code,
                    detail=message[:200])
        return ToolMessage(content=ToolResult.fail(code, message).to_json(), tool_call_id=call.get("id", ""),
                           name=call.get("name"), status="error")

    def _check_paths(self, name: str, args: dict) -> tuple[str, str] | None:
        for key in PATH_ARGS:
            value = args.get(key)
            if not isinstance(value, str):
                continue
            if name == "save_evidence" and key == "source" and value.strip().lower().startswith(("http://", "https://")):
                continue
            try:
                safe = resolve_safe(self.workspace, value, must_exist=False, allow_root=True)
            except Exception as exc:  # noqa: BLE001 - any rejection of the path layer is a block
                return "path_outside_task_root", f"{key}: {exc}"
            if name in self.config.write_tools and key in WRITE_PATH_ARGS:
                rel = safe.rel.replace("\\", "/")
                if not any(rel == p.rstrip("/") or rel.startswith(p) for p in self.config.write_allowed_prefixes):
                    return "write_outside_allowed_area", f"{key}: writing is allowed only under {self.config.write_allowed_prefixes}"
        return None

    def _web_exhausted(self, kind: str) -> bool:
        usage, cfg = self.get_state().usage, self.config
        if kind == "web_searches":
            return usage.web_searches >= cfg.max_web_searches
        return usage.http_requests >= cfg.max_http_requests

    def _reserve(self, kind: str) -> bool:
        cfg = self.config
        limit = cfg.max_web_searches if kind == "web_searches" else cfg.max_http_requests
        with self._web_lock:
            usage = self.get_state().usage
            used = usage.web_searches if kind == "web_searches" else usage.http_requests
            if used + self._reserved[kind] >= limit:
                return False
            self._reserved[kind] += 1
            return True

    def _release(self, kind: str) -> None:
        with self._web_lock:
            self._reserved[kind] -= 1

    def _commit(self, kind: str, result: Any) -> None:
        with self._web_lock:
            self._count_web(kind, result)
            self._reserved[kind] -= 1

    def _count_web(self, kind: str, result: Any) -> None:
        data = None
        if isinstance(result, ToolMessage):
            try:
                env = json.loads(message_text(result))
                data = env.get("data") if isinstance(env, dict) else None
            except ValueError:
                data = None
        data = data if isinstance(data, dict) else {}
        if data.get("cache_hit"):
            self.add_usage({"cache_hits": 1})
        elif kind == "http_requests":
            self.add_usage({kind: max(1, int(data.get("http_requests", 1)))})
        else:
            self.add_usage({kind: 1})

    def _run_once(self, request: Any, handler: Callable[[Any], Any], call: dict) -> Any:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(contextvars.copy_context().run, handler, request)
        try:
            return future.result(timeout=self.config.tool_timeout_s)
        except concurrent.futures.TimeoutError:
            return ToolMessage(
                content=ToolResult.fail("tool_timeout", f"{call.get('name')} did not finish in "
                                                         f"{self.config.tool_timeout_s} s").to_json(),
                tool_call_id=call.get("id", ""), name=call.get("name"), status="error")
        finally:
            pool.shutdown(wait=False)

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        call = request.tool_call
        name, args = call.get("name", ""), call.get("args") or {}
        cfg = self.config
        snap = self.get_state()
        if snap.status in (TaskStatus.PAUSED, TaskStatus.CANCELLED):
            return self._blocked(call, f"stopped_by_{snap.status.value}", "the task was stopped")
        if snap.usage.tool_calls > cfg.max_tool_calls:
            return self._blocked(call, "budget_tool_calls_exhausted", "the tool call budget is used up")
        problem = self._check_paths(name, args)
        if problem:
            return self._blocked(call, *problem)
        key = None
        if self.log is not None and name not in cfg.idempotent_tools:
            key = action_key(call)
            recorded = self.log.get(key)
            if recorded is not None:
                self._trace("action_replayed", tool=name, call_id=call.get("id"))
                return ToolMessage(content=recorded, tool_call_id=call.get("id", ""), name=name)
        kind = WEB_KINDS.get(name)
        attempts = cfg.retry_attempts if name in cfg.idempotent_tools else 1
        delay = cfg.retry_backoff_s
        result: Any = None
        for attempt in range(1, attempts + 1):
            if kind and not self._reserve(kind):
                if attempt == 1:
                    return self._blocked(call, "web_budget_exhausted", f"the {kind} budget is used up")
                self._trace("retry_skipped", tool=name, reason="web_budget_exhausted")
                break
            try:
                result = self._run_once(request, handler, call)
            except BaseException:
                if kind:
                    self._release(kind)
                raise
            if kind:
                self._commit(kind, result)
            code = _error_code(result)
            if code not in cfg.retry_codes or attempt == attempts:
                break
            if self.get_state().status in (TaskStatus.PAUSED, TaskStatus.CANCELLED):
                break
            self._trace("tool_retry", tool=name, attempt=attempt, code=code, delay_s=delay)
            self.sleep(delay)
            delay *= 2
        if key is not None and isinstance(result, ToolMessage):
            self.log.put(key, name, args, message_text(result))
        return result
