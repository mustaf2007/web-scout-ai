from webscout.documents import (
    _ocr_scanned_pages,
    extract_pdf_document,
    get_available_ocr_languages,
    extract_image_document,
)


class FakePage:
    def extract_text(self):
        return "Somalia GDP report\nReal GDP growth 3.1 percent"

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


def test_scanned_pdf_page_uses_optional_ocr_and_preserves_page_method(monkeypatch):
    import sys
    import types

    import pdfplumber

    class ScannedPage:
        def extract_text(self):
            return ""

        def extract_tables(self):
            return []

    class FakePdf:
        metadata = {"Title": "Scanned report"}
        pages = [ScannedPage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakePixmap:
        width = 1200
        height = 1600

        def tobytes(self, _format):
            return b"png-bytes"

    class FakeDocument:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def load_page(self, index):
            assert index == 0
            return types.SimpleNamespace(
                rect=types.SimpleNamespace(width=576, height=768),
                get_pixmap=lambda **kwargs: FakePixmap()
            )

    monkeypatch.setattr(pdfplumber, "open", lambda _: FakePdf())
    monkeypatch.setattr("webscout.documents.shutil.which", lambda _: "/usr/bin/tesseract")
    monkeypatch.setitem(
        sys.modules,
        "fitz",
        types.SimpleNamespace(
            open=lambda **kwargs: FakeDocument(),
            Matrix=lambda *_: object(),
            csRGB=object(),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(
            get_languages=lambda config="": ["eng", "ara", "osd"],
            image_to_string=lambda image, lang, timeout: (
                "تقرير الصومال 2025" if lang == "ara" else "Somalia GDP report 2025"
            )
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "PIL",
        types.SimpleNamespace(
            Image=types.SimpleNamespace(open=lambda _: object())
        ),
    )

    result = extract_pdf_document(
        b"%PDF-scanned",
        "https://example.org/scanned.pdf",
        ocr_scanned=True,
        ocr_max_pages=1,
        ocr_language="ara",
    )

    assert result["pdf_ocr_pages"] == [1]
    assert result["pdf_ocr_page_count"] == 1
    assert result["pdf_ocr_status"] == "completed"
    assert "تقرير الصومال 2025" in result["text"]
    assert result["pdf_page_extraction"][0]["extraction_method"] == "tesseract_ocr"


def test_pdf_ocr_is_disabled_by_default(monkeypatch):
    import pdfplumber

    class TextPage:
        def extract_text(self):
            return "Report text"

        def extract_tables(self):
            return []

    class TextPdf:
        metadata = {}
        pages = [TextPage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(pdfplumber, "open", lambda _: TextPdf())
    result = extract_pdf_document(
        b"%PDF-fake",
        "https://example.org/gdp.pdf",
    )
    assert result["pdf_ocr_status"] == "disabled"
    assert result["pdf_ocr_pages"] == []


def test_available_ocr_languages_are_detected_and_orientation_data_is_excluded(monkeypatch):
    import sys
    import types

    monkeypatch.setattr("webscout.documents.shutil.which", lambda _: "/usr/bin/tesseract")
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(get_languages=lambda config="": ["osd", "ara", "eng", "ara"]),
    )
    assert get_available_ocr_languages() == ["ara", "eng"]


def test_available_ocr_languages_empty_when_tesseract_is_missing(monkeypatch):
    monkeypatch.setattr("webscout.documents.shutil.which", lambda _: None)
    assert get_available_ocr_languages() == []


def test_available_ocr_languages_empty_when_language_discovery_fails(monkeypatch):
    import sys
    import types

    monkeypatch.setattr("webscout.documents.shutil.which", lambda _: "/usr/bin/tesseract")

    def fail_discovery(config=""):
        raise RuntimeError("trained data unavailable")

    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(get_languages=fail_discovery),
    )
    assert get_available_ocr_languages() == []


def test_ocr_skips_requested_language_when_trained_data_is_not_installed(monkeypatch):
    import sys
    import types

    monkeypatch.setattr("webscout.documents.shutil.which", lambda _: "/usr/bin/tesseract")
    monkeypatch.setitem(sys.modules, "fitz", types.SimpleNamespace())
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(get_languages=lambda config="": ["eng", "osd"]),
    )
    monkeypatch.setitem(
        sys.modules,
        "PIL",
        types.SimpleNamespace(Image=types.SimpleNamespace()),
    )
    pages = [{"page": 1, "text": "", "extraction_method": "no_text_layer"}]

    result = _ocr_scanned_pages(
        b"%PDF-scanned",
        pages,
        max_pages=1,
        language="ara",
        dpi=150,
    )

    assert result[1] == []
    assert result[2] == []
    assert any("language data is not installed for: ara" in warning for warning in result[4])



def _make_test_png():
    from io import BytesIO
    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (120, 80), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_image_ocr_extracts_text_and_preserves_source_provenance(monkeypatch):
    import sys
    import types

    monkeypatch.setattr("webscout.documents.get_available_ocr_languages", lambda: ["ara", "eng"])
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(image_to_string=lambda image, lang, timeout: "تقرير الصومال 2025"),
    )

    result = extract_image_document(
        _make_test_png(),
        "https://example.org/scanned-arabic.png",
        ocr_enabled=True,
        ocr_language="ara",
    )

    assert result["document_type"] == "image"
    assert result["image_format"] == "PNG"
    assert result["image_width"] == 120
    assert result["image_height"] == 80
    assert result["image_ocr_pages"] == [1]
    assert result["image_ocr_status"] == "completed"
    assert "تقرير الصومال 2025" in result["text"]
    assert result["image_page_extraction"][0]["source_url"] == "https://example.org/scanned-arabic.png"
    assert result["image_page_extraction"][0]["extraction_method"] == "tesseract_ocr"


def test_image_ocr_respects_pixel_limit(monkeypatch):
    import sys
    import types

    monkeypatch.setattr("webscout.documents.get_available_ocr_languages", lambda: ["eng"])
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(image_to_string=lambda *args, **kwargs: "must not run"),
    )

    result = extract_image_document(
        _make_test_png(),
        "https://example.org/large.png",
        ocr_enabled=True,
        ocr_language="eng",
        max_pixels_per_page=100,
    )

    assert result["image_ocr_attempted_pages"] == []
    assert result["image_ocr_pages"] == []
    assert result["image_ocr_status"] == "warnings"
    assert "exceeds the 100-pixel limit" in result["image_ocr_warnings"][0]


def test_image_ocr_reports_missing_language_data(monkeypatch):
    monkeypatch.setattr("webscout.documents.get_available_ocr_languages", lambda: ["eng"])

    result = extract_image_document(
        _make_test_png(),
        "https://example.org/arabic.png",
        ocr_enabled=True,
        ocr_language="ara",
    )

    assert result["image_ocr_status"] == "warnings"
    assert "language data is not installed for: ara" in result["image_ocr_warnings"][0]


def test_image_metadata_extraction_does_not_run_ocr_by_default():
    result = extract_image_document(
        _make_test_png(),
        "https://example.org/photo.png",
    )

    assert result["document_type"] == "image"
    assert result["image_ocr_status"] == "disabled"
    assert result["text"] == ""
    assert result["image_ocr_attempted_pages"] == []



def test_multipage_tiff_ocr_obeys_frame_limit(monkeypatch):
    import sys
    import types
    from io import BytesIO
    from PIL import Image

    frames = [Image.new("RGB", (40, 30), "white") for _ in range(3)]
    buffer = BytesIO()
    frames[0].save(buffer, format="TIFF", save_all=True, append_images=frames[1:])
    calls = []
    monkeypatch.setattr("webscout.documents.get_available_ocr_languages", lambda: ["eng"])
    monkeypatch.setitem(
        sys.modules,
        "pytesseract",
        types.SimpleNamespace(
            image_to_string=lambda image, lang, timeout: calls.append(lang) or "Frame text"
        ),
    )

    result = extract_image_document(
        buffer.getvalue(),
        "https://example.org/multipage.tiff",
        ocr_enabled=True,
        ocr_language="eng",
        max_pages=1,
    )

    assert result["image_format"] == "TIFF"
    assert result["image_frame_count"] == 3
    assert result["image_ocr_pages"] == [1]
    assert len(calls) == 1
    assert any("Only the first 1 of 3 image frames" in warning for warning in result["image_ocr_warnings"])



def test_pdf_reports_partial_completeness_when_page_limit_excludes_pages(monkeypatch):
    import pdfplumber

    class Page:
        def __init__(self, label):
            self.label = label

        def extract_text(self):
            return f"Content from {self.label}"

        def extract_tables(self):
            return []

    class MultiPagePdf:
        metadata = {}
        pages = [Page("page one"), Page("page two"), Page("page three")]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(pdfplumber, "open", lambda _: MultiPagePdf())
    result = extract_pdf_document(
        b"%PDF-multipage",
        "https://example.org/report.pdf",
        max_pages=2,
    )

    assert result["page_count"] == 3
    assert result["pages_processed"] == 2
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("Only 2 of 3 PDF pages" in warning for warning in result["extraction_warnings"])


def test_pdf_reports_per_page_text_truncation(monkeypatch):
    import pdfplumber

    class LongTextPage:
        def extract_text(self):
            return "A" * 12050

        def extract_tables(self):
            return []

    class OnePagePdf:
        metadata = {}
        pages = [LongTextPage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(pdfplumber, "open", lambda _: OnePagePdf())
    result = extract_pdf_document(
        b"%PDF-long-text",
        "https://example.org/long.pdf",
    )

    assert len(result["pdf_page_extraction"][0]["text"]) == 12000
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("page 1 was truncated" in warning for warning in result["extraction_warnings"])
