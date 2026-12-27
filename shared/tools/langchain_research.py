from __future__ import annotations

from typing import Any, Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.harness import research
from shared.harness.state import TaskState
from shared.results import ToolResult
from shared.tools.langchain_tools import _validation_error
from shared.tools.web_research import PageCache, fetch_page
from shared.tools.web_research import web_search as run_search

SNIPPET_CHARS = 100
TITLE_CHARS = 80
FETCH_CHARS = 2000
MAX_SEARCH_RESULTS = 8
RETRYABLE_CODES = {"timeout", "connection_error", "http_5xx", "rate_limited", "tool_timeout"}
FETCH_KEYS = ("url", "final_url", "title", "status", "redirects", "http_requests", "cache_hit", "duplicate_of", "text")
STATUSES = {"pending", "running", "done", "error", "all"}


class SearchArgs(BaseModel):
    query: str = Field(description="Search query in plain words.")
    max_results: int = Field(default=6, description="Number of results to return (1-8).")


class FetchArgs(BaseModel):
    url: str = Field(description="Full http(s) URL, taken from a search result.")


class QueueArgs(BaseModel):
    status: str = Field(default="pending", description="pending, running, done, error or all.")
    limit: int = Field(default=10, description="Maximum number of entries to list (1-30).")


def build_research_tools(*, cache: PageCache, update_state: Callable[[Callable[[TaskState], TaskState]], Any],
                         get_state: Callable[[], TaskState], searxng_url: str, client: Any = None,
                         transport: Any = None, fallback: Callable[[str, int], list[dict]] | None = None,
                         max_attempts: int = 2, only_queued: bool = False
                         ) -> list[StructuredTool]:
    refused = [0]

    def _search(query: str, max_results: int = 6) -> str:
        max_results = max(1, min(max_results, MAX_SEARCH_RESULTS))
        kwargs: dict[str, Any] = {"searxng_url": searxng_url, "client": client}
        if fallback is not None:
            kwargs["fallback"] = fallback
        result = run_search(query, max_results, **kwargs)
        if not result.ok:
            return result.to_json()
        data, added = result.data, [0]

        def mutate(state: TaskState) -> TaskState:
            state = research.add_query(state, data["query"])
            for item in data["results"]:
                state, new = research.enqueue(state, item["url"], f"search result {item['rank']} for '{data['query']}'")
                added[0] += new
            return state

        update_state(mutate)
        shown = [{"rank": r["rank"], "title": r["title"][:TITLE_CHARS], "url": r["url"],
                  "snippet": r["snippet"][:SNIPPET_CHARS]} for r in data["results"]]
        return ToolResult.success({
            "query": data["query"], "engine": data["engine"], "fallback_used": data["fallback_used"],
            "results": shown, "queued_new": added[0], "already_queued": len(shown) - added[0],
            "http_requests": data["http_requests"]}).to_json()

    def _fetch(url: str) -> str:
        key = research.normalize_url(url)
        item = next((i for i in get_state().url_queue if research.normalize_url(i.url) == key), None)
        if only_queued and item is None:
            refused[0] += 1
            pending = [p.url for p in get_state().url_queue if p.status.value == "pending"][:3]
            advice = ("Next pages to read: " + ", ".join(pending)) if pending else "Run web_search with a different query to find more pages."
            if refused[0] >= 3:
                advice = f"You were refused {refused[0]} times in a row for URLs that are not search results; do not guess URLs. " + advice
            return ToolResult.fail("not_in_results", "this URL was not returned by web_search; fetch only URLs from search results. " + advice,
                                   {"url": url, "http_requests": 0, "pending_urls": pending}).to_json()
        refused[0] = 0
        if item is not None and item.status.value == "error":
            code = item.error.split(":", 1)[0]
            if code not in RETRYABLE_CODES or item.attempts >= max_attempts:
                return ToolResult.fail("already_failed", f"this URL already failed ({item.error[:120]}); choose another page",
                                       {"url": url, "http_requests": 0}).to_json()
        update_state(lambda s: research.mark_running(s, url))
        result = fetch_page(url, cache=cache, transport=transport)
        if result.ok:
            note = f"read {len(result.data.get('text', ''))} characters" + (" (cache)" if result.data.get("cache_hit") else "")
            if result.data.get("duplicate_of"):
                note += f"; same content as {result.data['duplicate_of']}"
            update_state(lambda s: research.mark_done(s, url, note))
            trimmed = {k: result.data[k] for k in FETCH_KEYS if k in result.data}
            full = trimmed.get("text", "")
            trimmed["text"] = full[:FETCH_CHARS]
            trimmed["text_chars_total"] = len(full)
            trimmed["text_truncated"] = len(full) > FETCH_CHARS
            return ToolResult.success(trimmed, truncated=result.truncated or len(full) > FETCH_CHARS).to_json()
        reason = f"{result.error.code}: {result.error.message}"
        update_state(lambda s: research.mark_error(s, url, reason))
        return result.to_json()

    def _queue(status: str = "pending", limit: int = 10) -> str:
        status = (status or "pending").strip().lower()
        if status not in STATUSES:
            return ToolResult.fail("invalid_argument", f"status must be one of {sorted(STATUSES)}").to_json()
        state = get_state()
        items = [i for i in state.url_queue if status == "all" or i.status.value == status][: max(1, min(int(limit), 30))]
        return ToolResult.success({
            "counts": research.counts(state), "queries": state.queries, "listed": status,
            "items": [{"url": i.url, "status": i.status.value, "reason": i.reason[:120], "error": i.error}
                      for i in items]}).to_json()

    specs = [
        ("web_search", _search, SearchArgs,
         "Search the web (no URL needed). Returns ranked results with title, url and snippet; new URLs are added to "
         "the research queue. Use different queries for different aspects of the topic."),
        ("web_fetch", _fetch, FetchArgs,
         "Fetch one page by URL and return the first 2000 characters of its text (title, abstract or introduction). "
         "Failed pages are marked in the queue with the reason."),
        ("research_queue", _queue, QueueArgs,
         "Show the research queue: counts per status, the queries made so far and the entries of one status "
         "(pending, running, done, error or all)."),
    ]
    return [StructuredTool.from_function(func=f, name=n, args_schema=s, description=d,
                                         handle_validation_error=_validation_error) for n, f, s, d in specs]
