"""Shared quality gates for extraction records and collection runs."""
from __future__ import annotations
from collections import Counter
from typing import Any, Iterable, Mapping

_PROTECTED_CONTENT_MARKERS = (
    "content is protected",
    "copying of this content is not allowed",
    "you do not have permission to access this content",
)

def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return " ".join(_as_text(item) for item in value)
    if isinstance(value, Mapping):
        return " ".join(_as_text(item) for item in value.values())
    return str(value)

def validate_extraction_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Return a quality-enriched copy; original extracted values are preserved."""
    result = dict(record)
    warnings = result.get("extraction_warnings", [])
    if not isinstance(warnings, list):
        warnings = [f"Invalid extraction_warnings value of type {type(warnings).__name__}."]
    else:
        warnings = [str(item) for item in warnings if str(item).strip()]
    checks: list[dict[str, str]] = []
    source_url = str(result.get("source_url") or "").strip()
    if source_url:
        checks.append({"check": "source_url_present", "status": "passed"})
    else:
        checks.append({"check": "source_url_present", "status": "failed"})
        warnings.append("Source URL is missing; provenance cannot be verified.")
    completeness = str(result.get("completeness_status") or "unknown").lower()
    if completeness not in {"complete", "partial", "failed", "unknown"}:
        warnings.append(f"Unrecognized completeness_status value: {completeness}.")
        completeness = "unknown"
    if result.get("is_truncated") is True and completeness == "complete":
        completeness = "partial"
        warnings.append("Record was marked truncated but completeness_status was complete.")
    if warnings and completeness == "complete":
        completeness = "partial"
    searchable_content = " ".join(
        _as_text(result.get(key, ""))
        for key in ("text", "description", "narrative_segments", "content")
    ).lower()
    if searchable_content and any(marker in searchable_content for marker in _PROTECTED_CONTENT_MARKERS):
        warning = "Source content contains a content-protection or access-denial marker; substantive extraction requires review."
        if warning not in warnings:
            warnings.append(warning)
        completeness = "partial"
        checks.append({"check": "content_access", "status": "review_required"})
    else:
        checks.append({"check": "content_access", "status": "not_flagged"})

    # An HTTP success or page title alone is not evidence of a substantive HTML extraction.
    # Keep completeness metadata intact but prevent a false automated pass.
    if str(result.get("document_type") or "").lower() == "html":
        body_text = " ".join(_as_text(result.get(key, "")) for key in (
            "text", "description", "narrative_segments", "content"
        )).strip()
        if len(body_text) < 80:
            warning = "HTML extraction contains insufficient substantive body text for automated validation."
            if warning not in warnings:
                warnings.append(warning)
            checks.append({"check": "substantive_content", "status": "review_required"})
        else:
            checks.append({"check": "substantive_content", "status": "passed"})
    result["completeness_status"] = completeness
    result["extraction_warnings"] = list(dict.fromkeys(warnings))
    result["quality_checks"] = checks
    result["quality_status"] = (
        "needs_review" if completeness != "complete" or result["extraction_warnings"]
        or any(item["status"] == "failed" for item in checks) else "passed"
    )
    return result

def summarize_collection_quality(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize fetched source records; do not conflate them with extracted items."""
    rows = [dict(record) for record in records]
    quality_counts = Counter(str(row.get("quality_status") or "not_assessed") for row in rows)
    completeness_counts = Counter(str(row.get("completeness_status") or "unknown") for row in rows)
    document_counts = Counter(str(row.get("document_type") or "unknown") for row in rows)
    return {
        "source_records": len(rows),
        "quality_status_counts": dict(sorted(quality_counts.items())),
        "completeness_status_counts": dict(sorted(completeness_counts.items())),
        "document_type_counts": dict(sorted(document_counts.items())),
        "records_missing_source_url": sum(not str(row.get("source_url") or "").strip() for row in rows),
        "records_with_warnings": sum(bool(row.get("extraction_warnings")) for row in rows),
        "truncated_records": sum(row.get("is_truncated") is True for row in rows),
    }
