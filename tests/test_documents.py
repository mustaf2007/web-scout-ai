from webscout.documents import extract_pdf_document


class FakePage:
    def extract_text(self):
        return "Somalia GDP report\\nReal GDP growth 3.1 percent"

    def extract_tables(self):
        return [[["Indicator", "2025"], ["Real GDP growth", "3.1%"]]]


class FakePdf:
    metadata = {"Title": "Somalia GDP 2025"}
    pages = [FakePage()]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_pdf_extraction_preserves_page_and_table_provenance(monkeypatch):
    import pdfplumber
    monkeypatch.setattr(pdfplumber, "open", lambda _: FakePdf())
    result = extract_pdf_document(b"%PDF-fake", "https://example.org/gdp.pdf")
    assert result["document_type"] == "pdf"
    assert result["title"] == "Somalia GDP 2025"
    assert result["page_count"] == 1
    assert "Somalia GDP report" in result["text"]
    assert result["statistical_observations"][0]["year"] == 2025
    assert result["statistical_observations"][0]["source_page"] == 1
