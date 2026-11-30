from collections import deque
from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan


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
