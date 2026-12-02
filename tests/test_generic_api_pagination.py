from __future__ import annotations

import json

import pytest

from webscout.crawler import Crawler, _next_generic_api_url
from webscout.models import CrawlConfig, ExtractionPlan
from webscout.safety import UnsafeURLError


class FakeResponse:
    def __init__(self, body: bytes, content_type: str = "application/json", status_code: int = 200):
        self.content = body
        self.headers = {"content-type": content_type}
        self.status_code = status_code
        self.is_redirect = False
        self.text = body.decode("utf-8", errors="replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError(f"Unexpected HTTP status: {self.status_code}")


class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return FakeResponse(b"", "text/plain", 404)
        return self.responses[url]


def test_generic_api_pagination_follows_explicit_same_origin_next_link(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    first = "https://example.org/api/records?page=1"
    second = "https://example.org/api/records?page=2"
    client = FakeClient({
        first: FakeResponse(json.dumps({
            "meta": {"page": 1, "pages": 2, "next": "/api/records?page=2"},
            "results": [{"name": "First"}],
        }).encode()),
        second: FakeResponse(json.dumps({
            "meta": {"page": 2, "pages": 2, "next": None},
            "results": [{"name": "Second"}],
        }).encode()),
    })
    crawler = Crawler(
        CrawlConfig(max_pages=2, max_depth=0, delay_seconds=0.5, obey_robots=True),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run([first], ExtractionPlan())

    assert [record["json_data"]["results"][0]["name"] for record in records] == ["First", "Second"]
    assert first in client.calls
    assert second in client.calls
    assert any("Generic JSON API pagination" in line for line in crawler.logs)


def test_generic_api_pagination_rejects_cross_origin_next_link():
    record = {
        "document_type": "json",
        "source_url": "https://example.org/api/records?page=1",
        "json_data": {"meta": {"page": 1, "pages": 2, "next": "https://other.example/api?page=2"}},
    }
    with pytest.raises(UnsafeURLError, match="same origin"):
        _next_generic_api_url(record)


def test_generic_api_pagination_ignores_non_url_cursor_values():
    record = {
        "document_type": "json",
        "source_url": "https://example.org/api/records",
        "json_data": {"meta": {"has_more": True, "next": "cursor-abc123"}},
    }
    assert _next_generic_api_url(record) is None
