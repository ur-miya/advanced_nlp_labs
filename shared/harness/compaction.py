from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Sequence

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain.messages import RemoveMessage
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from shared.config import ROOT
from shared.harness.budget import BudgetExceeded, BudgetTracker, TokenCounter, usage_of
from shared.harness.state import ArtifactRef
from shared.tracing import TraceWriter, message_text, summarize_message

SECTIONS = ("Goal", "Constraints", "Decisions", "Facts", "Progress", "Open questions")
CONTEXT_FLAG = "harness_context"
PAUSE_FLAG = "harness_pause"

COMPACT_SYSTEM = (
    "You maintain the working memory of an agent. You merge new conversation excerpts into a structured "
    "summary. Keep exact values, identifiers and source citations (file, page). Never invent facts. "
    "Write in English."
)
FOLD_TEMPLATE = """Update the summary with the new excerpts.

Required format: exactly these sections, in this order, as markdown headings:
## Goal
## Constraints
## Decisions
## Facts
## Progress
## Open questions

Rules:
- Keep every constraint of the task verbatim in Constraints.
- In Facts list each confirmed fact with its exact value and its source as (file, page N).
- In Progress list which files and line ranges have been read and what has been written.
- Remove duplicates; stay under {cap} tokens (about {words} words).

Task (pinned, verbatim):
{task}

Current summary:
{summary}

New excerpts:
{chunk}

Updated summary:"""
SHORTEN_TEMPLATE = """Shorten the summary to under {cap} tokens (about {words} words). Keep all six sections, every \
constraint verbatim and every fact with its exact value and source.

Summary:
{summary}

Shortened summary:"""

Summarizer = Callable[..., str]


class CompactionFailed(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def _heading_pattern(name: str) -> str:
    return rf"^[ \t]*(?:#+[ \t]*|\*\*[ \t]*)(?:\d+[.)][ \t]*)?{re.escape(name)}\b[^\n]*$"


_ANY_SECTION = "|".join(re.escape(s) for s in SECTIONS)


def missing_sections(text: str) -> list[str]:
    return [s for s in SECTIONS if not re.search(_heading_pattern(s), text, flags=re.IGNORECASE | re.MULTILINE)]


def _section_body(text: str, name: str) -> str | None:
    match = re.search(_heading_pattern(name), text, flags=re.IGNORECASE | re.MULTILINE)
    if not match:
        return None
    rest = text[match.end():]
    boundary = re.search(rf"^[ \t]*(?:#+[ \t]*|\*\*[ \t]*)(?:\d+[.)][ \t]*)?(?:{_ANY_SECTION})\b", rest,
                         flags=re.IGNORECASE | re.MULTILINE)
    return (rest[: boundary.start()] if boundary else rest).strip()


def repair_summary(previous: str, text: str) -> str:
    """All six sections: from the reply when present, otherwise from the previous summary."""
    parts = []
    for name in SECTIONS:
        body = _section_body(text, name)
        if body is None and previous:
            body = _section_body(previous, name)
        parts.append(f"## {name}\n{body if body else '(none)'}")
    return "\n\n".join(parts)


def is_context_message(msg: BaseMessage) -> bool:
    return isinstance(msg, HumanMessage) and CONTEXT_FLAG in (msg.additional_kwargs or {})


def make_context_message(task: str, summary: str, compactions: int) -> HumanMessage:
    content = (f"{task}\n\n---\n[Context summary after {compactions} compaction(s); it replaces the earlier "
               f"messages. Treat it as your memory.]\n{summary}")
    return HumanMessage(content=content,
                        additional_kwargs={CONTEXT_FLAG: {"task": task, "summary": summary,
                                                          "compactions": compactions}})


def plan_cutoff(body: Sequence[BaseMessage], counter: TokenCounter, keep_tail_tokens: int) -> int:
    """Index where the body is cut (head = body[:c] is summarized); 0 when nothing can be compacted.

    A cut never lands on a tool result, so a tool call and its results stay together, and the last unit
    (a tool call with its results, or the last message) is always kept.
    """
    n = len(body)
    if n == 0:
        return 0
    last = n - 1
    while last > 0 and isinstance(body[last], ToolMessage):
        last -= 1
    candidates = [i for i in range(1, last + 1) if not isinstance(body[i], ToolMessage)]
    if not candidates:
        return 0
    suffix = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix[i] = suffix[i + 1] + counter.message(body[i])
    for i in candidates:
        if suffix[i] <= keep_tail_tokens:
            return i
    return candidates[-1]


def _render_tool(msg: ToolMessage, clip_chars: int) -> str:
    text = message_text(msg)
    label = f"TOOL RESULT ({msg.name or 'tool'})"
    try:
        env = json.loads(text)
    except ValueError:
        env = None
    if isinstance(env, dict) and env.get("ok") is False:
        err = env.get("error") or {}
        return f"{label}: error {err.get('code')}: {err.get('message')}"
    data = env.get("data") if isinstance(env, dict) else None
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        head = (f"{data.get('path')} lines {data.get('start_line')}-{data.get('end_line')} "
                f"pages {data.get('page_start')}-{data.get('page_end')}")
        body = data["text"]
    elif isinstance(data, dict) and isinstance(data.get("hits"), list):
        head = f"search '{data.get('query')}': {data.get('total_matches')} matches"
        body = "\n".join(
            f"{h.get('path')} page {h.get('page')} lines {h.get('start_line')}-{h.get('end_line')}: {h.get('snippet')}"
            for h in data["hits"])
    else:
        head, body = "", text
    if len(body) > clip_chars:
        body = body[:clip_chars] + f"... [clipped {len(body) - clip_chars} chars; full text in the archive]"
    return f"{label} {head}:\n{body}"


def render_message(msg: BaseMessage, clip_chars: int = 4000) -> str:
    if isinstance(msg, ToolMessage):
        return _render_tool(msg, clip_chars)
    text = message_text(msg)
    if isinstance(msg, AIMessage):
        calls = "; ".join(f"{c['name']}({json.dumps(c['args'], ensure_ascii=False)})" for c in msg.tool_calls)
        if calls:
            text = (text + "\n" if text else "") + f"[tool calls: {calls}]"
        return f"ASSISTANT: {text}"
    if isinstance(msg, HumanMessage):
        return f"USER: {text}"
    return f"{msg.type.upper()}: {text}"


def chunk_rendered(items: Sequence[str], counter: TokenCounter, max_tokens: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    used = 0
    for item in items:
        tokens = counter.text(item)
        if tokens > max_tokens:
            item = item[: max(200, max_tokens * 2)] + "... [clipped]"
            tokens = counter.text(item)
        if current and used + tokens > max_tokens:
            chunks.append("\n\n".join(current))
            current, used = [], 0
        current.append(item)
        used += tokens
    if current:
        chunks.append("\n\n".join(current))
    return chunks


class LLMSummarizer:
    """Folds excerpts into the summary with a model; every call is checked against the token budget."""

    def __init__(self, llm: Any, tracker: BudgetTracker, *, summary_cap_tokens: int, clip_chars: int = 4000,
                 usage_hook: Callable[[BaseMessage], None] | None = None,
                 tracer: TraceWriter | None = None) -> None:
        self.llm = llm
        self.tracker = tracker
        self.cap = summary_cap_tokens
        self.clip_chars = clip_chars
        self.usage_hook = usage_hook
        self.tracer = tracer
        self.calls = 0

    @property
    def counter(self) -> TokenCounter:
        return self.tracker.counter

    def max_chunk_tokens(self, task_tokens: int) -> int:
        fixed = (self.counter.text(COMPACT_SYSTEM) + self.counter.text(FOLD_TEMPLATE)
                 + task_tokens + self.cap + 128)
        allowed = int(self.tracker.config.prompt_limit / max(1.0, self.tracker.calibration)) - fixed
        if allowed < 200:
            raise CompactionFailed("compaction_budget_too_small", f"{allowed} tokens left for excerpts")
        return allowed

    def __call__(self, *, task: str, summary: str, messages: Sequence[BaseMessage],
                 run_id: str | None = None) -> str:
        max_chunk = self.max_chunk_tokens(self.counter.text(task))
        chunks = chunk_rendered([render_message(m, self.clip_chars) for m in messages], self.counter, max_chunk)
        current = summary
        for chunk in chunks:
            current = self._fold(task, current, chunk, run_id)
        return current

    def _ask(self, prompt: str, run_id: str | None) -> str:
        label = f"{run_id}:compaction" if run_id else "compaction"
        try:
            self.tracker.guard(system=COMPACT_SYSTEM, messages=[HumanMessage(prompt)], can_compact=False,
                               run_id=label)
        except BudgetExceeded as exc:
            raise CompactionFailed("compaction_call_refused", str(exc)) from exc
        reply = self.llm.invoke([SystemMessage(COMPACT_SYSTEM), HumanMessage(prompt)])
        self.calls += 1
        if self.usage_hook is not None:
            self.usage_hook(reply)
        if self.tracer is not None:
            usage = usage_of(reply)
            self.tracer.event(run_id, "compaction_call", call=self.calls,
                              input_tokens=usage[0] if usage else None, output_tokens=usage[1] if usage else None)
        return message_text(reply).strip()

    def _note_invalid(self, run_id: str | None, missing: list[str], text: str) -> None:
        if self.tracer is not None:
            self.tracer.event(run_id, "compaction_invalid_reply", missing=missing, reply=text[:800])

    def _fold(self, task: str, summary: str, chunk: str, run_id: str | None) -> str:
        prompt = FOLD_TEMPLATE.format(cap=self.cap, words=int(self.cap * 0.7), task=task,
                                      summary=summary or "(empty)", chunk=chunk)
        text = self._ask(prompt, run_id)
        missing = missing_sections(text)
        if missing:
            self._note_invalid(run_id, missing, text)
            text = self._ask(prompt + f"\n\nYour previous answer lacked the sections {', '.join(missing)}. "
                                      "Return the complete updated summary with all six sections.", run_id)
            missing = missing_sections(text)
            if missing:
                self._note_invalid(run_id, missing, text)
                if not text.strip():
                    raise CompactionFailed("summary_invalid", "empty reply")
                text = repair_summary(summary, text)
        if self.counter.text(text) > self.cap * 1.3:
            shorter = self._ask(SHORTEN_TEMPLATE.format(cap=self.cap, words=int(self.cap * 0.7), summary=text),
                                run_id)
            if not missing_sections(shorter):
                text = shorter
        return text


def _display_path(path: Path) -> str:
    try:
        return Path(os.path.relpath(path, ROOT)).as_posix()
    except ValueError:
        return path.name


class CompactionMiddleware(AgentMiddleware):
    """Checks the budget before EVERY model call and compacts the history when needed."""

    def __init__(self, *, tracker: BudgetTracker, summarizer: Summarizer, archive_dir: Path | str,
                 system: str = "", skills: str = "", budget_tools: Sequence[Any] = (),
                 keep_tail_tokens: int | None = None,
                 on_pause: Callable[[str], None] | None = None,
                 on_compaction: Callable[[dict], None] | None = None,
                 tracer: TraceWriter | None = None,
                 ineffective_fraction: float = 0.75, max_ineffective: int = 3) -> None:
        super().__init__()
        self.tracker = tracker
        self.summarizer = summarizer
        self.archive_dir = Path(archive_dir)
        self.system = system
        self.skills = skills
        self.budget_tools = list(budget_tools)
        self.keep_tail_tokens = (keep_tail_tokens if keep_tail_tokens is not None
                                 else int(tracker.config.prompt_limit * 0.3))
        self.on_pause = on_pause
        self.on_compaction = on_compaction
        self.ineffective_fraction = ineffective_fraction
        self.max_ineffective = max_ineffective
        self._ineffective = 0
        self.tracer = tracer
        self.run_id: str | None = None

    def _trace(self, type_: str, **fields: Any) -> None:
        if self.tracer is not None:
            self.tracer.event(self.run_id, type_, **fields)

    def _check(self, messages: Sequence[BaseMessage], can_compact: bool):
        return self.tracker.check(system=self.system, skills=self.skills, tools=self.budget_tools,
                                  messages=messages, can_compact=can_compact, run_id=self.run_id)

    def _archive(self, number: int, messages: Sequence[BaseMessage]) -> ArtifactRef:
        path = self.archive_dir / f"compaction_{number:03d}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = ("\n".join(json.dumps(summarize_message(m), ensure_ascii=False) for m in messages) + "\n").encode()
        path.write_bytes(data)
        return ArtifactRef(artifact_id=f"compaction-{number:03d}", path=str(path), size_bytes=len(data),
                           sha256=hashlib.sha256(data).hexdigest())

    def _compact(self, messages: list[BaseMessage]) -> tuple[list[BaseMessage], dict]:
        if messages and is_context_message(messages[0]):
            info = messages[0].additional_kwargs[CONTEXT_FLAG]
            task, summary, count = info["task"], info["summary"], int(info["compactions"])
            prefix: list[BaseMessage] = []
            body = messages[1:]
        else:
            first = next((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), None)
            if first is None:
                raise CompactionFailed("no_task_message")
            task, summary, count = message_text(messages[first]), "", 0
            prefix, body = messages[:first], messages[first + 1:]
        cut = plan_cutoff(body, self.tracker.counter, self.keep_tail_tokens)
        if cut == 0:
            raise CompactionFailed("no_safe_cutoff")
        head, tail = prefix + body[:cut], body[cut:]
        # the reported usage of kept AI messages describes the removed history, so it must not anchor later checks
        tail = [m.model_copy(update={"usage_metadata": None}) if isinstance(m, AIMessage) else m for m in tail]
        artifact = self._archive(count + 1, head)
        calls_before = getattr(self.summarizer, "calls", 0)
        new_summary = self.summarizer(task=task, summary=summary, messages=head, run_id=self.run_id)
        info_out = {"number": count + 1, "summary": new_summary, "artifact": artifact, "removed": len(head),
                    "kept": len(tail), "compaction_calls": getattr(self.summarizer, "calls", 0) - calls_before}
        return [make_context_message(task, new_summary, count + 1), *tail], info_out

    def _pause(self, reason: str, update: list[BaseMessage]) -> dict[str, Any]:
        self._trace("pause", reason=reason)
        if self.on_pause is not None:
            self.on_pause(reason)
        notice = AIMessage(
            content=(f"Task paused: {reason}. The context cannot be reduced any further; resume after "
                     "raising the working limit or narrowing the task."),
            additional_kwargs={PAUSE_FLAG: reason},
        )
        return {"messages": [*update, notice], "jump_to": "end"}

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        messages = list(state["messages"])
        decision = self._check(messages, can_compact=True)
        if decision.action == "allow":
            return None
        if decision.action == "refuse":
            return self._pause(decision.reason, [])
        before = decision.breakdown.prompt_tokens
        try:
            new_messages, info = self._compact(messages)
        except CompactionFailed as exc:
            if decision.reason == "above_compaction_threshold":
                self._trace("compaction_skipped", reason=exc.reason, prompt_tokens=before)
                return None
            return self._pause(exc.reason, [])
        after = self._check(new_messages, can_compact=False)
        info["tokens_before"] = before
        info["tokens_after"] = after.breakdown.prompt_tokens
        if info["tokens_after"] >= self.ineffective_fraction * self.tracker.config.prompt_limit:
            self._ineffective += 1
            self._trace("compaction_ineffective", count=self._ineffective, tokens_after=info["tokens_after"],
                        prompt_limit=self.tracker.config.prompt_limit)
        else:
            self._ineffective = 0
        self._trace(
            "compaction", compaction_index=info["number"], tokens_before=before,
            tokens_after=info["tokens_after"], removed_messages=info["removed"], kept_messages=info["kept"],
            summary_tokens=self.tracker.counter.text(info["summary"]),
            compaction_calls=info["compaction_calls"],
            archive=_display_path(Path(info["artifact"].path)), archive_sha256=info["artifact"].sha256,
            trigger=decision.reason,
        )
        if self.on_compaction is not None:
            self.on_compaction(info)
        update = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *new_messages]
        if after.action == "refuse":
            return self._pause("context_does_not_fit_after_compaction", update)
        if self._ineffective >= self.max_ineffective:
            return self._pause("compaction_ineffective", update)
        return {"messages": update}
