from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from shared.harness.state import TaskState
from shared.tracing import TraceWriter, message_text

PER_MESSAGE_OVERHEAD = 4
CALIBRATION_MIN = 0.5
CALIBRATION_MAX = 2.0
# Measured against the model server: server tokens / tiktoken tokens is 1.07-1.16 for text and 1.5 for tool schemas.
DEFAULT_CALIBRATION = 1.2


class TokenCounter:
    """Local estimate of token counts; tiktoken when it is available, otherwise about 4 characters per token."""

    def __init__(self, encoding_name: str = "cl100k_base", *, force_fallback: bool = False) -> None:
        self._enc: Any = None
        if not force_fallback:
            try:
                import tiktoken

                self._enc = tiktoken.get_encoding(encoding_name)
            except Exception:  # noqa: BLE001 - offline or missing vocabulary: use the fallback
                self._enc = None

    @property
    def exact_tokenizer(self) -> bool:
        return self._enc is not None

    def text(self, value: str) -> int:
        if not value:
            return 0
        if self._enc is not None:
            return len(self._enc.encode(value, disallowed_special=()))
        return (len(value) + 3) // 4

    def message(self, msg: BaseMessage) -> int:
        total = PER_MESSAGE_OVERHEAD + self.text(message_text(msg))
        if isinstance(msg, AIMessage):
            for call in msg.tool_calls:
                payload = {"id": call["id"], "name": call["name"], "args": call["args"]}
                total += self.text(json.dumps(payload, ensure_ascii=False))
        if isinstance(msg, ToolMessage):
            total += self.text(msg.tool_call_id or "")
        return total

    def messages(self, msgs: Sequence[BaseMessage]) -> int:
        return sum(self.message(m) for m in msgs)

    def tools(self, tools: Sequence[Any]) -> int:
        return sum(self.text(json.dumps(convert_to_openai_tool(t), sort_keys=True)) for t in tools)


@dataclass(frozen=True)
class BudgetConfig:
    context_window: int
    working_limit: int
    reserve_output: int
    safety_margin: int = 256
    compact_ratio: float = 0.8

    def __post_init__(self) -> None:
        if self.working_limit > self.context_window:
            raise ValueError(
                f"working limit {self.working_limit} exceeds the model context window {self.context_window}"
            )
        if self.reserve_output < 1 or self.safety_margin < 0 or not 0 < self.compact_ratio <= 1:
            raise ValueError("invalid reserve_output, safety_margin or compact_ratio")
        if self.prompt_limit < 256:
            raise ValueError(
                f"prompt limit is {self.prompt_limit} tokens (working limit {self.working_limit} minus "
                f"reserve {self.reserve_output} and margin {self.safety_margin}); lower the answer limit "
                "(LLM_MAX_TOKENS) or raise the working limit"
            )

    @property
    def prompt_limit(self) -> int:
        return self.working_limit - self.reserve_output - self.safety_margin

    @property
    def compact_trigger(self) -> int:
        return int(self.prompt_limit * self.compact_ratio)

    @classmethod
    def from_settings(cls, settings: Any, *, working_limit: int | None = None,
                      reserve_output: int | None = None, safety_margin: int = 256) -> "BudgetConfig":
        return cls(
            context_window=settings.llm_context_window,
            working_limit=working_limit or settings.context_budget_tokens,
            reserve_output=reserve_output or settings.llm_max_tokens,
            safety_margin=safety_margin,
        )


@dataclass(frozen=True)
class BudgetBreakdown:
    system: int
    skills: int
    tools: int
    summary: int
    history: int
    estimate: int  # plain sum of the five parts, as counted locally
    prompt_tokens: int  # value used for the decision
    source: str  # "estimate" or "usage+delta"
    calibration: float
    prompt_limit: int
    reserve_output: int
    safety_margin: int

    @property
    def fixed_tokens(self) -> int:
        return math.ceil((self.system + self.skills + self.tools + self.summary) * self.calibration)

    def components(self) -> dict[str, int]:
        return {"system": self.system, "skills": self.skills, "tools": self.tools,
                "summary": self.summary, "history": self.history}


@dataclass(frozen=True)
class BudgetDecision:
    action: str  # allow | compact | refuse
    reason: str
    breakdown: BudgetBreakdown


class BudgetExceeded(RuntimeError):
    def __init__(self, decision: BudgetDecision) -> None:
        b = decision.breakdown
        super().__init__(
            f"model call refused: {decision.reason} (prompt {b.prompt_tokens} tokens, limit {b.prompt_limit}, "
            f"fixed part {b.fixed_tokens})"
        )
        self.decision = decision


def usage_of(message: BaseMessage) -> tuple[int, int] | None:
    """(input_tokens, output_tokens) reported by the server for this AI message, or None."""
    if not isinstance(message, AIMessage):
        return None
    usage = message.usage_metadata
    if not usage or usage.get("input_tokens") is None:
        return None
    return int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


def record_usage(state: TaskState, message: BaseMessage) -> TaskState:
    inp, out = usage_of(message) or (0, 0)
    usage = state.usage.model_copy(update={
        "input_tokens": state.usage.input_tokens + inp,
        "output_tokens": state.usage.output_tokens + out,
        "model_calls": state.usage.model_calls + 1,
    })
    return state.model_copy(update={"usage": usage})


def _last_usage(msgs: Sequence[BaseMessage]) -> tuple[int, int] | None:
    for index in range(len(msgs) - 1, -1, -1):
        usage = usage_of(msgs[index])
        if usage and usage[0] > 0:
            return index, usage[0]
    return None


class BudgetTracker:
    def __init__(self, config: BudgetConfig, counter: TokenCounter | None = None,
                 tracer: TraceWriter | None = None, initial_calibration: float = 1.0) -> None:
        self.config = config
        self.counter = counter or TokenCounter()
        self.tracer = tracer
        self.calibration = initial_calibration
        self.checks = 0

    def measure(self, *, system: str = "", skills: str = "", tools: Sequence[Any] = (),
                summary: str = "", messages: Sequence[BaseMessage] = ()) -> BudgetBreakdown:
        c = self.counter
        msgs = list(messages)
        parts = {"system": c.text(system), "skills": c.text(skills), "tools": c.tools(tools),
                 "summary": c.text(summary), "history": c.messages(msgs)}
        fixed = parts["system"] + parts["skills"] + parts["tools"] + parts["summary"]
        estimate = fixed + parts["history"]
        anchor = _last_usage(msgs)
        ratio = None
        if anchor is not None:
            index, reported = anchor
            prefix = fixed + c.messages(msgs[:index])
            if prefix > 0:
                ratio = reported / prefix
        if ratio is not None and CALIBRATION_MIN <= ratio <= CALIBRATION_MAX:
            self.calibration = ratio
            prompt_tokens = reported + math.ceil(c.messages(msgs[index:]) * ratio)
            source = "usage+delta"
        else:
            # no usage, or the usage belongs to a history that has since been replaced (stale anchor)
            prompt_tokens = math.ceil(estimate * self.calibration)
            source = "estimate"
        cfg = self.config
        return BudgetBreakdown(
            estimate=estimate, prompt_tokens=prompt_tokens, source=source, calibration=self.calibration,
            prompt_limit=cfg.prompt_limit, reserve_output=cfg.reserve_output, safety_margin=cfg.safety_margin,
            **parts,
        )

    def check(self, *, system: str = "", skills: str = "", tools: Sequence[Any] = (), summary: str = "",
              messages: Sequence[BaseMessage] = (), can_compact: bool = True,
              run_id: str | None = None) -> BudgetDecision:
        b = self.measure(system=system, skills=skills, tools=tools, summary=summary, messages=messages)
        limit = self.config.prompt_limit
        if b.fixed_tokens >= limit:
            action, reason = "refuse", "fixed_overhead_exceeds_limit"
        elif b.prompt_tokens > limit:
            action, reason = ("compact" if can_compact else "refuse"), "prompt_exceeds_limit"
        elif b.prompt_tokens > self.config.compact_trigger and can_compact:
            action, reason = "compact", "above_compaction_threshold"
        else:
            action, reason = "allow", "within_budget"
        self.checks += 1
        if self.tracer is not None:
            self.tracer.event(
                run_id, "budget_check", call_index=self.checks, action=action, reason=reason,
                prompt_tokens=b.prompt_tokens, estimate=b.estimate, source=b.source,
                calibration=round(b.calibration, 4), prompt_limit=limit,
                reserve_output=b.reserve_output, safety_margin=b.safety_margin,
                components=b.components(),
            )
        return BudgetDecision(action, reason, b)

    def guard(self, **kwargs: Any) -> BudgetDecision:
        """Check before a model call; raises BudgetExceeded when the call must not be made."""
        decision = self.check(**kwargs)
        if decision.action == "refuse":
            raise BudgetExceeded(decision)
        return decision
