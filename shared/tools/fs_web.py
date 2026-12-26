from __future__ import annotations

import ipaddress
import os
import socket
import time
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from shared.results import ToolResult
from shared.tools import limits
from shared.tools.common import ToolArgumentError, ToolFailure, clip, tool_guard

USER_AGENT = "itmo-agent-labs/1.0 (student project; read-only fetcher)"
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
TEXT_TYPES = {"application/xhtml+xml", "application/json", "application/xml"}


def _resolve_host(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def _is_public_ip(value: str) -> bool:
    addr = ipaddress.ip_address(value.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global


def _check_host(host: str) -> None:
    if os.getenv("WEB_FETCH_ALLOW_PRIVATE") == "1":
        return
    try:
        ips = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            ips = _resolve_host(host)
        except socket.gaierror:
            raise ToolFailure("dns_error", f"cannot resolve host: {host!r}")
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise ToolFailure("blocked_address", f"requests to private or local addresses are not allowed: {host!r}")


def _validate_url(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ToolArgumentError("url must be a non-empty string")
    url = raw.strip()
    if len(url) > 2048 or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise ToolArgumentError("url is too long or contains whitespace or control characters")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        raise ToolArgumentError("url is malformed")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ToolArgumentError("url must start with http:// or https:// and include a host")
    if parts.username or parts.password:
        raise ToolArgumentError("credentials inside the url are not allowed")
    return url


def _is_text_type(ctype: str) -> bool:
    return ctype.startswith("text/") or ctype in TEXT_TYPES or ctype.endswith(("+json", "+xml"))


def _looks_like_html(ctype: str, text: str) -> bool:
    if "html" in ctype:
        return True
    return not ctype and text.lstrip()[:200].lower().startswith(("<!doctype html", "<html"))


def _html_to_text(html: str) -> tuple[str | None, str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else None
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return title or None, "\n".join(line for line in lines if line)


def _read_body(response: httpx.Response, byte_limit: int, deadline: float) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    size = 0
    for chunk in response.iter_bytes():
        if time.monotonic() >= deadline:
            raise ToolFailure("timeout", "total time limit exceeded while reading the response")
        room = byte_limit - size
        if len(chunk) > room:
            chunks.append(chunk[:room])
            return b"".join(chunks), True
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks), False


def _build_result(start_url: str, final_url: str, redirects: int, response: httpx.Response, deadline: float) -> ToolResult:
    status = response.status_code
    ctype = response.headers.get("content-type", "").split(";")[0].strip().lower()
    ok_status = 200 <= status < 300
    if ok_status and ctype and not _is_text_type(ctype):
        raise ToolFailure(
            "unsupported_content_type",
            f"content type {ctype!r} is not text",
            {"url": start_url, "final_url": final_url, "status": status, "content_type": ctype},
        )

    byte_limit = limits.MAX_FETCH_BYTES if ok_status else limits.FETCH_ERROR_BODY_BYTES
    body, cut = _read_body(response, byte_limit, deadline)
    try:
        raw = body.decode(response.charset_encoding or "utf-8", errors="replace")
    except LookupError:
        raw = body.decode("utf-8", errors="replace")

    title = None
    if _looks_like_html(ctype, raw):
        title, text = _html_to_text(raw)
    else:
        text = raw.replace("\r\n", "\n")

    if not ok_status:
        snippet, _ = clip(text, limits.FETCH_ERROR_SNIPPET_CHARS)
        raise ToolFailure(
            "http_error",
            f"HTTP {status} for {final_url!r}",
            {"url": start_url, "final_url": final_url, "status": status, "content_type": ctype, "snippet": snippet},
        )

    text, text_cut = clip(text, limits.MAX_OUTPUT_CHARS)
    data = {
        "url": start_url,
        "final_url": final_url,
        "status": status,
        "content_type": ctype or None,
        "title": title,
        "redirects": redirects,
        "bytes_read": len(body),
        "text": text,
    }
    return ToolResult.success(data, truncated=cut or text_cut)


@tool_guard
def web_fetch(url: Any, *, transport: httpx.BaseTransport | None = None) -> ToolResult:
    """Fetch a known http(s) URL and return its text (HTML is converted to plain text)."""
    start_url = _validate_url(url)
    deadline = time.monotonic() + limits.FETCH_TOTAL_TIMEOUT
    timeout = httpx.Timeout(
        connect=limits.FETCH_CONNECT_TIMEOUT, read=limits.FETCH_READ_TIMEOUT, write=10.0, pool=10.0
    )
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,text/plain;q=0.9,application/json;q=0.8,*/*;q=0.1",
    }
    current = start_url
    redirects = 0
    try:
        with httpx.Client(
            transport=transport, timeout=timeout, headers=headers, follow_redirects=False, trust_env=False
        ) as client:
            while True:
                if time.monotonic() >= deadline:
                    raise ToolFailure("timeout", f"total time limit exceeded: {start_url!r}", {"url": start_url})
                _check_host(urlsplit(current).hostname or "")
                with client.stream("GET", current) as response:
                    location = response.headers.get("location")
                    if response.status_code in REDIRECT_STATUSES and location:
                        redirects += 1
                        if redirects > limits.MAX_REDIRECTS:
                            raise ToolFailure(
                                "too_many_redirects",
                                f"more than {limits.MAX_REDIRECTS} redirects: {start_url!r}",
                                {"url": start_url},
                            )
                        try:
                            current = _validate_url(urljoin(current, location))
                        except ToolArgumentError:
                            raise ToolFailure(
                                "invalid_redirect", "redirect target is not a valid http(s) URL", {"url": start_url}
                            )
                        continue
                    return _build_result(start_url, current, redirects, response, deadline)
    except ToolFailure:
        raise
    except httpx.TimeoutException:
        raise ToolFailure("timeout", f"request timed out: {start_url!r}", {"url": start_url})
    except httpx.ConnectError:
        raise ToolFailure("connection_error", f"cannot connect to {start_url!r}", {"url": start_url})
    except httpx.HTTPError as exc:
        raise ToolFailure("http_client_error", f"request failed: {type(exc).__name__}", {"url": start_url})
