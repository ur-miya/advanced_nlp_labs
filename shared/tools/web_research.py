from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import httpx

from shared.harness.research import normalize_url
from shared.results import ToolResult
from shared.tools import fs_web
from shared.tools.common import ToolArgumentError, ToolFailure, check_int, tool_guard

SEARCH_TIMEOUT_S = 20.0
MAX_QUERY_CHARS = 300
DEFAULT_RESULTS = 10
MAX_RESULTS = 20


class PageCache:
    """Fetched pages by normalized URL; with a directory the cache survives a restart."""

    def __init__(self, directory: Path | str | None = None) -> None:
        self.directory = Path(directory) if directory else None
        if self.directory:
            self.directory.mkdir(parents=True, exist_ok=True)
        self._memory: dict[str, dict] = {}
        self._hashes: dict[str, str] = {}
        self.hits = 0

    def _path(self, key: str) -> Path:
        return self.directory / (hashlib.sha256(key.encode("utf-8")).hexdigest()[:24] + ".json")

    def get(self, url: str) -> dict | None:
        key = normalize_url(url)
        if key in self._memory:
            return self._memory[key]
        if self.directory and self._path(key).exists():
            data = json.loads(self._path(key).read_text(encoding="utf-8"))
            self._memory[key] = data
            return data
        return None

    def put(self, url: str, data: dict) -> None:
        key = normalize_url(url)
        self._memory[key] = data
        if self.directory:
            self._path(key).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def duplicate_of(self, content_hash: str, url: str) -> str | None:
        first = self._hashes.setdefault(content_hash, url)
        return None if first == url else first


def _searxng(query: str, base_url: str, client: httpx.Client | None) -> tuple[list[dict], list]:
    owns = client is None
    client = client or httpx.Client(timeout=SEARCH_TIMEOUT_S, trust_env=False)
    try:
        response = client.get(f"{base_url.rstrip('/')}/search", params={"q": query, "format": "json"})
    finally:
        if owns:
            client.close()
    if response.status_code >= 500:
        raise ToolFailure("http_5xx", f"the search service answered HTTP {response.status_code}")
    if response.status_code != 200:
        raise ToolFailure("search_unavailable", f"the search service answered HTTP {response.status_code}")
    payload = response.json()
    items = [{"title": x.get("title") or "", "url": x.get("url") or "", "snippet": x.get("content") or "",
              "engine": x.get("engine")} for x in payload.get("results", [])]
    return items, payload.get("unresponsive_engines") or []


def _ddgs(query: str, max_results: int) -> list[dict]:
    try:
        from ddgs import DDGS
    except ImportError:
        raise ToolFailure("search_unavailable", "the ddgs package is not installed")
    try:
        rows = DDGS().text(query, max_results=max_results)
    except Exception as exc:  # noqa: BLE001 - the library raises its own exception types
        raise ToolFailure("search_unavailable", f"ddgs failed: {type(exc).__name__}")
    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", ""), "engine": "ddgs"}
            for r in rows]


def _clean(items: list[dict], limit: int) -> list[dict]:
    seen, out = set(), []
    for item in items:
        url = (item.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        key = normalize_url(url)
        if key in seen:
            continue
        seen.add(key)
        out.append({**item, "url": url, "rank": len(out) + 1})
        if len(out) >= limit:
            break
    return out


@tool_guard
def web_search(query: Any, max_results: Any = None, *, searxng_url: str = "http://localhost:8888",
               client: httpx.Client | None = None,
               fallback: Callable[[str, int], list[dict]] = _ddgs) -> ToolResult:
    """Search the web; every search counts as one request (two when the fallback is used)."""
    if not isinstance(query, str) or not query.strip():
        raise ToolArgumentError("query must be a non-empty string")
    query = query.strip()
    if len(query) > MAX_QUERY_CHARS:
        raise ToolArgumentError(f"query is longer than {MAX_QUERY_CHARS} characters")
    limit = check_int("max_results", max_results, lo=1, hi=MAX_RESULTS, default=DEFAULT_RESULTS)
    requests, engine, error, items, unresponsive = 1, "searxng", None, [], []
    try:
        items, unresponsive = _searxng(query, searxng_url, client)
    except httpx.TimeoutException:
        error = ToolFailure("timeout", "the search service timed out")
    except httpx.ConnectError:
        error = ToolFailure("connection_error", "cannot connect to the search service")
    except httpx.HTTPError as exc:
        error = ToolFailure("search_unavailable", f"search request failed: {type(exc).__name__}")
    except ToolFailure as exc:
        error = exc
    except ValueError:
        error = ToolFailure("search_unavailable", "the search service returned invalid JSON")
    items = _clean(items, limit)
    fallback_used = False
    if error is not None or not items:
        requests += 1
        try:
            items, fallback_used, engine = _clean(fallback(query, limit), limit), True, "ddgs"
        except ToolFailure as exc:
            if error is not None:
                raise ToolFailure(error.code, error.message, {"http_requests": requests})
            if not items:
                items = []
            engine = "searxng"
            del exc
    data = {"query": query, "engine": engine, "fallback_used": fallback_used, "results": items,
            "total": len(items), "unresponsive_engines": unresponsive, "http_requests": requests}
    return ToolResult.success(data)


def fetch_page(url: Any, *, cache: PageCache | None = None, transport: httpx.BaseTransport | None = None) -> ToolResult:
    """web_fetch with a cache, the number of HTTP requests made and retryable error codes."""
    cached = None
    if cache is not None and isinstance(url, str):
        try:
            cached = cache.get(url)
        except Exception:  # noqa: BLE001 - a malformed URL is reported by web_fetch below
            cached = None
    if cached is not None:
        cache.hits += 1
        return ToolResult.success({**cached, "cache_hit": True, "http_requests": 0}, truncated=bool(cached.get("truncated_text")))
    result = fs_web.web_fetch(url, transport=transport)
    if result.ok:
        data = dict(result.data)
        data["http_requests"] = int(data.get("redirects", 0)) + 1
        data["cache_hit"] = False
        data["truncated_text"] = result.truncated
        data["content_hash"] = hashlib.sha256((data.get("text") or "").encode("utf-8")).hexdigest()
        if cache is not None:
            duplicate = cache.duplicate_of(data["content_hash"], data.get("final_url") or str(url))
            if duplicate:
                data["duplicate_of"] = duplicate
            cache.put(str(url), data)
        return ToolResult.success(data, truncated=result.truncated)
    data = dict(result.error and result.data or {})
    data["http_requests"] = 1
    code = result.error.code
    if code == "http_error":
        status = data.get("status")
        if isinstance(status, int) and status >= 500:
            code = "http_5xx"
        elif status == 429:
            code = "rate_limited"
    return ToolResult.fail(code, result.error.message, data)
