"""Canonical, domain-neutral extraction contracts.

Legacy parser dictionaries remain available; this module adds a stable envelope
without interpreting source values as domain-specific facts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SourceArtifact(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_url: str
    content_type: str = "unknown"
    detected_format: str = "unknown"
    detection_evidence: list[str] = Field(default_factory=list)
    extraction_method: str = "unknown"
    retrieved_at: str | None = None


class TextBlock(BaseModel):
    text: str
    block_type: Literal["paragraph", "heading", "other"] = "other"
    location: dict[str, Any] = Field(default_factory=dict)
    language: str | None = None
    original_text: str | None = None


class ExtractedTable(BaseModel):
    title: str | None = None
    rows: list[list[Any]] = Field(default_factory=list)
    location: dict[str, Any] = Field(default_factory=dict)
    extraction_method: str = "unknown"
    review_required: bool = False


class ExtractedItem(BaseModel):
    record_id: str | None = None
    fields: dict[str, Any] = Field(default_factory=dict)
    evidence: str | None = None
    location: dict[str, Any] = Field(default_factory=dict)
    extraction_method: str = "unknown"
    confidence: float | None = Field(default=None, ge=0, le=1)
    review_required: bool = True


class ExtractionResult(BaseModel):
    """Common output envelope shared by all format adapters."""

    schema_version: str = "1.0"
    source: SourceArtifact
    title: str | None = None
    text: str = ""
    text_blocks: list[TextBlock] = Field(default_factory=list)
    tables: list[ExtractedTable] = Field(default_factory=list)
    records: list[ExtractedItem] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    collection_status: Literal["collected", "failed", "unknown"] = "collected"
    extraction_status: Literal["completed", "completed_with_warnings", "failed"] = "completed"
    completeness_status: Literal["complete", "partial", "failed", "unknown"] = "unknown"
    validation_status: Literal["not_validated", "passed", "needs_review", "failed"] = "not_validated"
    human_review_status: Literal["not_reviewed", "approved", "rejected"] = "not_reviewed"
    is_truncated: bool = False
    warnings: list[str] = Field(default_factory=list)
    quality_checks: list[dict[str, Any]] = Field(default_factory=list)

    @classmethod
    def from_legacy_record(
        cls,
        record: dict[str, Any],
        *,
        content_type: str = "unknown",
        detection_evidence: list[str] | None = None,
    ) -> "ExtractionResult":
        source_url = str(record.get("source_url") or "")
        document_type = str(record.get("document_type") or "unknown")
        method = str(record.get("extraction_method") or "unknown")
        text = str(record.get("text") or "")
        blocks: list[TextBlock] = []
        for item in record.get("narrative_segments", []) or []:
            if isinstance(item, dict) and str(item.get("text", "")).strip():
                location = {
                    key: item[key] for key in (
                        "source_page", "source_paragraph", "source_line",
                        "source_line_end", "source_section", "slide", "sheet"
                    ) if key in item
                }
                blocks.append(TextBlock(
                    text=str(item["text"]),
                    block_type="paragraph",
                    location=location,
                    original_text=str(item["text"]),
                ))
        if not blocks and text.strip():
            blocks.append(TextBlock(text=text, block_type="other", original_text=text))

        tables: list[ExtractedTable] = []
        raw_tables = record.get("tables", []) or []
        if isinstance(raw_tables, list):
            for index, table in enumerate(raw_tables):
                if isinstance(table, list):
                    tables.append(ExtractedTable(
                        title=(record.get("table_titles") or [None] * (index + 1))[index]
                        if index < len(record.get("table_titles") or []) else None,
                        rows=table,
                        location={"table_index": index + 1},
                        extraction_method=method,
                        review_required=document_type in {"pdf", "image"},
                    ))
                elif isinstance(table, dict) and isinstance(table.get("rows"), list):
                    tables.append(ExtractedTable(
                        title=str(table.get("title") or "") or None,
                        rows=table["rows"],
                        location={"table_index": index + 1},
                        extraction_method=method,
                    ))
        for sheet_index, sheet in enumerate(record.get("sheets", []) or [], start=1):
            if isinstance(sheet, dict) and isinstance(sheet.get("rows"), list):
                tables.append(ExtractedTable(
                    title=str(sheet.get("title") or f"Sheet {sheet_index}"),
                    rows=sheet["rows"],
                    location={"sheet": sheet.get("title"), "sheet_index": sheet_index},
                    extraction_method=method,
                ))
        for slide in record.get("slides", []) or []:
            if not isinstance(slide, dict):
                continue
            for element_index, element in enumerate(slide.get("elements", []) or [], start=1):
                if isinstance(element, dict) and isinstance(element.get("table"), list):
                    tables.append(ExtractedTable(
                        title=f"Slide {slide.get('slide')} table",
                        rows=element["table"],
                        location={"slide": slide.get("slide"), "element_index": element_index},
                        extraction_method=method,
                    ))

        links = record.get("links", []) or []
        if not isinstance(links, list):
            links = []
        reserved = {
            "source_url", "document_type", "title", "text", "tables",
            "narrative_segments", "links", "provenance", "extraction_status",
            "completeness_status", "is_truncated", "extraction_warnings",
        }
        metadata = {key: value for key, value in record.items() if key not in reserved}
        raw_extraction_status = record.get("extraction_status", "completed")
        extraction_status = (
            raw_extraction_status
            if raw_extraction_status in {"completed", "completed_with_warnings", "failed"}
            else "completed_with_warnings"
        )
        raw_completeness = record.get("completeness_status", "unknown")
        completeness_status = (
            raw_completeness
            if raw_completeness in {"complete", "partial", "failed", "unknown"}
            else "unknown"
        )
        raw_warnings = record.get("extraction_warnings", []) or []
        warnings = [str(item) for item in raw_warnings] if isinstance(raw_warnings, list) else [str(raw_warnings)]
        if extraction_status != raw_extraction_status:
            warnings.append(f"Unrecognized legacy extraction status preserved as metadata: {raw_extraction_status!r}")
        if completeness_status != raw_completeness:
            warnings.append(f"Unrecognized legacy completeness status preserved as metadata: {raw_completeness!r}")
        return cls(
            source=SourceArtifact(
                source_url=source_url,
                content_type=content_type or "unknown",
                detected_format=document_type,
                detection_evidence=list(detection_evidence or []),
                extraction_method=method,
            ),
            title=str(record.get("title") or "") or None,
            text=text,
            text_blocks=blocks,
            tables=tables,
            links=links,
            metadata=metadata,
            extraction_status=extraction_status,
            completeness_status=completeness_status,
            is_truncated=bool(record.get("is_truncated", False)),
            warnings=warnings,
        )
