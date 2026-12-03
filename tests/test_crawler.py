from collections import deque

import pytest
from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan



def test_crawler_accepts_ten_starting_urls(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=FakeClient(), sleep=lambda _: None)
    urls = [f"https://example{i}.com/" for i in range(10)]

    records = crawler.run(urls, ExtractionPlan(fields=["title"]))

    assert len(records) == 1


@pytest.mark.parametrize(
    "urls, message",
    [
        ([], "at least one starting URL"),
        ([f"https://example{i}.com/" for i in range(11)], "no more than 10 starting URLs"),
    ],
)
def test_crawler_rejects_starting_url_counts_outside_release_limit(urls, message):
    class NoRequestClient:
        def get(self, *args, **kwargs):
            raise AssertionError("Validation must happen before any network request.")

    crawler = Crawler(
        CrawlConfig(max_pages=10, max_depth=0),
        client=NoRequestClient(),
        sleep=lambda _: None,
    )

    with pytest.raises(ValueError, match=message):
        crawler.run(urls, ExtractionPlan())


def test_crawler_ignores_blank_start_url_lines_when_counting(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=FakeClient(), sleep=lambda _: None)

    records = crawler.run(["  ", "", "https://example.com/"], ExtractionPlan(fields=["title"]))

    assert len(records) == 1



class FakeResponse:
    status_code = 200
    headers = {"content-type": "text/html; charset=utf-8"}
    content = b'<html><head><title>Example</title></head><body><h1>Hi</h1></body></html>'
    text = content.decode()
    is_redirect = False
    def raise_for_status(self): pass


class FakeClient:
    def get(self, url, **kwargs):
        if url.endswith("robots.txt"):
            class Robots:
                status_code = 404
                text = ""
            return Robots()
        return FakeResponse()


def test_crawler_collects_seed_page_without_real_network(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value if value.endswith("/") else value + "/")
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=FakeClient(), sleep=lambda _: None)
    records = crawler.run(["https://example.com"], ExtractionPlan(fields=["title", "headings"]))
    assert len(records) == 1
    assert records[0]["title"] == "Example"
    assert records[0]["source_url"] == "https://example.com/"


class ForbiddenResponse:
    status_code = 403
    headers = {"content-type": "text/html"}
    content = b"Forbidden"
    text = "Forbidden"
    is_redirect = False

    def raise_for_status(self):
        raise AssertionError("403 should be handled as a crawl diagnostic")


class ForbiddenClient:
    def get(self, url, **kwargs):
        if url.endswith("robots.txt"):
            class Robots:
                status_code = 404
                text = ""
            return Robots()
        return ForbiddenResponse()


def test_crawler_reports_forbidden_target_without_crashing(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value if value.endswith("/") else value + "/")
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=ForbiddenClient(), sleep=lambda _: None)
    records = crawler.run(["https://blocked.example"], ExtractionPlan(fields=["title"]))
    assert records == []
    assert any("HTTP 403" in entry and "will not attempt to bypass" in entry for entry in crawler.logs)

def test_crawler_collects_pdf_response_with_page_provenance(monkeypatch):
    import webscout.crawler as crawler_module

    class PdfResponse:
        status_code = 200
        headers = {"content-type": "application/pdf"}
        content = b"%PDF-fixture"
        is_redirect = False

        def raise_for_status(self):
            pass

    class PdfClient:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            return PdfResponse()

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(
        crawler_module,
        "extract_pdf_document",
        lambda content, url, **kwargs: {
            "source_url": url,
            "document_type": "pdf",
            "title": "Test PDF",
            "page_count": 1,
            "statistical_observations": [],
        },
    )
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=PdfClient(), sleep=lambda _: None)
    records = crawler.run(["https://example.com/report.pdf"], ExtractionPlan())
    assert len(records) == 1
    assert records[0]["document_type"] == "pdf"
    assert records[0]["source_url"] == "https://example.com/report.pdf"
    assert any("Collected https://example.com/report.pdf (pdf)" in entry for entry in crawler.logs)


def test_crawler_reports_http_406_without_retrying_or_bypassing(monkeypatch):
    import webscout.crawler as crawler_module

    class NotAcceptableResponse:
        status_code = 406
        headers = {"content-type": "text/html"}
        content = b"Not Acceptable"
        is_redirect = False

        def raise_for_status(self):
            raise AssertionError("406 should be handled as a diagnostic")

    class NotAcceptableClient:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            return NotAcceptableResponse()

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=NotAcceptableClient(), sleep=lambda _: None)
    records = crawler.run(["https://example.com/report.pdf"], ExtractionPlan())
    assert records == []
    assert any("HTTP 406 Not Acceptable" in entry and "will not retry with evasion" in entry for entry in crawler.logs)


def test_rss_resource_advertised_as_sitemap_is_handled_as_feed(monkeypatch):
    import webscout.crawler as crawler_module

    class HtmlResponse:
        status_code = 200
        headers = {"content-type": "text/html"}
        content = b"<html><head><title>GDP</title></head><body>GDP data</body></html>"
        text = content.decode()
        is_redirect = False
        def raise_for_status(self): pass

    class FeedResponse:
        status_code = 200
        headers = {"content-type": "application/rss+xml"}
        content = b"<rss version='2.0'><channel><title>Updates</title><item><title>GDP data</title><link>https://example.com/gdp-report</link></item></channel></rss>"
        text = content.decode()
        is_redirect = False
        def raise_for_status(self): pass

    class Client:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 200
                    text = "Sitemap: https://example.com/sitemap.rss"
                return Robots()
            if url.endswith("sitemap.rss"):
                return FeedResponse()
            return HtmlResponse()

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    crawler = Crawler(CrawlConfig(max_pages=2, max_depth=1, discovery_mode="broad"), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.com/"], ExtractionPlan(goal_terms=["gdp"]))
    assert any("Recognized RSS/Atom feed advertised as a sitemap" in log for log in crawler.logs)
    assert any(record.get("source_url") == "https://example.com/gdp-report" for record in records)


def test_seed_only_mode_does_not_expand_sitemaps_or_links(monkeypatch):
    import webscout.crawler as crawler_module

    class LinkedResponse(FakeResponse):
        content = b'<html><head><title>GDP</title></head><body><a href="/gdp-report">GDP report</a><a href="/cpi-report">CPI</a></body></html>'
        text = content.decode()

    class Client:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            return LinkedResponse()

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value if value.endswith("/") else value + "/")
    crawler = Crawler(CrawlConfig(max_pages=10, max_depth=3, discovery_mode="seed_only"), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.com/"], ExtractionPlan(goal_terms=["gdp"]))
    assert len(records) == 1
    assert records[0]["source_url"] == "https://example.com/"

def test_rendered_dom_is_used_for_followup_link_discovery(monkeypatch):
    import webscout.crawler as crawler_module

    seed_html = '<html><head><title>Seed</title></head><body><h1>Seed</h1></body></html>'
    rendered_html = '<html><head><title>Rendered</title></head><body><h1>Rendered</h1><a href="/rendered-item">Rendered item</a></body></html>'

    class Response:
        status_code = 200
        headers = {"content-type": "text/html"}
        content = seed_html.encode()
        text = seed_html
        is_redirect = False
        def raise_for_status(self): pass

    class Robots:
        status_code = 404
        text = ""

    class Client:
        def get(self, url, **kwargs):
            return Robots() if url.endswith("robots.txt") else Response()

    def fake_render(url, **kwargs):
        return {"url": url, "html": rendered_html, "content_type": "text/html",
                "status_code": 200, "request_count": 1, "blocked_request_count": 0,
                "response_bytes": len(rendered_html)}

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr("webscout.browser.render_javascript_page", fake_render)
    crawler = Crawler(CrawlConfig(max_pages=2, max_depth=1, discovery_mode="broad"),
                      client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.com/"], ExtractionPlan(fields=["title"]),
                          render_javascript=True)
    assert len(records) == 2
    assert any(r.get("source_url") == "https://example.com/rendered-item" for r in records)


class RobotsStatusClient:
    def __init__(self, robots_status):
        self.robots_status = robots_status
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("robots.txt"):
            class Robots:
                def __init__(self, status):
                    self.status_code = status
                    self.text = ""
            return Robots(self.robots_status)
        return FakeResponse()


@pytest.mark.parametrize("status_code", [400, 401, 403, 405, 429, 451, 500, 502, 503])
def test_unavailable_or_ambiguous_robots_response_fails_closed(monkeypatch, status_code):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(
        crawler_module,
        "validate_public_url",
        lambda value: value if value.endswith("/") else value + "/",
    )
    client = RobotsStatusClient(status_code)
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run(
        ["https://example.com/"],
        ExtractionPlan(fields=["title"]),
    )

    assert records == []
    assert client.calls == ["https://example.com/robots.txt"]
    assert any(
        f"HTTP {status_code}" in entry and "paused" in entry
        for entry in crawler.logs
    )


@pytest.mark.parametrize("status_code", [404, 410])
def test_missing_robots_resource_allows_separate_target_check(monkeypatch, status_code):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(
        crawler_module,
        "validate_public_url",
        lambda value: value if value.endswith("/") else value + "/",
    )
    client = RobotsStatusClient(status_code)
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run(
        ["https://example.com/"],
        ExtractionPlan(fields=["title"]),
    )

    assert len(records) == 1
    assert client.calls == ["https://example.com/robots.txt", "https://example.com/"]



def test_crawler_follows_world_bank_api_pagination_within_page_limit(monkeypatch):
    import json
    import webscout.crawler as crawler_module

    def wb_row(year, value):
        return {
            "indicator": {"id": "NY.GDP.MKTP.CD", "value": "GDP (current US$)"},
            "country": {"id": "SOM", "value": "Somalia"},
            "countryiso3code": "SOM",
            "date": str(year),
            "value": value,
            "unit": "",
            "obs_status": "",
            "decimal": 0,
        }

    payloads = {
        1: [{"page": 1, "pages": 2, "per_page": 1, "total": 2}, [wb_row(2024, 100)]],
        2: [{"page": 2, "pages": 2, "per_page": 1, "total": 2}, [wb_row(2023, 90)]],
    }

    class Response:
        status_code = 200
        headers = {"content-type": "application/json", "etag": "fixture-etag", "last-modified": "Tue, 01 Dec 2026 12:00:00 GMT"}
        is_redirect = False

        def __init__(self, payload):
            self.content = json.dumps(payload).encode()
            self.text = self.content.decode()

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self):
            self.urls = []

        def get(self, url, **kwargs):
            self.urls.append(url)
            if url.endswith("/robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            from urllib.parse import parse_qs, urlsplit
            page = int(parse_qs(urlsplit(url).query).get("page", ["1"])[0])
            return Response(payloads[page])

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    client = Client()
    crawler = Crawler(
        CrawlConfig(max_pages=2, max_depth=0, delay_seconds=0.5, discovery_mode="seed_only"),
        client=client,
        sleep=lambda _: None,
    )
    records = crawler.run(
        ["https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.MKTP.CD?format=json"],
        ExtractionPlan(),
    )

    api_records = [record for record in records if record.get("document_type") == "json"]
    assert len(api_records) == 2
    assert any("page=2" in url for url in client.urls)
    assert [record["json_data"][1][0]["date"] for record in api_records] == ["2024", "2023"]
    assert all(record["provenance"]["http_status"] == 200 for record in api_records)
    assert all(record["provenance"]["etag"] == "fixture-etag" for record in api_records)
    assert any("World Bank API pagination: queued explicit next URL" in item for item in crawler.logs)


def test_crawler_reports_pagination_when_maximum_pages_prevents_next_request(monkeypatch):
    import json
    import webscout.crawler as crawler_module

    payload = [
        {"page": 1, "pages": 2, "per_page": 1, "total": 2},
        [{
            "indicator": {"id": "NY.GDP.MKTP.CD", "value": "GDP"},
            "country": {"id": "SOM", "value": "Somalia"},
            "countryiso3code": "SOM", "date": "2024", "value": 1,
            "unit": "", "obs_status": "", "decimal": 0,
        }],
    ]

    class Response:
        status_code = 200
        headers = {"content-type": "application/json"}
        content = json.dumps(payload).encode()
        text = content.decode()
        is_redirect = False
        def raise_for_status(self): pass

    class Client:
        def __init__(self):
            self.target_calls = 0
        def get(self, url, **kwargs):
            if url.endswith("/robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            self.target_calls += 1
            return Response()

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    client = Client()
    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=client, sleep=lambda _: None)
    crawler.run(
        ["https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.MKTP.CD?format=json"],
        ExtractionPlan(),
    )
    assert client.target_calls == 1
    assert any("collection page limit (1) has been reached" in item for item in crawler.logs)



@pytest.mark.parametrize("headers", [{}, {"content-length": "1"}])
def test_streaming_response_stops_at_byte_limit_even_without_or_with_misleading_length(headers):
    import httpx
    from contextlib import contextmanager

    class StreamResponse:
        status_code = 200
        request = httpx.Request("GET", "https://example.com/data")
        def __init__(self):
            self.headers = headers
            self.closed = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def iter_bytes(self):
            yield b"12345"
            yield b"67890"
            yield b"must-not-be-read"

    stream_response = StreamResponse()

    class Client:
        def stream(self, *args, **kwargs):
            return stream_response

    crawler = Crawler(CrawlConfig(max_pages=1), client=Client(), sleep=lambda _: None)
    response = crawler._bounded_get("https://example.com/data", timeout=5, max_bytes=8)

    assert response.content == b"12345678"
    assert response.extensions["webscout_oversized"] is True
    assert response.extensions["webscout_bytes_read"] == 10
    assert stream_response.closed is True


def test_streaming_response_with_unknown_length_is_buffered_when_within_limit():
    import httpx

    class StreamResponse:
        status_code = 200
        headers = {}
        request = httpx.Request("GET", "https://example.com/data")
        closed = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def iter_bytes(self):
            yield b"small "
            yield b"payload"

    streamed = StreamResponse()

    class Client:
        def stream(self, *args, **kwargs):
            return streamed

    crawler = Crawler(CrawlConfig(max_pages=1), client=Client(), sleep=lambda _: None)
    response = crawler._bounded_get("https://example.com/data", timeout=5, max_bytes=20)
    assert response.content == b"small payload"
    assert response.extensions["webscout_oversized"] is False
    assert streamed.closed is True


def test_streaming_response_closes_when_iteration_raises():
    import httpx

    class StreamResponse:
        status_code = 200
        headers = {}
        request = httpx.Request("GET", "https://example.com/data")
        closed = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def iter_bytes(self):
            yield b"partial"
            raise RuntimeError("stream interrupted")

    streamed = StreamResponse()

    class Client:
        def stream(self, *args, **kwargs):
            return streamed

    crawler = Crawler(CrawlConfig(max_pages=1), client=Client(), sleep=lambda _: None)
    with pytest.raises(RuntimeError, match="stream interrupted"):
        crawler._bounded_get("https://example.com/data", timeout=5, max_bytes=20)
    assert streamed.closed is True



def test_crawler_skips_oversized_stream_before_document_parser(monkeypatch):
    import httpx
    import webscout.crawler as crawler_module

    class StreamResponse:
        def __init__(self, url):
            self.status_code = 404 if url.endswith("/robots.txt") else 200
            self.headers = {"content-type": "text/html"}
            self.request = httpx.Request("GET", url)
            self.closed = False
            self.url = url
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def iter_bytes(self):
            yield b"x" * (10_001 if self.status_code == 200 else 0)

    class Client:
        def __init__(self):
            self.responses = []
        def stream(self, method, url, **kwargs):
            response = StreamResponse(url)
            self.responses.append(response)
            return response

    def parser_must_not_run(*args, **kwargs):
        raise AssertionError("Oversized body reached document parser")

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(crawler_module, "extract_response", parser_must_not_run)
    client = Client()
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0, max_response_bytes=10_000),
        client=client,
        sleep=lambda _: None,
    )
    records = crawler.run(["https://example.com/large"], ExtractionPlan())
    assert records == []
    assert all(response.closed for response in client.responses)
    assert any("Skipped oversized response after reading more than 10000 bytes" in item for item in crawler.logs)



def test_streamed_decoded_response_removes_wire_encoding_headers():
    import httpx

    class StreamResponse:
        status_code = 200
        headers = {"content-encoding": "gzip", "content-length": "999"}
        request = httpx.Request("GET", "https://example.com/robots.txt")
        closed = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.closed = True
        def iter_bytes(self):
            # httpx iter_bytes yields already-decoded body bytes.
            yield b"User-agent: *\nAllow: /"

    streamed = StreamResponse()

    class Client:
        def stream(self, *args, **kwargs):
            return streamed

    crawler = Crawler(CrawlConfig(max_pages=1), client=Client(), sleep=lambda _: None)
    response = crawler._bounded_get("https://example.com/robots.txt", timeout=5, max_bytes=100)
    assert response.text == "User-agent: *\nAllow: /"
    assert "content-encoding" not in response.headers
    assert response.headers.get("content-length") == str(len(response.content))
    assert streamed.closed is True

def test_crawler_sitemap_priority_respects_explicit_research_year_window():
    from webscout.crawler import _prioritize_sitemap_candidates

    urls = [
        "https://example.org/2018/05/old/",
        "https://example.org/archive/undated/",
        "https://example.org/2023/02/relevant/",
        "https://example.org/2020/11/relevant/",
    ]
    plan = ExtractionPlan(
        goal="Historical vacancy advertisements in Somalia, 2020-2025",
        fields=["title", "text"],
        goal_terms=["vacancy"],
    )
    ordered = _prioritize_sitemap_candidates(urls, plan, "broad")
    assert ordered == [urls[2], urls[3], urls[1], urls[0]]



def test_relevant_crawl_follows_opaque_pdf_document_link(monkeypatch):
    import webscout.crawler as crawler_module

    page_url = "https://mof.example/publications/budget-guidance"
    pdf_url = "https://mof.example/storage/184/8f2d7c91.pdf"
    html = (
        '<html><head><title>Budget archive</title></head><body>'
        '<h1>Budget Guidance</h1>'
        '<a href="/storage/184/8f2d7c91.pdf">Citizens Budget 2027</a>'
        '</body></html>'
    )

    class Response:
        status_code = 200
        is_redirect = False

        def __init__(self, content, content_type):
            self.content = content
            self.text = content.decode("utf-8", errors="replace")
            self.headers = {"content-type": content_type}

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self):
            self.requested = []

        def get(self, url, **kwargs):
            self.requested.append(url)
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            if url == page_url:
                return Response(html.encode(), "text/html")
            if url == pdf_url:
                return Response(b"%PDF-fixture", "application/pdf")
            raise AssertionError(f"Unexpected URL requested: {url}")

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(
        crawler_module,
        "extract_pdf_document",
        lambda content, url, **kwargs: {
            "source_url": url,
            "document_type": "pdf",
            "title": "Citizens Budget 2027",
            "page_count": 1,
            "statistical_observations": [],
        },
    )
    client = Client()
    crawler = Crawler(
        CrawlConfig(max_pages=2, max_depth=1, discovery_mode="relevant"),
        client=client,
        sleep=lambda _: None,
    )
    records = crawler.run(
        [page_url],
        ExtractionPlan(
            goal="collect Somalia government budget from 2015 to 2027",
            fields=["title", "description", "headings", "text"],
            goal_terms=["government", "budget"],
        ),
    )

    assert pdf_url in client.requested
    assert any(record.get("source_url") == pdf_url and record.get("document_type") == "pdf" for record in records)



def test_relevant_discovered_documents_jump_ahead_of_sitemap_backlog(monkeypatch):
    import webscout.crawler as crawler_module

    root = "https://mof.example/"
    archive = "https://mof.example/publications/annual-budget"
    pdf = "https://mof.example/storage/opaque/2027.pdf"
    sitemap = (
        b"<urlset>"
        b"<url><loc>https://mof.example/publications/annual-budget</loc></url>"
        b"<url><loc>https://mof.example/publications/budget-guidance</loc></url>"
        b"<url><loc>https://mof.example/publications/budget-execution</loc></url>"
        b"<url><loc>https://mof.example/publications/budget-reviews</loc></url>"
        b"</urlset>"
    )
    archive_html = (
        '<html><head><title>Annual Budget</title></head><body>'
        '<h1>Annual Budget</h1><a href="/storage/opaque/2027.pdf">Approved Budget 2027</a>'
        '</body></html>'
    )

    class Response:
        is_redirect = False
        def __init__(self, body, content_type="text/html", status=200):
            self.content = body if isinstance(body, bytes) else body.encode()
            self.text = self.content.decode("utf-8", errors="replace")
            self.headers = {"content-type": content_type}
            self.status_code = status
        def raise_for_status(self):
            pass

    class Client:
        def __init__(self):
            self.requested = []
        def get(self, url, **kwargs):
            self.requested.append(url)
            if url.endswith("/robots.txt"):
                return Response("User-agent: *\nAllow: /\nSitemap: https://mof.example/sitemap.xml")
            if url.endswith("/sitemap.xml"):
                return Response(sitemap, "application/xml")
            if url == root:
                return Response("<html><head><title>MoF</title></head><body>Home</body></html>")
            if url == archive:
                return Response(archive_html)
            if url == pdf:
                return Response(b"%PDF-fixture", "application/pdf")
            if url.endswith("/publications/budget-guidance") or url.endswith("/publications/budget-execution") or url.endswith("/publications/budget-reviews"):
                return Response("<html><title>Budget archive</title><body>Budget</body></html>")
            raise AssertionError(f"Unexpected URL requested: {url}")

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(
        crawler_module,
        "extract_pdf_document",
        lambda content, url, **kwargs: {
            "source_url": url, "document_type": "pdf", "title": "Approved Budget 2027",
            "page_count": 1, "statistical_observations": [],
        },
    )
    client = Client()
    crawler = Crawler(
        CrawlConfig(max_pages=3, max_depth=2, discovery_mode="relevant"),
        client=client,
        sleep=lambda _: None,
    )
    records = crawler.run(
        [root],
        ExtractionPlan(
            goal="Collect official government annual budget documents",
            fields=["title", "description", "headings", "text"],
            goal_terms=["government", "budget", "annual"],
        ),
    )

    assert archive in client.requested
    assert pdf in client.requested
    assert any(r.get("source_url") == pdf and r.get("document_type") == "pdf" for r in records)
