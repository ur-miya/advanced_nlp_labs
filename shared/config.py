from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _get(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _flag(value: str) -> bool:
    return value.strip().lower() not in ("0", "false", "no", "off")


@dataclass(frozen=True)
class Settings:
    llm_base_url: str
    llm_api_key: str = field(repr=False)
    llm_model: str
    llm_context_window: int
    llm_max_tokens: int
    llm_timeout: float
    llm_enable_thinking: bool
    agent_recursion_limit: int
    context_budget_tokens: int
    embedding_model_path: Path
    es_url: str
    searxng_url: str
    llm_max_retries: int = 0


def get_settings() -> Settings:
    return Settings(
        llm_base_url=_get("LLM_BASE_URL", "http://10.32.2.11:35000/v1").rstrip("/"),
        llm_api_key=_get("LLM_API_KEY", ""),
        llm_model=_get("LLM_MODEL", "qwen3.8-27b"),
        llm_context_window=int(_get("LLM_CONTEXT_WINDOW", "262144")),
        llm_max_tokens=int(_get("LLM_MAX_TOKENS", "4096")),
        llm_timeout=float(_get("LLM_TIMEOUT", "120")),
        llm_enable_thinking=_flag(_get("LLM_ENABLE_THINKING", "1")),
        agent_recursion_limit=int(_get("AGENT_RECURSION_LIMIT", "80")),
        context_budget_tokens=int(_get("CONTEXT_BUDGET_TOKENS", "16000")),
        embedding_model_path=ROOT / _get("EMBEDDING_MODEL_PATH", "models/e5-small"),
        es_url=_get("ES_URL", "http://localhost:9200"),
        searxng_url=_get("SEARXNG_URL", "http://localhost:8888"),
        llm_max_retries=int(_get("LLM_MAX_RETRIES", "0")),
    )
