from io import BytesIO

from docx import Document

from webscout.capabilities import get_capability, list_capabilities
from webscout.engines import extract_response
from webscout.models import ExtractionPlan


def _extract(content, mime, url):
    return extract_response(
        content,
        mime,
        url,
        ExtractionPlan(),
        html_extractor=lambda html, source, fields, selectors: {
            "source_url": source,
            "document_type": "html",
            "title": "Fixture",
            "text": "Original source text",
            "links": [{"text": "Dataset", "url": "https://example.org/data.csv"}],
        },
        pdf_extractor=lambda body, source: {
            "source_url": source,
            "document_type": "pdf",
            "title": "PDF fixture",
            "text": "Page one evidence",
            "tables": [[["Year", "Value"], ["2025", "3.1"]]],
        },
    )


def test_capability_registry_describes_implemented_formats():
    capabilities = list_capabilities()
    ids = {item["format_id"] for item in capabilities}
    assert {"html", "pdf", "image", "csv", "xlsx", "docx", "pptx", "json", "xml", "rss_atom", "txt", "markdown"} <= ids
    assert get_capability("pdf").adapter == "pdfplumber"
    assert get_capability("not-implemented") is None


def test_html_adapter_adds_canonical_contract_and_keeps_legacy_fields():
    result = _extract(
        b"<!doctype html><html><body>Fixture</body></html>",
        "text/html",
        "https://example.org/",
    )
    canonical = result["extraction_result"]
    assert result["document_type"] == "html"
    assert canonical["schema_version"] == "1.0"
    assert canonical["source"]["detected_format"] == "html"
    assert canonical["source"]["source_url"] == "https://example.org/"
    assert canonical["text"] == "Original source text"
    assert canonical["links"][0]["url"] == "https://example.org/data.csv"
    assert canonical["collection_status"] == "collected"
    assert canonical["human_review_status"] == "not_reviewed"
    assert canonical["source"]["detection_evidence"]


def test_pdf_adapter_maps_tables_and_preserves_review_status():
    result = _extract(b"%PDF-fixture", "application/pdf", "https://example.org/report.pdf")
    canonical = result["extraction_result"]
    assert canonical["source"]["detected_format"] == "pdf"
    assert canonical["tables"][0]["rows"][1] == ["2025", "3.1"]
    assert canonical["tables"][0]["review_required"] is True
    assert canonical["completeness_status"] == "unknown"


def test_csv_adapter_maps_tabular_content_to_canonical_table():
    result = _extract(
        b"Name,Value\nItem A,12\n",
        "text/csv",
        "https://example.org/data.csv",
    )
    canonical = result["extraction_result"]
    assert canonical["source"]["detected_format"] == "csv"
    assert canonical["tables"][0]["rows"][1] == ["Item A", "12"]
    assert canonical["source"]["extraction_method"] == "csv"


def test_docx_adapter_preserves_paragraph_text_in_canonical_blocks():
    doc = Document()
    doc.add_paragraph("Agriculture and food security")
    buffer = BytesIO()
    doc.save(buffer)
    result = _extract(
        buffer.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "https://example.org/research.docx",
    )
    canonical = result["extraction_result"]
    assert canonical["source"]["detected_format"] == "docx"
    assert canonical["text"] == "Agriculture and food security"
    assert canonical["text_blocks"][0]["original_text"] == canonical["text"]
