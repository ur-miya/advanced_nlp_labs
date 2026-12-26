from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from shared.harness.state import TaskState, UrlItem, UrlStatus

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid")


def normalize_url(url: str) -> str:
    """Key used to recognize the same page: lower-case host, no default port, fragment or tracking parameters."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    default = {"http": 80, "https": 443}.get(parts.scheme.lower())
    netloc = host + (f":{port}" if port and port != default else "")
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                             if not k.lower().startswith(TRACKING_PREFIXES)))
    return urlunsplit((parts.scheme.lower(), netloc, path, query, ""))


def _replace(state: TaskState, url: str, make) -> TaskState:
    key = normalize_url(url)
    items, found = [], False
    for item in state.url_queue:
        if normalize_url(item.url) == key:
            item, found = make(item), True
        items.append(item)
    if not found:
        items.append(make(UrlItem(url=url.strip())))
    return state.model_copy(update={"url_queue": items})


def enqueue(state: TaskState, url: str, reason: str) -> tuple[TaskState, bool]:
    """Add a URL as pending with the reason it was selected; returns False for a page already queued."""
    key = normalize_url(url)
    if any(normalize_url(i.url) == key for i in state.url_queue):
        return state, False
    item = UrlItem(url=url.strip(), reason=reason)
    return state.model_copy(update={"url_queue": [*state.url_queue, item]}), True


def mark_running(state: TaskState, url: str) -> TaskState:
    return _replace(state, url, lambda i: i.model_copy(update={"status": UrlStatus.RUNNING, "attempts": i.attempts + 1}))


def mark_done(state: TaskState, url: str, note: str = "") -> TaskState:
    return _replace(state, url, lambda i: i.model_copy(
        update={"status": UrlStatus.DONE, "error": "", "reason": f"{i.reason}; {note}" if note and i.reason else (note or i.reason)}))


def mark_error(state: TaskState, url: str, error: str) -> TaskState:
    return _replace(state, url, lambda i: i.model_copy(update={"status": UrlStatus.ERROR, "error": error[:200]}))


def add_query(state: TaskState, query: str) -> TaskState:
    if query in state.queries:
        return state
    return state.model_copy(update={"queries": [*state.queries, query]})


def counts(state: TaskState) -> dict[str, int]:
    result = {s.value: 0 for s in UrlStatus}
    for item in state.url_queue:
        result[item.status.value] += 1
    return result


def next_pending(state: TaskState, limit: int = 5) -> list[UrlItem]:
    return [i for i in state.url_queue if i.status == UrlStatus.PENDING][:limit]
