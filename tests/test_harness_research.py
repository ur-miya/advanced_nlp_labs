import pytest

from shared.harness.research import (
    add_query,
    counts,
    enqueue,
    mark_done,
    mark_error,
    mark_running,
    next_pending,
    normalize_url,
)
from shared.harness.state import TaskState, UrlStatus


@pytest.mark.parametrize("raw,expected", [
    ("HTTP://Example.COM/a/?utm_source=x&b=2&a=1#frag", "http://example.com/a?a=1&b=2"),
    ("https://example.com:443/x/", "https://example.com/x"),
    ("http://localhost:8080/x", "http://localhost:8080/x"),
    ("https://example.com", "https://example.com/"),
    ("https://example.com/?fbclid=1&q=a%20b", "https://example.com/?q=a+b"),
])
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_duplicates_are_not_queued_twice():
    state = TaskState.new("g")
    state, added = enqueue(state, "https://Example.com/page/?utm_campaign=a", "search result 1 for 'rag'")
    assert added and state.url_queue[0].reason == "search result 1 for 'rag'"
    for variant in ("https://example.com/page", "https://example.com/page/#top", "https://example.com:443/page"):
        state, added = enqueue(state, variant, "again")
        assert not added
    assert len(state.url_queue) == 1


def test_statuses_reasons_and_attempts():
    state = TaskState.new("g")
    for i in range(3):
        state, _ = enqueue(state, f"https://e.test/{i}", f"rank {i}")
    state = mark_running(state, "https://e.test/0")
    assert state.url_queue[0].status == UrlStatus.RUNNING and state.url_queue[0].attempts == 1
    state = mark_done(state, "https://e.test/0", "read 1200 characters")
    assert state.url_queue[0].status == UrlStatus.DONE and "rank 0" in state.url_queue[0].reason
    state = mark_error(state, "https://e.test/1/", "HTTP 404")
    assert state.url_queue[1].status == UrlStatus.ERROR and state.url_queue[1].error == "HTTP 404"
    assert counts(state) == {"pending": 1, "running": 0, "done": 1, "error": 1}
    assert [i.url for i in next_pending(state)] == ["https://e.test/2"]


def test_a_page_fetched_without_being_queued_is_recorded():
    state = mark_done(TaskState.new("g"), "https://direct.test/a", "fetched directly")
    assert state.url_queue[0].status == UrlStatus.DONE and state.url_queue[0].reason == "fetched directly"


def test_queries_are_kept_once_and_survive_serialization():
    state = add_query(add_query(TaskState.new("g"), "rag overview"), "rag overview")
    state, _ = enqueue(state, "https://e.test/a", "r")
    assert state.queries == ["rag overview"]
    assert TaskState.model_validate_json(state.model_dump_json()) == state
