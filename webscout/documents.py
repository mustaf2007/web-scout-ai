from __future__ import annotations

import re
import shutil
from io import BytesIO
from typing import Any

from .statistics import extract_statistical_observations
from .ocr_tables import extract_ocr_table_candidates



def get_available_ocr_languages() -> list[str]:
    """Return installed Tesseract recognition languages, excluding orientation-only data."""
    if not shutil.which("tesseract"):
        return []
    try:
        import pytesseract
        languages = pytesseract.get_languages(config="")
    except Exception:
        return []
    return sorted({
        language
        for language in languages
        if isinstance(language, str)
        and re.fullmatch(r"[A-Za-z0-9_]{1,32}", language)
        and language.lower() != "osd"
    })


def extract_image_document(
    content: bytes,
    source_url: str,
    *,
    ocr_enabled: bool = False,
    ocr_language: str = "eng",
    max_pages: int = 5,
    max_pixels_per_page: int = 20_000_000,
) -> dict[str, Any]:
    """Extract bounded metadata and optional OCR text from public raster images."""
    from PIL import Image, ImageOps

    if not content:
        raise ValueError("Image response is empty.")
    try:
        image = Image.open(BytesIO(content))
    except Exception as exc:
        raise ValueError(f"Image could not be decoded safely: {type(exc).__name__}: {exc}") from exc

    image_format = (image.format or "unknown").upper()
    supported_formats = {"PNG", "JPEG", "TIFF"}
    if image_format not in supported_formats:
        raise ValueError(f"Unsupported image format: {image_format}. Supported formats are PNG, JPEG and TIFF.")

    frame_count = int(getattr(image, "n_frames", 1) or 1)
    width, height = image.size
    record: dict[str, Any] = {
        "source_url": source_url,
        "document_type": "image",
        "title": source_url.rsplit("/", 1)[-1].split("?", 1)[0] or "Image document",
        "image_format": image_format,
        "image_width": width,
        "image_height": height,
        "image_frame_count": frame_count,
        "image_ocr_enabled": bool(ocr_enabled),
        "image_ocr_pages": [],
        "image_ocr_attempted_pages": [],
        "image_ocr_status": "disabled" if not ocr_enabled else "no_text_recognized",
        "image_ocr_warnings": [],
        "image_page_extraction": [],
        "text": "",
        "extraction_method": "pillow+tesseract" if ocr_enabled else "pillow",
    }
    if not ocr_enabled:
        return record

    if not re.fullmatch(r"[A-Za-z0-9_+]{1,32}", ocr_language):
        record["image_ocr_status"] = "warnings"
        record["image_ocr_warnings"].append("OCR language selection is invalid.")
        return record

    available_languages = get_available_ocr_languages()
    requested_languages = ocr_language.split("+")
    if not available_languages:
        record["image_ocr_status"] = "warnings"
        record["image_ocr_warnings"].append(
            "No Tesseract recognition languages are available in this runtime."
        )
        return record
    missing = [code for code in requested_languages if code not in available_languages]
    if missing:
        record["image_ocr_status"] = "warnings"
        record["image_ocr_warnings"].append(
            "OCR language data is not installed for: "
            + ", ".join(missing)
            + ". Available languages: "
            + ", ".join(available_languages)
            + "."
        )
        return record

    try:
        import pytesseract
    except ImportError as exc:
        record["image_ocr_status"] = "warnings"
        record["image_ocr_warnings"].append(
            f"OCR dependency is unavailable: {type(exc).__name__}: {exc}"
        )
        return record

    page_limit = max(1, min(int(max_pages), 5))
    processed_text: list[str] = []
    for frame_index in range(min(frame_count, page_limit)):
        try:
            image.seek(frame_index)
            frame_width, frame_height = image.size
            if frame_width <= 0 or frame_height <= 0:
                record["image_ocr_warnings"].append(
                    f"OCR skipped frame {frame_index + 1}: invalid image dimensions."
                )
                continue
            if frame_width * frame_height > max_pixels_per_page:
                record["image_ocr_warnings"].append(
                    f"OCR skipped frame {frame_index + 1}: {frame_width}x{frame_height} exceeds the {max_pixels_per_page:,}-pixel limit."
                )
                continue
            # Check dimensions before copy/load so oversized pixel buffers are never decoded.
            frame = ImageOps.exif_transpose(image.copy())
            frame.load()
            frame = frame.convert("RGB")
            record["image_ocr_attempted_pages"].append(frame_index + 1)
            extracted = pytesseract.image_to_string(
                frame,
                lang=ocr_language,
                timeout=30,
            ).strip()
            page_record = {
                "page": frame_index + 1,
                "text": extracted[:12000],
                "extraction_method": "tesseract_ocr",
                "source_url": source_url,
            }
            record["image_page_extraction"].append(page_record)
            if extracted:
                record["image_ocr_pages"].append(frame_index + 1)
                processed_text.append(
                    f"[Image frame {frame_index + 1} · tesseract_ocr]\\n{extracted[:12000]}"
                )
        except Exception as exc:
            record["image_ocr_warnings"].append(
                f"OCR failed on image frame {frame_index + 1}: {type(exc).__name__}: {exc}"
            )

    if frame_count > page_limit:
        record["image_ocr_warnings"].append(
            f"Only the first {page_limit} of {frame_count} image frames were considered."
        )
    record["text"] = "\\n\\n".join(processed_text)[:60000]
    record["image_ocr_status"] = (
        "completed" if record["image_ocr_pages"]
        else ("warnings" if record["image_ocr_warnings"] else "no_text_recognized")
    )
    return record

def _ocr_scanned_pages(
    content: bytes,
    pages: list[dict[str, Any]],
    *,
    max_pages: int,
    language: str,
    dpi: int,
    max_pixels_per_page: int = 20_000_000,
    extract_tables: bool = False,
    source_url: str = "",
) -> tuple[list[dict[str, Any]], list[int], list[int], list[dict[str, Any]], list[str]]:
    """OCR only pages without an extractable text layer, with strict resource bounds."""
    warnings: list[str] = []
    ocr_pages: list[int] = []
    attempted_pages: list[int] = []
    table_candidates: list[dict[str, Any]] = []
    if not any(not item["text"].strip() for item in pages):
        return pages, ocr_pages, attempted_pages, table_candidates, warnings
    if not re.fullmatch(r"[A-Za-z0-9_+]{1,32}", language):
        warnings.append("OCR language code is invalid; use installed Tesseract language codes only.")
        return pages, ocr_pages, attempted_pages, table_candidates, warnings
    if not shutil.which("tesseract"):
        warnings.append("OCR was requested but the Tesseract executable is unavailable.")
        return pages, ocr_pages, attempted_pages, table_candidates, warnings
    try:
        import fitz
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        warnings.append(f"OCR dependencies are unavailable: {type(exc).__name__}: {exc}")
        return pages, ocr_pages, attempted_pages, table_candidates, warnings

    available_languages = get_available_ocr_languages()
    requested_languages = language.split("+")
    if available_languages and any(code not in available_languages for code in requested_languages):
        missing = [code for code in requested_languages if code not in available_languages]
        warnings.append(
            "OCR language data is not installed for: "
            + ", ".join(missing)
            + ". Available languages: "
            + ", ".join(available_languages)
            + "."
        )
        return pages, ocr_pages, attempted_pages, table_candidates, warnings

    try:
        with fitz.open(stream=content, filetype="pdf") as document:
            processed = 0
            for page_index, item in enumerate(pages):
                if item["text"].strip() or processed >= max_pages:
                    continue
                processed += 1
                page = document.load_page(page_index)
                scale = dpi / 72.0
                page_rect = page.rect
                estimated_pixels = int(page_rect.width * scale) * int(page_rect.height * scale)
                if estimated_pixels > max_pixels_per_page:
                    warnings.append(
                        f"OCR skipped page {page_index + 1}: estimated render exceeds the pixel limit."
                    )
                    continue
                pixmap = page.get_pixmap(
                    matrix=fitz.Matrix(scale, scale),
                    alpha=False,
                    colorspace=fitz.csRGB,
                )
                if pixmap.width * pixmap.height > max_pixels_per_page:
                    warnings.append(
                        f"OCR skipped page {page_index + 1}: rendered image exceeds the pixel limit."
                    )
                    continue
                image = Image.open(BytesIO(pixmap.tobytes("png")))
                attempted_pages.append(page_index + 1)
                if extract_tables:
                    try:
                        from pytesseract import Output
                        word_data = pytesseract.image_to_data(
                            image,
                            lang=language,
                            output_type=Output.DICT,
                            timeout=30,
                        )
                        table_candidates.extend(
                            extract_ocr_table_candidates(
                                word_data,
                                source_url=source_url,
                                page_number=page_index + 1,
                            )
                        )
                    except Exception as exc:
                        warnings.append(
                            f"OCR table detection failed on page {page_index + 1}: {type(exc).__name__}: {exc}"
                        )
                try:
                    extracted = pytesseract.image_to_string(
                        image,
                        lang=language,
                        timeout=30,
                    ).strip()
                except Exception as exc:
                    warnings.append(
                        f"OCR failed on page {page_index + 1}: {type(exc).__name__}: {exc}"
                    )
                    continue
                if extracted:
                    item["text"] = extracted[:12000]
                    item["extraction_method"] = "tesseract_ocr"
                    ocr_pages.append(page_index + 1)
        return pages, ocr_pages, attempted_pages, table_candidates, warnings
    except Exception as exc:
        warnings.append(f"PDF OCR could not process this document: {type(exc).__name__}: {exc}")
        return pages, ocr_pages, attempted_pages, table_candidates, warnings


def extract_pdf_document(
    content: bytes,
    source_url: str,
    max_pages: int = 100,
    *,
    ocr_scanned: bool = False,
    ocr_max_pages: int = 10,
    ocr_language: str = "eng",
    ocr_dpi: int = 150,
    ocr_extract_tables: bool = False,
) -> dict[str, Any]:
    """Extract PDF text and tables; optionally OCR image-only pages.

    OCR is opt-in and only runs on pages where the normal text layer is empty.
    """
    import pdfplumber

    page_text: list[dict[str, Any]] = []
    pdf_tables: list[dict[str, Any]] = []
    extraction_warnings: list[str] = []
    page_limit = max(0, int(max_pages))
    page_text_truncated = False
    table_truncated = False
    table_extraction_failed = False
    with pdfplumber.open(BytesIO(content)) as pdf:
        metadata = pdf.metadata or {}
        total_page_count = len(pdf.pages)
        pages = pdf.pages[:page_limit]
        for page_number, page in enumerate(pages, start=1):
            text = page.extract_text() or ""
            if len(text) > 12000:
                page_text_truncated = True
                extraction_warnings.append(f"Text on PDF page {page_number} was truncated at 12,000 characters.")
            if text.strip():
                page_text.append({
                    "page": page_number,
                    "text": text[:12000],
                    "extraction_method": "pdf_text",
                })
            else:
                page_text.append({
                    "page": page_number,
                    "text": "",
                    "extraction_method": "no_text_layer",
                })
            try:
                tables = page.extract_tables() or []
            except Exception as exc:
                table_extraction_failed = True
                extraction_warnings.append(
                    f"Table extraction failed on PDF page {page_number}: {type(exc).__name__}."
                )
                tables = []
            if len(tables) > 20:
                table_truncated = True
                extraction_warnings.append(f"Only the first 20 tables on PDF page {page_number} were retained.")
            for table_index, table in enumerate(tables[:20]):
                rows = [[str(cell or "").strip() for cell in (row or [])] for row in table]
                if any(any(cell for cell in row) for row in rows):
                    pdf_tables.append({"page": page_number, "table_index": table_index, "title": "", "rows": rows})

    native_text_page_count = sum(bool(item["text"].strip()) for item in page_text)
    ocr_pages: list[int] = []
    ocr_attempted_pages: list[int] = []
    ocr_table_candidates: list[dict[str, Any]] = []
    ocr_warnings: list[str] = []
    if ocr_scanned:
        page_text, ocr_pages, ocr_attempted_pages, ocr_table_candidates, ocr_warnings = _ocr_scanned_pages(
            content,
            page_text,
            max_pages=max(0, min(int(ocr_max_pages), 20)),
            language=ocr_language,
            dpi=max(100, min(int(ocr_dpi), 250)),
            extract_tables=ocr_extract_tables,
            source_url=source_url,
        )

    title = str(metadata.get("Title") or "").strip()
    observations = []
    for table_item in pdf_tables:
        observations.extend(
            extract_statistical_observations(
                [table_item["rows"]], source_url, source_page=table_item["page"],
                table_titles=[title or table_item["title"]],
                table_indices=[table_item["table_index"]],
            )
        )

    if len(pdf_tables) > 200:
        table_truncated = True
        extraction_warnings.append("PDF table output was capped at 200 tables.")
    if len(observations) > 5000:
        extraction_warnings.append("Statistical observation output was capped at 5,000 records.")
    combined_text = "\n\n".join(
        f"[Page {item['page']} · {item['extraction_method']}]\n{item['text']}"
        for item in page_text if item["text"].strip()
    )
    text_truncated = len(combined_text) > 120000
    if text_truncated:
        extraction_warnings.append("Combined PDF text output was capped at 120,000 characters.")
    if total_page_count > len(pages):
        extraction_warnings.append(
            f"Only {len(pages)} of {total_page_count} PDF pages were processed (page limit: {page_limit})."
        )
    if ocr_warnings:
        extraction_warnings.extend(ocr_warnings)
    is_truncated = bool(
        total_page_count > len(pages)
        or page_text_truncated
        or table_truncated
        or text_truncated
        or len(observations) > 5000
        or (ocr_scanned and len(ocr_attempted_pages) < sum(not item["text"].strip() for item in page_text))
    )
    completeness_status = "partial" if is_truncated or table_extraction_failed or extraction_warnings else "complete"
    return {
        "source_url": source_url,
        "document_type": "pdf",
        "title": title,
        "description": "",
        "headings": [],
        "text": combined_text[:120000],
        "extraction_status": "completed_with_warnings" if extraction_warnings else "completed",
        "completeness_status": completeness_status,
        "is_truncated": is_truncated,
        "extraction_warnings": extraction_warnings,
        "page_count": total_page_count,
        "pages_processed": len(pages),
        "pdf_tables": pdf_tables[:200],
        "statistical_observations": observations[:5000],
        "pdf_pages_with_text": native_text_page_count,
        "pdf_pages_with_content": sum(bool(item["text"].strip()) for item in page_text),
        "pdf_ocr_pages": ocr_pages,
        "pdf_ocr_attempted_pages": ocr_attempted_pages,
        "pdf_ocr_page_count": len(ocr_pages),
        "pdf_ocr_table_candidates": ocr_table_candidates[:100],
        "pdf_ocr_status": "completed" if ocr_pages else ("warnings" if ocr_warnings else ("no_text_recognized" if ocr_attempted_pages else ("no_scanned_pages" if ocr_scanned else "disabled"))),
        "pdf_ocr_warnings": ocr_warnings,
        "pdf_page_extraction": page_text,
    }
