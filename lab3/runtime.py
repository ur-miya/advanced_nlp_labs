# Shared runtime of the main agent and the subagents: model, harness store, checkpointer, tracing.
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from elasticsearch import Elasticsearch

from lab2.agent import build_task_agent
from shared.config import ROOT, get_settings
from shared.harness.artifacts import ArtifactStore
from shared.harness.checkpointing import open_checkpointer
from shared.harness.guardrails import ActionLog, GuardrailConfig
from shared.harness.runner import (make_artifact_callback, make_compaction_callback, make_pause_callback,
                                   make_state_getter, make_state_updater, make_usage_adder, make_usage_hook)
from shared.harness.store import TaskStore
from shared.levels.embedder import Embedder
from shared.levels.tools import Corpus
from shared.tracing import TraceWriter

LAB3 = ROOT / "lab3"
WORKSPACE = LAB3 / "workspace"
STATE_ROOT = LAB3 / "state"


def open_agent_runtime(tag: str, *, trace_name: str, working_limit: int = 32768, max_tokens: int = 2048) -> SimpleNamespace:
    settings = replace(get_settings(), context_budget_tokens=working_limit, llm_max_tokens=max_tokens,
                       llm_enable_thinking=False)
    es = Elasticsearch(settings.es_url, request_timeout=30)
    if not es.ping():
        raise SystemExit(f"error: Elasticsearch is not reachable at {settings.es_url}")
    state_dir = STATE_ROOT / tag
    state_dir.mkdir(parents=True, exist_ok=True)
    tracer = TraceWriter(state_dir / f"{trace_name}.jsonl", f"lab3-{tag}-{trace_name}", secrets=[settings.llm_api_key])
    store = TaskStore(state_dir / "harness.sqlite")
    saver = open_checkpointer(state_dir / "checkpoints.sqlite")
    corpus = Corpus(es, Embedder(), WORKSPACE)

    def make_agent(task_id: str, tools: list, prompt: str, cfg: GuardrailConfig):
        return build_task_agent(
            settings, WORKSPACE, working_limit=working_limit, archive_dir=state_dir / "archive", checkpointer=saver,
            tracer=tracer, usage_hook=make_usage_hook(store, task_id),
            artifact_store=ArtifactStore(state_dir / "artifacts"), on_artifact=make_artifact_callback(store, task_id),
            guardrail_config=cfg, get_state=make_state_getter(store, task_id), add_usage=make_usage_adder(store, task_id),
            update_state=make_state_updater(store, task_id), action_log=ActionLog(state_dir / "actions.sqlite"),
            on_pause=make_pause_callback(store, task_id), on_compaction=make_compaction_callback(store, task_id),
            tools_override=tools, system_prompt=prompt)

    def close() -> None:
        saver.conn.close()
        store.close()

    return SimpleNamespace(settings=settings, es=es, state_dir=state_dir, tracer=tracer, store=store, saver=saver,
                           corpus=corpus, make_agent=make_agent, close=close, working_limit=working_limit,
                           max_tokens=max_tokens, tag=tag)


def guard(max_tokens: int, total: int, *, model_calls: int = 200, tool_calls: int = 500, wall: float = 3600.0) -> GuardrailConfig:
    return GuardrailConfig(max_model_calls=model_calls, max_tool_calls=tool_calls, max_total_tokens=total,
                           reserve_output_tokens=max_tokens, max_wall_seconds=wall, write_allowed_prefixes=("out/",))
