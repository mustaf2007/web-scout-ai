from __future__ import annotations

from io import BytesIO

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan


class FakeResponse:
    def __init__(self, content: bytes = b"", content_type: str = "text/html", status_code: int = 200):
        self.content = content
        self.headers = {"content-type": content_type}
        self.status_code = status_code
        self.is_redirect = False
        self.text = content.decode("utf-8", errors="replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError(f"Unexpected HTTP status: {self.status_code}")


class FakeClient:
    def __init__(self, responses: dict[str, FakeResponse]):
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return FakeResponse(b"", "text/plain", 404)
        return self.responses[url]



def _png_bytes() -> bytes:
    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (64, 48), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "GDP"
    sheet.append(["Indicator", "2025"])
    sheet.append(["Growth", 3.1])
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("Somalia economic outlook")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Year"
    table.cell(0, 1).text = "2025"
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pptx_bytes() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    shape.text = "Economic performance"
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def _collect(monkeypatch, url: str, response: FakeResponse):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    client = FakeClient({url: response})
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0, delay_seconds=0.5, obey_robots=True),
        client=client,
        sleep=lambda _: None,
    )
    records = crawler.run([url], ExtractionPlan(fields=["title", "text", "tables"]))
    return records, crawler.logs, client.calls


def test_crawler_routes_all_twelve_supported_format_families(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(
        crawler_module,
        "extract_pdf_document",
        lambda body, source, **kwargs: {
            "source_url": source,
            "document_type": "pdf",
            "title": "Fixture PDF",
            "text": "PDF text",
            "page_count": 1,
            "statistical_observations": [],
        },
    )

    cases = [
        ("page.html", "text/html", b"<html><head><title>HTML fixture</title></head><body><h1>Public research</h1></body></html>", "html"),
        ("report.pdf", "application/pdf", b"%PDF-fixture", "pdf"),
        ("chart.png", "image/png", _png_bytes(), "image"),
        ("data.csv", "text/csv", b"Indicator,2025\nGDP growth,3.1%\n", "csv"),
        ("data_plain_mime.csv", "text/plain", b"Indicator,2025\nGDP growth,3.1%\n", "csv"),
        ("data.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _xlsx_bytes(), "xlsx"),
        ("report.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _docx_bytes(), "docx"),
        ("briefing.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation", _pptx_bytes(), "pptx"),
        ("data.json", "application/json", b'{"indicator":"GDP growth","year":2025,"value":3.1}', "json"),
        ("catalog.xml", "application/xml", b"<?xml version='1.0'?><catalog><item>Public data</item></catalog>", "xml"),
        ("feed.rss", "application/rss+xml", b"<rss version='2.0'><channel><title>Research</title><item><title>GDP release</title><link>https://example.org/gdp</link></item></channel></rss>", "feed"),
        ("notice.txt", "text/plain", b"Programme: Coastal Research Fellowship\n\nDeadline: 30 June 2027", "txt"),
        ("brief.md", "text/markdown", b"# Research\n\nProgramme: Coastal Research Fellowship", "markdown"),
    ]

    for path, content_type, body, expected_type in cases:
        url = f"https://example.org/{path}"
        records, logs, calls = _collect(monkeypatch, url, FakeResponse(body, content_type))
        assert len(records) == 1, (path, logs)
        record = records[0]
        assert record["document_type"] == expected_type
        assert record["source_url"] == url
        assert record["provenance"]["source_url"] == url
        assert record["content_type"] == content_type
        assert record["status_code"] == 200
        assert any(f"Collected {url}" in entry for entry in logs)
        assert calls.count(url) == 1


def test_malformed_document_does_not_prevent_later_url_from_being_collected(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    broken_url = "https://example.org/broken.xlsx"
    good_url = "https://example.org/good.json"
    client = FakeClient({
        broken_url: FakeResponse(b"not-an-xlsx-file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        good_url: FakeResponse(b'{"ok":true}', "application/json"),
    })
    crawler = Crawler(
        CrawlConfig(max_pages=2, max_depth=0, delay_seconds=0.5, obey_robots=True),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run([broken_url, good_url], ExtractionPlan())

    assert len(records) == 1
    assert records[0]["source_url"] == good_url
    assert records[0]["document_type"] == "json"
    assert any("Extraction failed" in entry and broken_url in entry for entry in crawler.logs)
    assert any(f"Collected {good_url}" in entry for entry in crawler.logs)


def test_oversized_document_is_skipped_without_parser_invocation(monkeypatch):
    import webscout.crawler as crawler_module

    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    url = "https://example.org/large.csv"
    client = FakeClient({url: FakeResponse(b"a,b\n" + b"x" * 10001, "text/csv")})
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0, delay_seconds=0.5, obey_robots=True, max_response_bytes=10000),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run([url], ExtractionPlan())

    assert records == []
    assert any("Skipped oversized response" in entry for entry in crawler.logs)


def test_crawler_uses_optional_browser_html_before_extraction(monkeypatch):
    import webscout.crawler as crawler_module
    import webscout.browser as browser_module

    url = "https://example.org/app"
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr(
        browser_module,
        "render_javascript_page",
        lambda *args, **kwargs: {
            "html": "<html><head><title>Rendered application</title></head><body><main>Loaded by JavaScript</main></body></html>",
            "url": url,
            "status_code": 200,
            "content_type": "text/html; charset=utf-8",
            "request_count": 4,
            "blocked_request_count": 2,
            "response_bytes": 2048,
        },
    )
    client = FakeClient({
        url: FakeResponse(
            b"<html><head><title>Shell</title></head><body><div id='app'></div></body></html>",
            "text/html",
        )
    })
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0, delay_seconds=0.5, obey_robots=True),
        client=client,
        sleep=lambda _: None,
    )

    records = crawler.run([url], ExtractionPlan(), render_javascript=True)

    assert len(records) == 1
    assert records[0]["title"] == "Rendered application"
    assert records[0]["rendering_engine"] == "playwright"
    assert records[0]["browser_request_count"] == 4
    assert records[0]["browser_blocked_request_count"] == 2
    assert records[0]["status_code"] == 200



def test_crawler_runs_opt_in_image_ocr_with_selected_language(monkeypatch):
    import sys
    import types
    import webscout.crawler as crawler_module

    url = "https://example.org/arabic.png"
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)
    monkeypatch.setattr("webscout.documents.get_available_ocr_languages", lambda: ["ara", "eng"])
    ocr_calls = []
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(
            image_to_string=lambda image, lang, timeout: ocr_calls.append(lang) or "تقرير الصومال"
        ),
    )
    crawler = Crawler(
        CrawlConfig(max_pages=1, max_depth=0, delay_seconds=0.5, obey_robots=True),
        client=FakeClient({url: FakeResponse(_png_bytes(), "image/png")}),
        sleep=lambda _: None,
    )

    records = crawler.run(
        [url],
        ExtractionPlan(),
        ocr_images=True,
        ocr_language="ara",
    )

    assert len(records) == 1
    assert records[0]["document_type"] == "image"
    assert records[0]["image_ocr_pages"] == [1]
    assert "تقرير الصومال" in records[0]["text"]
    assert ocr_calls == ["ara"]
    assert any("Image OCR extracted text" in entry for entry in crawler.logs)
