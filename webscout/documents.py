from __future__ import annotations

from io import BytesIO
from typing import Any

from .statistics import extract_statistical_observations


def extract_pdf_document(content: bytes, source_url: str, max_pages: int = 100) -> dict[str, Any]:
    """Extract text and tables from a public PDF without executing embedded content."""
    import pdfplumber

    page_text: list[dict[str, Any]] = []
    pdf_tables: list[dict[str, Any]] = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        metadata = pdf.metadata or {}
        total_page_count = len(pdf.pages)
        pages = pdf.pages[:max_pages]
        for page_number, page in enumerate(pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                page_text.append({"page": page_number, "text": text[:12000]})
            try:
                tables = page.extract_tables() or []
            except Exception:
                tables = []
            for table_index, table in enumerate(tables[:20]):
                rows = [[str(cell or "").strip() for cell in (row or [])] for row in table]
                if any(any(cell for cell in row) for row in rows):
                    pdf_tables.append({"page": page_number, "table_index": table_index, "title": "", "rows": rows})

    observations = []
    for table_item in pdf_tables:
        observations.extend(
            extract_statistical_observations(
                [table_item["rows"]], source_url, source_page=table_item["page"],
                table_titles=[title or table_item["title"]],\n                table_indices=[table_item["table_index"]],
            )
        )

    combined_text = "\n\n".join(
        f"[Page {item['page']}]\n{item['text']}" for item in page_text
    )
    title = str(metadata.get("Title") or "").strip()
    return {
        "source_url": source_url,
        "document_type": "pdf",
        "title": title,
        "description": "",
        "headings": [],
        "text": combined_text[:120000],
        "page_count": total_page_count,
        "pages_processed": len(pages),
        "pdf_tables": pdf_tables[:200],
        "statistical_observations": observations[:5000],
        "pdf_pages_with_text": len(page_text),
    }
