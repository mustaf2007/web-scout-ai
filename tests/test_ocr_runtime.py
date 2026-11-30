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
