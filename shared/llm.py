from __future__ import annotations

from langchain_openai import ChatOpenAI

from shared.config import Settings


def build_chat_model(settings: Settings) -> ChatOpenAI:
    extra_body = None if settings.llm_enable_thinking else {"chat_template_kwargs": {"enable_thinking": False}}
    return ChatOpenAI(
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "missing",
        temperature=0,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
        extra_body=extra_body,
    )
