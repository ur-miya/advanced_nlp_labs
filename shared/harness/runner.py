from __future__ import annotations

import openai

import json
import time
import traceback
import uuid
from typing import Any, Callable

from langchain.messages import RemoveMessage
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from shared.harness.budget import record_usage
from shared.harness.compaction import PAUSE_FLAG
from shared.harness.ledger import record_read
from shared.harness.state import TaskState, TaskStatus
from shared.harness.store import TaskStore
from shared.tracing import TraceWriter, message_text, summarize_message


RESUME_PROMPT = ("The task was interrupted and is now resumed. Continue from your saved progress and the summary "
                 "above; do not repeat finished work.")


def _last_answer(messages: list[BaseMessage]) -> str:
    last = messages[-1] if messages else None
    if isinstance(last, AIMessage) and not last.tool_calls and not (last.additional_kwargs or {}).get(PAUSE_FLAG):
        return message_text(last).strip()
    return ""


def make_pause_callback(store: TaskStore, task_id: str) -> Callable[[str], None]:
    def pause(reason: str) -> None:
        def mutate(s: TaskState) -> TaskState:
            return s.transition(TaskStatus.PAUSED, reason) if s.status == TaskStatus.RUNNING else s
        store.update(task_id, mutate)
    return pause


def make_compaction_callback(store: TaskStore, task_id: str) -> Callable[[dict], None]:
    def done(info: dict) -> None:
        store.update(task_id, lambda s: s.model_copy(
            update={"summary": info["summary"], "artifacts": [*s.artifacts, info["artifact"]]}))
    return done


def make_usage_hook(store: TaskStore, task_id: str) -> Callable[[BaseMessage], None]:
    def hook(message: BaseMessage) -> None:
        store.update(task_id, lambda s: record_usage(s, message))
    return hook


def _messages_of(update: Any) -> list[BaseMessage]:
    if not isinstance(update, dict):
        return []
    msgs = update.get("messages", [])
    if isinstance(msgs, BaseMessage):
        return [msgs]
    return [m for m in msgs if isinstance(m, BaseMessage)] if isinstance(msgs, (list, tuple)) else []


def _apply(state: TaskState, msgs: list[BaseMessage]) -> TaskState:
    state = state.model_copy(update={"usage": state.usage.model_copy(update={"steps": state.usage.steps + 1})})
    for m in msgs:
        if isinstance(m, AIMessage) and not (m.additional_kwargs or {}).get(PAUSE_FLAG):
            state = record_usage(state, m)
            usage = state.usage.model_copy(update={"tool_calls": state.usage.tool_calls + len(m.tool_calls)})
            state = state.model_copy(update={"usage": usage})
        elif isinstance(m, ToolMessage) and m.name == "read_range":
            try:
                env = json.loads(message_text(m))
            except ValueError:
                continue
            if isinstance(env, dict) and env.get("ok") and isinstance(env.get("data"), dict):
                state = record_read(state, env["data"])
    return state


TRANSIENT_MODEL_ERRORS = (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)


def is_transient_model_error(exc: BaseException) -> bool:
    return isinstance(exc, TRANSIENT_MODEL_ERRORS)


def _add_wall(state: TaskState, seconds: float) -> TaskState:
    usage = state.usage.model_copy(update={"wall_seconds": state.usage.wall_seconds + max(0.0, seconds)})
    return state.model_copy(update={"usage": usage})


def _failure_transition(state: TaskState, transient: bool, reason: str) -> TaskState:
    if transient:
        usage = state.usage.model_copy(update={"model_calls": state.usage.model_calls + 1})
        return state.model_copy(update={"usage": usage}).transition(TaskStatus.PAUSED, reason)
    return state.transition(TaskStatus.FAILED, reason)


def run_task(agent: Any, store: TaskStore, task_id: str, user_text: str | None, *, tracer: TraceWriter,
             middleware: Any = None, run_id: str | None = None, recursion_limit: int = 120,
             completion_check: Callable[[], str | None] | None = None) -> TaskState:
    run_id = run_id or uuid.uuid4().hex[:12]
    state = store.get(task_id)
    if state.status == TaskStatus.QUEUED:
        state = store.update(task_id, lambda s: s.transition(TaskStatus.RUNNING, "resumed" if user_text is None else "started"))
    elif state.status != TaskStatus.RUNNING:
        raise ValueError(f"task {task_id} cannot run from status {state.status.value}")
    for mw in (middleware if isinstance(middleware, (list, tuple)) else [middleware]):
        if mw is not None:
            mw.run_id = run_id
    config = {"configurable": {"thread_id": state.thread_id}, "recursion_limit": recursion_limit}
    started = time.monotonic()
    mark = started
    answer, step = "", 0
    if user_text is None:
        snapshot = agent.get_state(config)
        history = snapshot.values.get("messages", [])
        answer = _last_answer(history)
        if snapshot.next:
            stream_input, pending, mode = None, True, "checkpoint"
        elif answer:
            stream_input, pending, mode = None, False, "answer_already_final"
        else:
            stream_input, pending, mode = {"messages": [HumanMessage(content=RESUME_PROMPT)]}, True, "resume_message"
        tracer.event(run_id, "resume", mode=mode, pending_nodes=list(snapshot.next), checkpoint_messages=len(history),
                     usage_before=state.usage.model_dump())
    else:
        tracer.event(run_id, "user_message", text=user_text)
        stream_input, pending = {"messages": [HumanMessage(content=user_text)]}, True
    try:
        for chunk in (agent.stream(stream_input, config, stream_mode="updates") if pending else ()):
            for node, update in chunk.items():
                msgs = [m for m in _messages_of(update) if not isinstance(m, RemoveMessage)]
                step += 1
                tracer.event(run_id, "graph_node", node=node, step=step,
                             messages=[summarize_message(m) for m in msgs])
                # a before_model node re-emits the kept tail after a compaction; it is not new work
                counted = [] if node.endswith("before_model") else msgs
                now = time.monotonic()
                delta, mark = now - mark, now
                store.update(task_id, lambda s, counted=counted, delta=delta: _add_wall(_apply(s, counted), delta))
                for m in counted:
                    if (isinstance(m, AIMessage) and not m.tool_calls
                            and not (m.additional_kwargs or {}).get(PAUSE_FLAG)):
                        answer = message_text(m).strip()
    except GraphRecursionError:
        store.update(task_id, lambda s: s.transition(TaskStatus.PAUSED, "step_limit_reached")
                     if s.status == TaskStatus.RUNNING else s)
    except Exception as exc:  # noqa: BLE001 - any model or tool failure ends the run as failed
        reason = f"{type(exc).__name__}: {exc}"[:300]
        transient = is_transient_model_error(exc)
        if transient:
            reason = f"model_unavailable: {reason}"[:300]
        tracer.event(run_id, "error", message=reason, traceback=traceback.format_exc()[-1500:])
        store.update(task_id, lambda s: _failure_transition(s, transient, reason)
                     if s.status == TaskStatus.RUNNING else s)
    final = store.get(task_id)
    if final.status == TaskStatus.RUNNING:
        missing = completion_check() if completion_check is not None else None
        if not answer:
            target, why = TaskStatus.FAILED, "empty_response"
        elif missing:
            target, why = TaskStatus.PAUSED, f"incomplete: {missing}"
        else:
            target, why = TaskStatus.COMPLETED, "final_answer"
        final = store.update(task_id, lambda s: s.transition(target, why))
    tracer.event(run_id, "turn_end", status=final.status.value, reason=final.status_reason, steps=step,
                 usage=final.usage.model_dump(), duration_s=round(time.monotonic() - started, 3))
    return final


def make_artifact_callback(store: TaskStore, task_id: str) -> Callable[[Any], None]:
    def add(ref: Any) -> None:
        def mutate(s: TaskState) -> TaskState:
            if any(a.artifact_id == ref.artifact_id for a in s.artifacts):
                return s
            return s.model_copy(update={"artifacts": [*s.artifacts, ref]})
        store.update(task_id, mutate)
    return add


def make_state_getter(store: TaskStore, task_id: str) -> Callable[[], TaskState]:
    return lambda: store.get(task_id)


def make_usage_adder(store: TaskStore, task_id: str) -> Callable[[dict], None]:
    def add(delta: dict) -> None:
        def mutate(s: TaskState) -> TaskState:
            usage = s.usage.model_copy(update={k: getattr(s.usage, k) + v for k, v in delta.items()})
            return s.model_copy(update={"usage": usage})
        store.update(task_id, mutate)
    return add


def make_state_updater(store: TaskStore, task_id: str) -> Callable[[Callable[[TaskState], TaskState]], TaskState]:
    return lambda mutate: store.update(task_id, mutate)
