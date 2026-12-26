from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PAGES = 50
TOPIC = "retrieval augmented generation"
SPECIAL_PATHS = ["/redirect", "/redirect-loop", "/missing", "/flaky", "/slow", "/binary", "/same-as-3", "/big"]


def page_html(n: int) -> str:
    paragraphs = "".join(f"<p>Fixture page {n}, paragraph {i}: notes on {TOPIC} for experiment {n}.{i}.</p>"
                         for i in range(1, 6))
    return (f"<html><head><title>Fixture page {n}</title></head><body><h1>Fixture page {n}</h1>{paragraphs}"
            f"<p>Fixture fact {n}: the code of page {n} is FX-{n:03d}.</p><script>var ignored = 1;</script></body></html>")


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, ctype: str = "text/html; charset=utf-8", headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        try:
            self._route()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _route(self) -> None:
        path = urlsplit(self.path).path
        server = self.server
        with server.lock:
            server.hits[path] = server.hits.get(path, 0) + 1
            count = server.hits[path]
        base = server.base_url
        if path == "/search":
            urls = [f"{base}/page/{i}" for i in range(1, 6)] + [f"{base}{p}" for p in SPECIAL_PATHS]
            urls += [f"{base}/page/{i}" for i in range(6, PAGES + 1)]
            urls += [f"{base}/page/3?utm_source=x", f"{base}/page/3/", f"{base}/page/5"]
            results = [{"title": f"Result {i}", "url": u, "content": f"snippet {i}", "engine": "fixture"}
                       for i, u in enumerate(urls, 1)]
            self._send(200, json.dumps({"results": results, "unresponsive_engines": []}).encode(), "application/json")
        elif path.startswith("/page/") and path[6:].isdigit() and 1 <= int(path[6:]) <= PAGES:
            self._send(200, page_html(int(path[6:])).encode())
        elif path == "/same-as-3":
            self._send(200, page_html(3).encode())
        elif path == "/redirect":
            self._send(302, b"", headers={"Location": "/page/1"})
        elif path == "/redirect-loop":
            self._send(302, b"", headers={"Location": "/redirect-loop"})
        elif path == "/missing":
            self._send(404, b"not found", "text/plain")
        elif path == "/flaky":
            self._send(503, b"try later", "text/plain") if count <= 2 else self._send(200, page_html(99).encode())
        elif path == "/slow":
            time.sleep(2.0)
            self._send(200, page_html(98).encode())
        elif path == "/binary":
            self._send(200, b"%PDF-1.4 binary", "application/pdf")
        elif path == "/big":
            total = 3_000_000
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(total))
            self.end_headers()
            chunk = b"x" * 65536
            sent = 0
            while sent < total:
                piece = chunk[: min(len(chunk), total - sent)]
                self.wfile.write(piece)
                sent += len(piece)
        else:
            self._send(404, b"not found", "text/plain")


class FixtureServer:
    def __enter__(self) -> "FixtureServer":
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        host, port = self.httpd.server_address
        self.base_url = f"http://{host}:{port}"
        self.httpd.base_url = self.base_url
        self.httpd.lock = threading.Lock()
        self.httpd.hits = {}
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def hits(self) -> dict[str, int]:
        return dict(self.httpd.hits)
