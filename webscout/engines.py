from __future__ import annotations

import csv
import json
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from .discovery import parse_feed, parse_json_document
from .documents import extract_image_document


class UnsupportedDocumentType(ValueError):
    """Raised when no installed extraction engine supports a response."""


def _extension(url: str) -> str:
    return PurePosixPath(urlsplit(url).path).suffix.lower()


def _decode_text(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")



def _text_record(content: bytes, source_url: str) -> dict[str, Any]:
    """Extract bounded plain-text paragraphs with stable source positions."""
    text = _decode_text(content).replace("\\r\\n", "\\n").replace("\\r", "\\n")
    paragraphs = []
    for block in __import__("re").split(r"\\n[ \\t]*\\n+", text):
        block = "\\n".join(line.rstrip() for line in block.splitlines()).strip()
        if block:
            paragraphs.append(block[:4000])
        if len(paragraphs) >= 10000:
            break
    if not paragraphs and text.strip():
        paragraphs = [text.strip()[:4000]]
    title = PurePosixPath(urlsplit(source_url).path).name or "Text document"
    segments = [
        {"text": paragraph, "source_paragraph": index}
        for index, paragraph in enumerate(paragraphs, start=1)
    ]
    return {
        "source_url": source_url,
        "document_type": "txt",
        "title": title,
        "text": "\\n\\n".join(paragraphs)[:120000],
        "paragraphs": paragraphs,
        "narrative_segments": segments,
        "paragraph_count": len(paragraphs),
        "extraction_method": "plain-text",
    }

def _csv_record(content: bytes, source_url: str) -> dict[str, Any]:
    text = _decode_text(content)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for row in csv.reader(StringIO(text), dialect):
        rows.append([cell.strip() for cell in row[:200]])
        if len(rows) >= 10000:
            break
    return {
        "source_url": source_url,
        "document_type": "csv",
        "title": PurePosixPath(urlsplit(source_url).path).name or "CSV document",
        "tables": [rows],
        "table_titles": ["CSV data"],
        "row_count": len(rows),
        "column_count": max((len(row) for row in rows), default=0),
        "text": "\n".join(", ".join(row) for row in rows[:200])[:30000],
        "extraction_method": "csv",
    }


def _xlsx_record(content: bytes, source_url: str) -> dict[str, Any]:
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    sheets = []
    try:
        for worksheet in workbook.worksheets[:30]:
            rows = []
            for row in worksheet.iter_rows(values_only=True):
                rows.append(["" if value is None else str(value) for value in row[:200]])
                if len(rows) >= 10000:
                    break
            sheets.append({"title": worksheet.title, "rows": rows})
    finally:
        workbook.close()
    text = "\n\n".join(
        f"[Sheet: {sheet['title']}]\n" + "\n".join(", ".join(row) for row in sheet["rows"][:200])
        for sheet in sheets
    )
    return {
        "source_url": source_url,
        "document_type": "xlsx",
        "title": PurePosixPath(urlsplit(source_url).path).name or "Excel workbook",
        "sheets": sheets,
        "sheet_count": len(sheets),
        "text": text[:120000],
        "extraction_method": "openpyxl",
    }


def _docx_record(content: bytes, source_url: str) -> dict[str, Any]:
    from docx import Document

    document = Document(BytesIO(content))
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    tables = []
    for table in document.tables[:100]:
        rows = []
        for row in table.rows[:10000]:
            rows.append([cell.text.strip() for cell in row.cells[:200]])
        tables.append(rows)
    title = PurePosixPath(urlsplit(source_url).path).name or "Word document"
    text = "\n".join(paragraphs)
    return {
        "source_url": source_url,
        "document_type": "docx",
        "title": title,
        "text": text[:120000],
        "paragraphs": paragraphs[:10000],
        "tables": tables,
        "table_count": len(tables),
        "extraction_method": "python-docx",
    }


def _pptx_record(content: bytes, source_url: str) -> dict[str, Any]:
    from pptx import Presentation

    presentation = Presentation(BytesIO(content))
    slides = []
    for slide_number, slide in enumerate(list(presentation.slides)[:500], start=1):
        elements = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                elements.append(shape.text.strip())
            if getattr(shape, "has_table", False):
                elements.append({
                    "table": [
                        [cell.text.strip() for cell in row.cells[:200]]
                        for row in shape.table.rows[:1000]
                    ]
                })
        slides.append({"slide": slide_number, "elements": elements})
    text = "\n\n".join(
        f"[Slide {slide['slide']}]\n" + "\n".join(
            item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
            for item in slide["elements"]
        )
        for slide in slides
    )
    return {
        "source_url": source_url,
        "document_type": "pptx",
        "title": PurePosixPath(urlsplit(source_url).path).name or "PowerPoint presentation",
        "slides": slides,
        "slide_count": len(slides),
        "text": text[:120000],
        "extraction_method": "python-pptx",
    }


def extract_response(
    content: bytes,
    content_type: str,
    source_url: str,
    plan,
    *,
    html_extractor,
    pdf_extractor,
    response_text: str | None = None,
    image_ocr: bool = False,
    image_ocr_language: str = "eng",
    image_ocr_max_pages: int = 5,
) -> dict[str, Any]:
    """Route a response to a format-specific engine and return a traceable record.

    Engines are selected from declared MIME type, URL extension, and conservative
    file signatures. This is format detection, not an attempt to evade access rules.
    """
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    suffix = _extension(source_url)
    prefix = content[:16].lstrip()

    if mime in {"image/png", "image/jpeg", "image/tiff"} or suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        record = extract_image_document(
            content,
            source_url,
            ocr_enabled=image_ocr,
            ocr_language=image_ocr_language,
            max_pages=image_ocr_max_pages,
        )
        method = "pillow+tesseract" if image_ocr else "pillow"
    elif mime == "application/pdf" or suffix == ".pdf" or content.startswith(b"%PDF-"):
        record = pdf_extractor(content, source_url)
        method = "pdfplumber"
    elif mime in {"text/html", "application/xhtml+xml"} or suffix in {".html", ".htm"} or prefix.lower().startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        html = response_text if response_text is not None else _decode_text(content)
        record = html_extractor(html, source_url, plan.fields, plan.css_selectors)
        method = "beautifulsoup"
    elif mime in {"application/json", "text/json"} or suffix == ".json" or prefix.startswith((b"{", b"[")):
        record = parse_json_document(content, source_url)
        method = "json"
    elif mime in {"application/rss+xml", "application/atom+xml"} or suffix in {".rss", ".atom"}:
        record = parse_feed(content, source_url)
        method = "feedparser-xml"
    elif mime == "text/plain" or suffix == ".txt":
        record = _text_record(content, source_url)
        method = "plain-text"
    elif mime in {"text/csv", "application/csv"} or suffix == ".csv":
        record = _csv_record(content, source_url)
        method = "csv"
    elif mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" or suffix == ".xlsx":
        record = _xlsx_record(content, source_url)
        method = "openpyxl"
    elif mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or suffix == ".docx":
        record = _docx_record(content, source_url)
        method = "python-docx"
    elif mime == "application/vnd.openxmlformats-officedocument.presentationml.presentation" or suffix == ".pptx":
        record = _pptx_record(content, source_url)
        method = "python-pptx"
    elif mime in {"application/xml", "text/xml"} or suffix in {".xml"} or prefix.startswith(b"<?xml"):
        from xml.etree import ElementTree

        root = ElementTree.fromstring(content)
        root_name = root.tag.rsplit("}", 1)[-1].lower()
        if root_name in {"rss", "feed"}:
            record = parse_feed(content, source_url)
            method = "feedparser-xml"
        else:
            values = [" ".join("".join(node.itertext()).split()) for node in root.iter()]
            values = [value for value in values if value]
            record = {
                "source_url": source_url,
                "document_type": "xml",
                "title": root_name,
                "text": "\n".join(values)[:120000],
                "xml_root": root_name,
                "element_count": sum(1 for _ in root.iter()),
            }
            method = "elementtree"
    else:
        raise UnsupportedDocumentType(f"Unsupported content type {mime or 'unknown'} ({suffix or 'no extension'})")

    record["content_type"] = mime or "unknown"
    record["extraction_method"] = record.get("extraction_method", method)
    record["provenance"] = {
        "source_url": source_url,
        "content_type": mime or "unknown",
        "extraction_method": record["extraction_method"],
    }
    return record
