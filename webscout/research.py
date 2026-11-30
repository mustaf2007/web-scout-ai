from __future__ import annotations

import re
from collections import Counter
from typing import Any, Mapping

DEFAULT_LIMITS = {
    "executive_summary": 100,
    "key_finding": 25,
    "source_description": 30,
    "total_narrative": 200,
}


def count_words(text: str) -> int:
    """Count narrative words consistently; punctuation alone is not a word."""
    return len(re.findall(r"\b[\w]+(?:[’'-][\w]+)*\b", str(text or ""), flags=re.UNICODE))


def validate_word_limits(
    sections: Mapping[str, str | list[str]],
    limits: Mapping[str, int] | None = None,
    total_limit: int | None = None,
) -> dict[str, Any]:
    """Validate narrative sections without silently truncating or rewriting them."""
    configured = dict(DEFAULT_LIMITS)
    if limits:
        configured.update({key: int(value) for key, value in limits.items()})
    report: dict[str, Any] = {"sections": {}, "total_words": 0, "total_limit": total_limit, "compliant": True}
    for name, value in sections.items():
        items = value if isinstance(value, list) else [value]
        counts = [count_words(item) for item in items]
        if name == "key_findings" or name.startswith("key_finding"):
            section_limit = configured.get("key_finding")
        else:
            section_limit = configured.get(name)
        compliant = section_limit is None or all(count <= section_limit for count in counts)
        report["sections"][name] = {
            "word_counts": counts,
            "limit": section_limit,
            "compliant": compliant,
        }
        report["total_words"] += sum(counts)
        report["compliant"] = report["compliant"] and compliant
    if total_limit is not None:
        report["total_compliant"] = report["total_words"] <= total_limit
        report["compliant"] = report["compliant"] and report["total_compliant"]
    else:
        report["total_compliant"] = True
    return report


def build_evidence_summary(
    records: list[dict[str, Any]],
    observations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a deterministic evidence-status brief, not generative AI analysis."""
    statuses = Counter(str(item.get("quality_status", "incomplete")) for item in observations)
    unique_sources = {str(item.get("source_url", "")) for item in records if item.get("source_url")}
    summary = (
        f"WebScout collected {len(records)} public source records and extracted {len(observations)} candidate observations. "
        f"{statuses.get('validated', 0)} are marked validated, {statuses.get('needs_review', 0)} need review, "
        f"and {statuses.get('incomplete', 0)} are incomplete. Verify candidate values against source evidence before publication."
    )
    findings = [
        f"The collection contains {len(observations)} candidate observations from {len(unique_sources)} unique source URLs.",
        f"Quality status: {statuses.get('validated', 0)} validated, {statuses.get('needs_review', 0)} need review, and {statuses.get('incomplete', 0)} incomplete.",
    ]
    if not observations:
        findings.append("No statistical observations were extracted from the collected resources.")
    source_description = (
        "Public pages and documents collected from supplied starting URLs; source URLs and available table evidence are retained."
    )
    sections: dict[str, str | list[str]] = {
        "executive_summary": summary,
        "key_findings": findings,
        "source_description": source_description,
    }
    validation = validate_word_limits(sections, total_limit=DEFAULT_LIMITS["total_narrative"])
    if not validation["compliant"]:
        raise ValueError("Generated evidence brief exceeded its configured narrative word limits")
    return {"sections": sections, "validation": validation, "mode": "deterministic_evidence_status"}


REVIEWABLE_FIELDS = ("indicator", "year", "value", "unit", "geography")


def prepare_review_dataset(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create editable review fields while keeping extracted source fields unchanged."""
    reviewed: list[dict[str, Any]] = []
    for observation in observations:
        row = dict(observation)
        for field in REVIEWABLE_FIELDS:
            row[f"reviewed_{field}"] = observation.get(field)
        row["review_decision"] = "unreviewed"
        row["reviewer_note"] = ""
        reviewed.append(row)
    return reviewed
