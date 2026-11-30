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
