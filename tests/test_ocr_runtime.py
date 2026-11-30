from io import BytesIO

import fitz
import pytest
from PIL import Image, ImageDraw, ImageFont

from webscout.documents import extract_pdf_document


def test_real_tesseract_ocr_recovers_text_from_image_only_pdf():
    try:
        import pytesseract
        if not pytesseract.pytesseract.tesseract_cmd:
            pytest.skip("Tesseract executable is not configured.")
        pytesseract.get_tesseract_version()
    except Exception:
        pytest.skip("Tesseract executable is not installed in this environment.")

    image = Image.new("RGB", (1600, 800), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 100)
    draw.text((100, 300), "SOMALIA GDP REPORT 2025", fill="black", font=font)

    image_buffer = BytesIO()
    image.save(image_buffer, format="PNG")

    pdf = fitz.open()
    page = pdf.new_page(width=800, height=400)
    page.insert_image(page.rect, stream=image_buffer.getvalue())
    pdf_bytes = pdf.tobytes()
    pdf.close()

    result = extract_pdf_document(
        pdf_bytes,
        "https://example.org/scanned-gdp.pdf",
        ocr_scanned=True,
        ocr_max_pages=1,
        ocr_language="eng",
        ocr_dpi=150,
    )

    assert result["pdf_ocr_status"] == "completed"
    assert result["pdf_ocr_pages"] == [1]
    assert "SOMALIA" in result["text"].upper()
    assert "2025" in result["text"]


def test_real_tesseract_recovers_review_only_table_candidate_from_scanned_pdf():
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
    except Exception:
        pytest.skip("Tesseract executable is not installed in this environment.")

    image = Image.new("RGB", (2000, 1000), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 90)
    rows = [
        ("Year", "GDP", "Growth"),
        ("2023", "10.5", "4.2%"),
        ("2024", "11.1", "3.8%"),
    ]
    x_positions = (100, 800, 1500)
    for row_index, row in enumerate(rows):
        y = 120 + row_index * 230
        for x, cell in zip(x_positions, row):
            draw.text((x, y), cell, fill="black", font=font)

    image_buffer = BytesIO()
    image.save(image_buffer, format="PNG")
    pdf = fitz.open()
    page = pdf.new_page(width=1000, height=500)
    page.insert_image(page.rect, stream=image_buffer.getvalue())
    pdf_bytes = pdf.tobytes()
    pdf.close()

    result = extract_pdf_document(
        pdf_bytes,
        "https://example.org/scanned-table.pdf",
        ocr_scanned=True,
        ocr_max_pages=1,
        ocr_language="eng",
        ocr_dpi=180,
        ocr_extract_tables=True,
    )

    candidates = result["pdf_ocr_table_candidates"]
    assert candidates
    assert candidates[0]["page"] == 1
    assert candidates[0]["source_url"] == "https://example.org/scanned-table.pdf"
    assert candidates[0]["review_status"] == "needs_review"
    assert candidates[0]["row_count"] >= 3
    assert result["statistical_observations"] == []
    assert result["pdf_tables"] == []


def test_tesseract_arabic_language_data_is_installed():
    import pytesseract

    languages = pytesseract.get_languages(config="")
    assert "ara" in languages
