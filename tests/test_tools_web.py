import socket

import httpx
import pytest

import shared.tools.fs_web as fs_web
from shared.tools import limits, web_fetch

PUBLIC = ["93.184.216.34"]
HTML = (
    "<html><head><title>Guide</title><style>p{color:red}</style><script>var secret=1;</script></head>"
    "<body><h1>Setup</h1><p>Install the package.</p><noscript>enable js</noscript><p>Run the tests.</p></body></html>"
)


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(fs_web, "_resolve_host", lambda host: PUBLIC)
    monkeypatch.delenv("WEB_FETCH_ALLOW_PRIVATE", raising=False)


def fetch(handler, url="https://example.test/page"):
    return web_fetch(url, transport=httpx.MockTransport(handler))


def text_response(body, ctype="text/plain; charset=utf-8", status=200):
    return httpx.Response(status, headers={"content-type": ctype}, content=body)


def test_html_is_converted_to_text():
    r = fetch(lambda req: text_response(HTML.encode(), "text/html; charset=utf-8"))
    assert r.ok and not r.truncated
    assert r.data["status"] == 200 and r.data["title"] == "Guide"
    assert r.data["final_url"] == r.data["url"] == "https://example.test/page"
    assert "Install the package." in r.data["text"] and "Run the tests." in r.data["text"]
    assert "secret" not in r.data["text"] and "color:red" not in r.data["text"]


def test_charsets_and_missing_content_type():
    r = fetch(lambda req: text_response("caf\u00e9".encode("latin-1"), "text/plain; charset=iso-8859-1"))
    assert r.data["text"] == "caf\u00e9"
    r = fetch(lambda req: httpx.Response(200, content=b"plain body"))
    assert r.ok and r.data["text"] == "plain body" and r.data["content_type"] is None
    r = fetch(lambda req: text_response(b'{"a": 1}', "application/vnd.api+json"))
    assert r.ok and r.data["text"] == '{"a": 1}'


def test_redirect_is_followed_and_reported():
    def handler(req):
        if req.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return text_response(b"moved here")

    r = fetch(handler, "http://example.test/old")
    assert r.ok and r.data["final_url"] == "http://example.test/new" and r.data["redirects"] == 1
    assert r.data["url"] == "http://example.test/old"


def test_redirect_to_private_host_is_blocked_before_any_request(monkeypatch):
    monkeypatch.setattr(fs_web, "_resolve_host", lambda host: ["10.0.0.5"] if host == "internal.test" else PUBLIC)
    seen = []

    def handler(req):
        seen.append(req.url.host)
        return httpx.Response(302, headers={"location": "http://internal.test/admin"})

    r = fetch(handler, "https://public.test/start")
    assert r.error.code == "blocked_address" and seen == ["public.test"]


def test_too_many_redirects():
    seen = []

    def handler(req):
        seen.append(req.url.path)
        return httpx.Response(302, headers={"location": f"/r{len(seen)}"})

    r = fetch(handler)
    assert r.error.code == "too_many_redirects" and len(seen) == limits.MAX_REDIRECTS + 1


@pytest.mark.parametrize("status", [404, 500])
def test_http_errors_are_observations(status):
    r = fetch(lambda req: text_response(b"<html><body>Not here</body></html>", "text/html", status))
    assert not r.ok and r.error.code == "http_error"
    assert r.data["status"] == status and "Not here" in r.data["snippet"]


@pytest.mark.parametrize("exc,code", [
    (httpx.ReadTimeout, "timeout"),
    (httpx.ConnectTimeout, "timeout"),
    (httpx.ConnectError, "connection_error"),
    (httpx.RemoteProtocolError, "http_client_error"),
])
def test_transport_failures(exc, code):
    def handler(req):
        raise exc("failure", request=req)

    r = fetch(handler)
    assert not r.ok and r.error.code == code and r.data["url"] == "https://example.test/page"


def test_total_deadline(monkeypatch):
    monkeypatch.setattr(limits, "FETCH_TOTAL_TIMEOUT", 0)
    calls = []
    r = fetch(lambda req: calls.append(req) or text_response(b"x"))
    assert r.error.code == "timeout" and calls == []


def test_size_and_text_limits(monkeypatch):
    monkeypatch.setattr(limits, "MAX_FETCH_BYTES", 1000)
    r = fetch(lambda req: text_response(b"a" * 5000))
    assert r.truncated and r.data["bytes_read"] == 1000 and len(r.data["text"]) == 1000
    exact = fetch(lambda req: text_response(b"a" * 1000))
    assert not exact.truncated
    monkeypatch.setattr(limits, "MAX_OUTPUT_CHARS", 100)
    monkeypatch.setattr(limits, "MAX_FETCH_BYTES", 10_000)
    r = fetch(lambda req: text_response(b"b" * 500))
    assert r.truncated and len(r.data["text"]) == 100


@pytest.mark.parametrize("ctype", ["application/pdf", "image/png", "application/octet-stream"])
def test_unsupported_content_types(ctype):
    r = fetch(lambda req: text_response(b"%PDF-1.4", ctype))
    assert r.error.code == "unsupported_content_type"
    assert r.data["status"] == 200 and r.data["content_type"] == ctype


@pytest.mark.parametrize("url", [
    "", "   ", 123, None, "ftp://example.test/x", "file:///etc/passwd", "javascript:alert(1)", "http://",
    "http://user:pw@example.test/", "http://exa mple.test/", "http://example.test:99999/", "https://" + "a" * 3000,
])
def test_invalid_urls(url):
    calls = []
    r = fetch(lambda req: calls.append(req) or text_response(b"x"), url)
    assert not r.ok and r.error.code == "invalid_argument" and calls == []


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:9200/", "http://[::1]/", "http://169.254.169.254/latest/meta-data",
    "http://10.32.2.11:35000/v1/models", "http://192.168.1.1/", "http://0.0.0.0/",
])
def test_private_addresses_are_blocked(url):
    calls = []
    r = fetch(lambda req: calls.append(req) or text_response(b"x"), url)
    assert r.error.code == "blocked_address" and calls == []


def test_hostnames_resolving_to_private_addresses_are_blocked(monkeypatch):
    monkeypatch.setattr(fs_web, "_resolve_host", lambda host: ["127.0.0.1"])
    assert fetch(lambda req: text_response(b"x"), "http://localhost:9200/").error.code == "blocked_address"


def test_private_addresses_can_be_enabled_for_local_fixtures(monkeypatch):
    monkeypatch.setenv("WEB_FETCH_ALLOW_PRIVATE", "1")
    r = fetch(lambda req: text_response(b"fixture"), "http://127.0.0.1:8080/x")
    assert r.ok and r.data["text"] == "fixture"


def test_dns_failure(monkeypatch):
    def fail(host):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(fs_web, "_resolve_host", fail)
    assert fetch(lambda req: text_response(b"x")).error.code == "dns_error"


def test_request_headers():
    captured = {}

    def handler(req):
        captured.update(req.headers)
        return text_response(b"ok")

    assert fetch(handler).ok
    assert captured["user-agent"].startswith("itmo-agent-labs/")
    assert "cookie" not in captured and "authorization" not in captured
