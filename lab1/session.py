from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from shared.results import ToolResult
from shared.tracing import TraceWriter, message_text, summarize_message

EventCallback = Callable[[str, dict], None]


@dataclass
class TurnResult:
    run_id: str
    status: str  # completed | empty_response | recursion_limit | error
    answer: str
    steps: int
    tool_calls: int
    tokens: dict = field(default_factory=dict)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    duration_s: float = 0.0


def get_messages(agent: Any, thread_id: str) -> list[BaseMessage]:
    snapshot = agent.get_state({"configurable": {"thread_id": thread_id}})
    return list((snapshot.values or {}).get("messages", [])) if snapshot else []


def repair_dangling_tool_calls(agent: Any, config: dict) -> list[str]:
    """Answer tool calls that never got a result so the history stays valid for the next request."""
    snapshot = agent.get_state(config)
    messages = list((snapshot.values or {}).get("messages", [])) if snapshot else []
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    missing = [
        ToolMessage(
            content=ToolResult.fail("interrupted", "The call was not executed because the turn was interrupted.").to_json(),
            tool_call_id=tc["id"],
            name=tc["name"],
        )
        for m in messages
        if isinstance(m, AIMessage)
        for tc in m.tool_calls
        if tc["id"] not in answered
    ]
    if missing:
        agent.update_state(config, {"messages": missing}, as_node="tools")
    return [m.tool_call_id for m in missing]


def describe_graph(agent: Any) -> dict:
    graph = agent.get_graph()
    return {
        "nodes": sorted(graph.nodes),
        "edges": [{"source": e.source, "target": e.target, "conditional": bool(e.conditional)} for e in graph.edges],
        "mermaid": graph.draw_mermaid(),
    }


def _messages_of(update: Any) -> list[BaseMessage]:
    if not isinstance(update, dict):
        return []
    msgs = update.get("messages", [])
    if isinstance(msgs, BaseMessage):
        return [msgs]
    return [m for m in msgs if isinstance(m, BaseMessage)] if isinstance(msgs, (list, tuple)) else []


def run_turn(
    agent: Any,
    user_text: str,
    *,
    thread_id: str,
    tracer: TraceWriter,
    recursion_limit: int,
    on_event: EventCallback | None = None,
) -> TurnResult:
    run_id = uuid.uuid4().hex[:12]
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}
    emit = on_event or (lambda kind, payload: None)
    started = time.monotonic()
    tracer.event(run_id, "user_message", text=user_text)

    status, answer, error = "completed", "", None
    steps = tool_calls = 0
    tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    warnings: list[str] = []

    try:
        for chunk in agent.stream({"messages": [HumanMessage(content=user_text)]}, config, stream_mode="updates"):
            for node, update in chunk.items():
                msgs = _messages_of(update)
                steps += 1
                summaries = [summarize_message(m) for m in msgs]
                tracer.event(run_id, "graph_node", node=node, step=steps, messages=summaries)
                for msg, summary in zip(msgs, summaries):
                    if isinstance(msg, AIMessage):
                        for key in tokens:
                            tokens[key] += summary["usage"].get(key, 0)
                        for call in summary["tool_calls"]:
                            tool_calls += 1
                            tracer.event(run_id, "tool_call", **call)
                            emit("tool_call", call)
                        if not summary["tool_calls"]:
                            answer = summary["text"].strip()
                            tracer.event(run_id, "assistant_message", text=answer, finish_reason=summary["finish_reason"])
                        if summary["finish_reason"] == "length":
                            warnings.append("truncated_by_max_tokens")
                            tracer.event(run_id, "warning", code="truncated_by_max_tokens",
                                         message="The model stopped because of max_tokens; raise LLM_MAX_TOKENS.")
                    elif isinstance(msg, ToolMessage):
                        result = {k: summary.get(k) for k in ("name", "tool_call_id", "ok", "error_code", "truncated")}
                        tracer.event(run_id, "tool_result", **result)
                        emit("tool_result", result)
    except GraphRecursionError:
        status, error = "recursion_limit", f"step limit ({recursion_limit}) reached"
    except Exception as exc:  # noqa: BLE001 - any LLM/tool failure must not kill the session
        status, error = "error", f"{type(exc).__name__}: {exc}"

    repaired: list[str] = []
    try:
        repaired = repair_dangling_tool_calls(agent, config)
    except Exception as exc:  # noqa: BLE001
        tracer.event(run_id, "error", message=f"history repair failed: {type(exc).__name__}: {exc}")
    if repaired:
        tracer.event(run_id, "history_repaired", tool_call_ids=repaired)

    if status == "completed" and not answer:
        status = "empty_response"
    if error:
        tracer.event(run_id, "error", status=status, message=error)
    duration = round(time.monotonic() - started, 3)
    tracer.event(run_id, "turn_end", status=status, steps=steps, tool_calls=tool_calls, tokens=tokens,
                 duration_s=duration)
    return TurnResult(run_id=run_id, status=status, answer=answer, steps=steps, tool_calls=tool_calls,
                      tokens=tokens, error=error, warnings=warnings, duration_s=duration)
