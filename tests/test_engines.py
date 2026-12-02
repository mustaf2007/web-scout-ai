from io import BytesIO

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from webscout.engines import extract_response, UnsupportedDocumentType
from webscout.models import ExtractionPlan


def _extract(content, mime, url):
    return extract_response(
        content,
        mime,
        url,
        ExtractionPlan(fields=["title", "text", "tables"]),
        html_extractor=lambda html, source, fields, selectors: {
            "source_url": source, "document_type": "html", "title": "HTML fixture"
        },
        pdf_extractor=lambda body, source: {
            "source_url": source, "document_type": "pdf", "title": "PDF fixture"
        },
    )


def test_csv_engine_extracts_rows_and_provenance():
    result = _extract(b"Indicator,2025\nGDP growth,3.1%\n", "text/csv", "https://example.org/data.csv")
    assert result["document_type"] == "csv"
    assert result["tables"][0][1] == ["GDP growth", "3.1%"]
    assert result["provenance"]["extraction_method"] == "csv"


def test_xlsx_engine_extracts_named_worksheets():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "GDP"
    sheet.append(["Indicator", "2025"])
    sheet.append(["Growth", 3.1])
    buffer = BytesIO()
    workbook.save(buffer)
    result = _extract(buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "https://example.org/data.xlsx")
    assert result["document_type"] == "xlsx"
    assert result["sheets"][0]["title"] == "GDP"
    assert result["sheets"][0]["rows"][1] == ["Growth", "3.1"]


def test_docx_engine_extracts_paragraphs_and_tables():
    document = Document()
    document.add_paragraph("Somalia economic outlook")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Year"
    table.cell(0, 1).text = "2025"
    buffer = BytesIO()
    document.save(buffer)
    result = _extract(buffer.getvalue(), "", "https://example.org/report.docx")
    assert result["document_type"] == "docx"
    assert "Somalia economic outlook" in result["text"]
    assert result["tables"][0][0] == ["Year", "2025"]


def test_pptx_engine_extracts_slide_text():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    textbox.text = "Economic performance"
    buffer = BytesIO()
    presentation.save(buffer)
    result = _extract(buffer.getvalue(), "", "https://example.org/briefing.pptx")
    assert result["document_type"] == "pptx"
    assert result["slide_count"] == 1
    assert "Economic performance" in result["text"]


def test_pdf_signature_is_detected_without_mime_type():
    result = _extract(b"%PDF-fixture", "application/octet-stream", "https://example.org/file.bin")
    assert result["document_type"] == "pdf"


def test_unknown_content_type_is_reported_as_unsupported():
    try:
        _extract(b"binary-data", "application/octet-stream", "https://example.org/file.bin")
    except UnsupportedDocumentType as exc:
        assert "Unsupported content type" in str(exc)
    else:
        raise AssertionError("Expected unsupported content type")



def test_html_signature_is_detected_when_server_mislabels_mime_type():
    result = _extract(b"<!doctype html><html><title>Test</title></html>", "application/octet-stream", "https://example.org/")
    assert result["document_type"] == "html"


def test_generic_xml_is_extracted_without_assuming_it_is_a_feed():
    result = _extract(b"<?xml version='1.0'?><catalog><item>Public data</item></catalog>", "application/xml", "https://example.org/catalog.xml")
    assert result["document_type"] == "xml"
    assert result["xml_root"] == "catalog"
    assert result["element_count"] == 2
    assert result["text"] == "Public data\nPublic data"
    assert "\\n" not in result["text"]
    assert result["provenance"]["source_url"] == "https://example.org/catalog.xml"



def test_png_response_routes_to_image_extractor():
    from PIL import Image
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (20, 10), "white").save(buffer, format="PNG")
    result = _extract(buffer.getvalue(), "image/png", "https://example.org/chart.png")

    assert result["document_type"] == "image"
    assert result["image_format"] == "PNG"
    assert result["image_width"] == 20
    assert result["provenance"]["extraction_method"] == "pillow"

def test_plain_text_engine_extracts_paragraphs_and_locations():
    content = (
        "Programme: Coastal Research Fellowship\nOrganization: Example Institute\n\n"
        "Deadline: 30 June 2027\nLocation: Mogadishu\n"
    ).encode("utf-8")
    result = _extract(content, "text/plain; charset=utf-8", "https://example.org/notice.txt")
    assert result["document_type"] == "txt"
    assert result["paragraph_count"] == 2
    assert result["paragraphs"][0].startswith("Programme:")
    assert result["narrative_segments"][1]["source_paragraph"] == 2
    assert result["provenance"]["extraction_method"] == "plain-text"


def test_plain_text_extension_is_detected_without_mime_type():
    result = _extract(b"First paragraph\n\nSecond paragraph", "", "https://example.org/readme.txt")
    assert result["document_type"] == "txt"
    assert result["paragraphs"] == ["First paragraph", "Second paragraph"]


def test_markdown_engine_extracts_sections_lists_and_line_provenance():
    content = (
        "# Funding opportunities\n\n"
        "The programme supports **regional research**.\n\n"
        "- Programme: Coastal Research Fellowship\n"
        "- Organization: Example Institute\n\n"
        "## Application\n"
        "Deadline: [30 June 2027](https://example.org/deadline)\n\n"
        "~~~text\n"
        "Location: invented in code sample\n"
        "~~~\n"
    ).encode("utf-8")
    result = _extract(content, "text/markdown; charset=utf-8", "https://example.org/opportunities.md")
    assert result["document_type"] == "markdown"
    assert result["extraction_method"] == "markdown"
    assert result["narrative_segments"][0]["source_section"] == "Funding opportunities"
    assert result["narrative_segments"][0]["text"] == "The programme supports regional research."
    assert result["narrative_segments"][1]["text"] == "Programme: Coastal Research Fellowship"
    assert result["narrative_segments"][1]["source_line"] == 5
    assert result["narrative_segments"][3]["source_section"] == "Application"
    assert result["narrative_segments"][3]["text"] == "Deadline: 30 June 2027"
    assert all("invented in code sample" not in item["text"] for item in result["narrative_segments"])
    assert result["provenance"]["source_url"] == "https://example.org/opportunities.md"


def test_markdown_extension_routes_without_mime_and_parses_table_rows():
    result = _extract(
        b"# Indicators\n\n| Country | GDP growth |\n|---|---|\n| Somalia | 3.1% |",
        "",
        "https://example.org/indicators.markdown",
    )
    assert result["document_type"] == "markdown"
    assert any("Somalia | 3.1%" in item["text"] for item in result["narrative_segments"])



def test_csv_reports_partial_completeness_when_row_limit_is_reached():
    content = ("header\n" + "".join(f"row-{index}\n" for index in range(10001))).encode()
    result = _extract(content, "text/csv", "https://example.org/large.csv")

    assert result["row_count"] == 10000
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("10,000 rows" in warning for warning in result["extraction_warnings"])


def test_markdown_reports_partial_completeness_when_block_is_truncated():
    content = ("# Report\n\n" + "A" * 4500).encode()
    result = _extract(content, "text/markdown", "https://example.org/long.md")

    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("4,000 characters" in warning for warning in result["extraction_warnings"])


def test_xml_reports_partial_completeness_when_combined_text_is_truncated():
    content = ("<report><section>" + ("A" * 120100) + "</section></report>").encode()
    result = _extract(content, "application/xml", "https://example.org/long.xml")

    assert len(result["text"]) == 120000
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("120,000 characters" in warning for warning in result["extraction_warnings"])



def test_xlsx_reports_partial_completeness_when_sheet_limit_is_reached(monkeypatch):
    import openpyxl

    class Sheet:
        def __init__(self, title):
            self.title = title

        def iter_rows(self, values_only=True):
            return iter([("Indicator", "Value")])

    class FakeWorkbook:
        worksheets = [Sheet(f"Sheet {index}") for index in range(31)]

        def close(self):
            pass

    monkeypatch.setattr(openpyxl, "load_workbook", lambda *args, **kwargs: FakeWorkbook())
    result = _extract(
        b"fake-xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "https://example.org/many-sheets.xlsx",
    )

    assert result["sheet_count"] == 30
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("30 sheets" in warning for warning in result["extraction_warnings"])


def test_docx_reports_partial_completeness_when_paragraph_limit_is_reached(monkeypatch):
    import docx
    from types import SimpleNamespace

    class FakeDocument:
        paragraphs = [SimpleNamespace(text=f"Paragraph {index}") for index in range(10001)]
        tables = []

    monkeypatch.setattr(docx, "Document", lambda _: FakeDocument())
    result = _extract(
        b"fake-docx",
        "",
        "https://example.org/long.docx",
    )

    assert len(result["paragraphs"]) == 10000
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("10,000 paragraphs" in warning for warning in result["extraction_warnings"])


def test_pptx_reports_partial_completeness_when_slide_limit_is_reached(monkeypatch):
    import pptx

    class FakePresentation:
        slides = [type("Slide", (), {"shapes": []})() for _ in range(501)]

    monkeypatch.setattr(pptx, "Presentation", lambda _: FakePresentation())
    result = _extract(
        b"fake-pptx",
        "",
        "https://example.org/long.pptx",
    )

    assert result["slide_count"] == 500
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("500 slides" in warning for warning in result["extraction_warnings"])
