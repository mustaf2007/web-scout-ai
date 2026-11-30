from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan


class Response:
    def __init__(self, status_code=200, content=b"", text=None, headers=None):
        self.status_code = status_code
        self.content = content
        self.text = text if text is not None else content.decode("utf-8", errors="replace")
        self.headers = headers or {"content-type": "text/html; charset=utf-8"}
        self.is_redirect = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_crawler_discovers_urls_advertised_by_public_sitemap(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    home = b'<html><head><title>Home</title></head><body>Home</body></html>'
    sitemap = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://example.org/statistics</loc></url></urlset>"""
    stats = b'<html><head><title>Statistics</title></head><body>GDP data</body></html>'

    class Client:
        def get(self, url, **kwargs):
            if url == "https://example.org/robots.txt":
                return Response(200, text="User-agent: *\nAllow: /\nSitemap: https://example.org/sitemap.xml")
            if url == "https://example.org/":
                return Response(200, home)
            if url == "https://example.org/sitemap.xml":
                return Response(200, sitemap, headers={"content-type": "application/xml"})
            if url == "https://example.org/statistics":
                return Response(200, stats)
            raise AssertionError(f"Unexpected request: {url}")

    crawler = Crawler(CrawlConfig(max_pages=3, max_depth=1), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.org/"], ExtractionPlan(fields=["title", "text"]))
    assert {record["source_url"] for record in records} == {
        "https://example.org/", "https://example.org/statistics"
    }
    assert any("Sitemap discovery found" in item for item in crawler.logs)


def test_crawler_collects_publicly_advertised_rss_feed(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    home = b"""<html><head><title>News</title>
    <link rel="alternate" type="application/rss+xml" href="/feed.xml">
    </head><body>Latest news</body></html>"""
    feed = b"""<rss version="2.0"><channel><title>News feed</title>
    <item><title>Economic report</title><link>https://example.org/report</link></item>
    </channel></rss>"""

    class Client:
        def get(self, url, **kwargs):
            if url == "https://example.org/robots.txt":
                return Response(404)
            if url == "https://example.org/":
                return Response(200, home)
            if url == "https://example.org/feed.xml":
                return Response(200, feed, headers={"content-type": "application/rss+xml"})
            raise AssertionError(f"Unexpected request: {url}")

    crawler = Crawler(CrawlConfig(max_pages=2, max_depth=1), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.org/"], ExtractionPlan(fields=["title", "text"]))
    feed_records = [record for record in records if record["document_type"] == "feed"]
    assert len(feed_records) == 1
    assert feed_records[0]["feed_entries"][0]["title"] == "Economic report"


def test_crawler_does_not_fetch_host_when_robots_endpoint_is_forbidden(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)

    class RobotsForbidden:
        status_code = 403
        text = "Forbidden"

    class Client:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                return RobotsForbidden()
            raise AssertionError("Target page must not be requested when robots access is forbidden")

    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.org/private-path"], ExtractionPlan())
    assert records == []
    assert any("robots.txt returned HTTP 403" in item for item in crawler.logs)


def test_403_page_can_fall_back_to_explicitly_public_sitemap(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    sitemap = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://example.org/open-report</loc></url></urlset>"""
    report = b'<html><head><title>Public report</title></head><body>Available report</body></html>'

    class Client:
        def get(self, url, **kwargs):
            if url == "https://example.org/robots.txt":
                return Response(200, text="User-agent: *\nAllow: /\nSitemap: https://example.org/sitemap.xml")
            if url == "https://example.org/publications":
                return Response(403, text="Forbidden")
            if url == "https://example.org/sitemap.xml":
                return Response(200, sitemap, headers={"content-type": "application/xml"})
            if url == "https://example.org/open-report":
                return Response(200, report)
            raise AssertionError(f"Unexpected request: {url}")

    crawler = Crawler(CrawlConfig(max_pages=3, max_depth=1), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.org/publications"], ExtractionPlan(fields=["title", "text"]))
    assert [record["source_url"] for record in records] == ["https://example.org/open-report"]
    assert any("Access denied (HTTP 403)" in item for item in crawler.logs)
    assert any("Sitemap discovery found" in item for item in crawler.logs)
