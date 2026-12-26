from shared.config import get_settings


def test_defaults_are_sane():
    s = get_settings()
    assert s.llm_base_url.startswith("http")
    assert s.llm_context_window >= s.context_budget_tokens > 0
    assert s.llm_max_tokens >= 1024


def test_api_key_not_in_repr():
    s = get_settings()
    if s.llm_api_key:
        assert s.llm_api_key not in repr(s)
