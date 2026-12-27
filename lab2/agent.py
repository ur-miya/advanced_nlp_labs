from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Sequence

from langchain.agents import create_agent

from lab2.prompts import SYSTEM_PROMPT
from lab2.tools import build_lab2_tools
from shared.config import Settings
from shared.harness.artifacts import ArtifactStore, ToolOutputMiddleware, build_artifact_tools
from shared.harness.budget import DEFAULT_CALIBRATION, BudgetConfig, BudgetTracker, TokenCounter
from shared.harness.compaction import CompactionMiddleware, LLMSummarizer
from shared.harness.evidence import build_evidence_tool
from shared.harness.guardrails import ActionLog, GuardrailConfig, GuardrailMiddleware
from shared.llm import build_chat_model
from shared.tracing import TraceWriter


def build_task_agent(settings: Settings, workspace: Path | str, *, working_limit: int, archive_dir: Path | str,
                     checkpointer: Any, tracer: TraceWriter | None = None, llm: Any = None,
                     usage_hook: Callable[[Any], None] | None = None,
                     on_pause: Callable[[str], None] | None = None,
                     on_compaction: Callable[[dict], None] | None = None,
                     artifact_store: ArtifactStore | None = None,
                     on_artifact: Callable[[Any], None] | None = None,
                     guardrail_config: GuardrailConfig | None = None,
                     get_state: Callable[[], Any] | None = None,
                     add_usage: Callable[[dict], None] | None = None,
                     action_log: ActionLog | None = None,
                     tools_override: Sequence[Any] | None = None,
                     update_state: Callable[[Callable[[Any], Any]], Any] | None = None,
                     system_prompt: str = SYSTEM_PROMPT):
    cfg = BudgetConfig.from_settings(settings, working_limit=working_limit)
    tracker = BudgetTracker(cfg, TokenCounter(), tracer=tracer, initial_calibration=DEFAULT_CALIBRATION)
    max_result_chars = int(cfg.prompt_limit * 0.7)
    if tools_override is not None:
        tools = list(tools_override)
        if artifact_store is not None:
            tools += build_artifact_tools(artifact_store, max_result_chars)
    else:
        tools = build_lab2_tools(workspace, artifact_store, max_result_chars)
    if get_state is not None and update_state is not None:
        tools = [*tools, build_evidence_tool(get_state, update_state)]
    output_middleware = []
    if artifact_store is not None:
        output_middleware.append(ToolOutputMiddleware(
            artifact_store, max_result_chars=max_result_chars, max_step_chars=int(cfg.prompt_limit * 1.4),
            tracer=tracer, on_artifact=on_artifact))
    guard_middleware = []
    if guardrail_config is not None:
        guard_middleware.append(GuardrailMiddleware(
            config=guardrail_config, workspace=workspace, get_state=get_state, add_usage=add_usage,
            action_log=action_log, tracer=tracer, on_pause=on_pause,
            estimate_prompt=lambda msgs: tracker.measure(system=system_prompt, tools=tools,
                                                         messages=msgs).prompt_tokens))
    cap = min(max(300, int(cfg.prompt_limit * 0.15)), cfg.reserve_output - 100)
    compaction_llm = build_chat_model(replace(settings, llm_enable_thinking=False,
                                              llm_max_tokens=cfg.reserve_output))
    summarizer = LLMSummarizer(compaction_llm, tracker, summary_cap_tokens=cap, usage_hook=usage_hook,
                               tracer=tracer)
    middleware = CompactionMiddleware(tracker=tracker, summarizer=summarizer, archive_dir=archive_dir,
                                      system=system_prompt, budget_tools=tools, tracer=tracer,
                                      keep_tail_tokens=int(cfg.prompt_limit * 0.2),
                                      on_pause=on_pause, on_compaction=on_compaction)
    agent = create_agent(model=llm if llm is not None else build_chat_model(settings), tools=tools,
                         system_prompt=system_prompt, middleware=[*output_middleware, *guard_middleware, middleware], checkpointer=checkpointer,
                         name="harness_agent")
    return agent, [*output_middleware, *guard_middleware, middleware], tracker
