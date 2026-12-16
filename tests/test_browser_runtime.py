from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from webscout.browser import render_javascript_page


class _JavaScriptPageHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"""<!doctype html>
<html><head><title>Browser fixture</title></head>
<body><main id="target">Waiting</main>
<script>document.getElementById('target').textContent = 'Rendered by JavaScript';</script>
</body></html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def test_playwright_renders_javascript_from_a_local_fixture(monkeypatch):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        if not __import__("pathlib").Path(playwright.chromium.executable_path).is_file():
            pytest.skip("Chromium is not installed in this test environment.")

    server = ThreadingHTTPServer(("127.0.0.1", 0), _JavaScriptPageHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"

    # This test uses a loopback-only fixture and explicitly opts in for the test process.
    # Production deployments must not set this flag without verified network egress isolation.
    monkeypatch.setenv("WEBSCOUT_BROWSER_EGRESS_ISOLATED", "1")
    monkeypatch.setattr("webscout.browser.validate_public_url", lambda value: value)
    try:
        result = render_javascript_page(
            url,
            timeout_seconds=10,
            max_html_bytes=100_000,
            allowed_hosts={"127.0.0.1"},
            robots_allowed=lambda _url: True,
            max_requests=10,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert result["status_code"] == 200
    assert "Rendered by JavaScript" in result["html"]
    assert result["request_count"] == 1
    assert result["response_bytes"] > 0
