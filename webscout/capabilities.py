"""Capability registry for implemented WebScout extraction adapters."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class FormatCapability:
    format_id: str
    label: str
    extensions: tuple[str, ...]
    mime_types: tuple[str, ...]
    adapter: str
    optional: bool = False
    experimental: bool = False
    limitations: tuple[str, ...] = ()


_CAPABILITIES = (
    FormatCapability("html", "HTML / XHTML", (".html", ".htm"), ("text/html", "application/xhtml+xml"), "beautifulsoup"),
    FormatCapability("pdf", "PDF", (".pdf",), ("application/pdf",), "pdfplumber", limitations=("Complex table layouts may require review.",)),
    FormatCapability("image", "PNG / JPEG / TIFF", (".png", ".jpg", ".jpeg", ".tif", ".tiff"), ("image/png", "image/jpeg", "image/tiff"), "pillow", optional=True),
    FormatCapability("csv", "CSV", (".csv",), ("text/csv", "application/csv"), "csv"),
    FormatCapability("xlsx", "Excel workbook", (".xlsx",), ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",), "openpyxl"),
    FormatCapability("docx", "Word document", (".docx",), ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",), "python-docx"),
    FormatCapability("pptx", "PowerPoint presentation", (".pptx",), ("application/vnd.openxmlformats-officedocument.presentationml.presentation",), "python-pptx"),
    FormatCapability("json", "JSON", (".json",), ("application/json", "text/json"), "json"),
    FormatCapability("xml", "XML", (".xml",), ("application/xml", "text/xml"), "elementtree"),
    FormatCapability("rss_atom", "RSS / Atom", (".rss", ".atom"), ("application/rss+xml", "application/atom+xml"), "feedparser-xml"),
    FormatCapability("txt", "Plain text", (".txt",), ("text/plain",), "plain-text"),
    FormatCapability("markdown", "Markdown", (".md", ".markdown"), ("text/markdown", "text/x-markdown", "application/markdown"), "markdown"),
)


def list_capabilities() -> list[dict]:
    """Return a serializable snapshot of implemented adapters and their limits."""
    return [asdict(item) for item in _CAPABILITIES]


def get_capability(format_id: str) -> FormatCapability | None:
    return next((item for item in _CAPABILITIES if item.format_id == format_id), None)
