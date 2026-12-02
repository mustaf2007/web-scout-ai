"""Reusable research-record classification, deduplication and coverage helpers.

These deterministic helpers are intentionally transparent. They do not invent
missing dates or silently merge records with insufficient identity evidence.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit


_DATE_PATTERNS = (
    re.compile(r"(?<!\d)((?:19|20|21)\d{2})[-_/](0?[1-9]|1[0-2])[-_/](0?[1-9]|[12]\d|3[01])(?!\d)"),
    re.compile(r"/((?:19|20|21)\d{2})/(0?[1-9]|1[0-2])/(0?[1-9]|[12]\d|3[01])(?:/|$)"),
)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return " ".join(_text(item) for item in value)
    if isinstance(value, Mapping):
        return " ".join(_text(item) for item in value.values())
    return str(value)


def infer_metadata_publication_date(record: Mapping[str, Any]) -> str | None:
    """Return a publication date only from explicitly publication-labelled fields."""
    for key in (
        "publication_date", "published_date", "published", "published_at",
        "date_published", "posted_date", "date_posted", "published_on",
    ):
        value = _text(record.get(key)).strip()
        if not value:
            continue
        match = re.search(r"((?:19|20|21)\d{2})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])", value)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
            except ValueError:
                pass
    return None


def infer_url_date_evidence(record: Mapping[str, Any]) -> str | None:
    """Return a full date-shaped URL path value as unverified date evidence."""
    url = _text(record.get("source_url") or record.get("url"))
    path = urlsplit(url).path
    for pattern in _DATE_PATTERNS:
        match = pattern.search(path)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
            except ValueError:
                continue
    return None


def infer_publication_date(record: Mapping[str, Any]) -> str | None:
    """Return publication metadata, falling back to unverified URL date evidence.

    Use infer_metadata_publication_date when verified metadata-only dates are
    required. A date-shaped URL path is useful evidence, but is not proof of
    the publisher's publication date.
    """
    return infer_metadata_publication_date(record) or infer_url_date_evidence(record)

def classify_research_record(
    record: Mapping[str, Any],
    *,
    include_terms: Iterable[str],
    exclude_terms: Iterable[str] = (),
) -> dict[str, Any]:
    """Classify with auditable lexical rules: relevant, excluded or uncertain."""
    title = _text(record.get("title") or record.get("job_title") or record.get("name") or record.get("headline"))
    content = " ".join(_text(record.get(key)) for key in (
        "description", "text", "content", "evidence_text", "body_text", "source_text", "narrative_segments", "headings"
    ))
    corpus = f" {title} {content} ".casefold()
    def matches(terms: Iterable[str]) -> list[str]:
        found = []
        for term in terms:
            normalized = str(term).strip()
            if normalized and re.search(r"(?<!\w)" + re.escape(normalized.casefold()) + r"(?!\w)", corpus):
                found.append(normalized)
        return list(dict.fromkeys(found))
    included = matches(include_terms)
    excluded = matches(exclude_terms)
    if excluded:
        status = "excluded"
        reason = "One or more configured exclusion terms matched."
    elif included:
        status = "relevant"
        reason = "At least one configured inclusion term matched."
    else:
        status = "uncertain"
        reason = "No configured inclusion or exclusion terms matched; manual review is needed."
    return {
        **dict(record),
        "classification_status": status,
        "classification_evidence": {
            "include_matches": included,
            "exclude_matches": excluded,
            "reason": reason,
        },
    }


def _canonical_url(value: Any) -> str:
    raw = _text(value).strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        return raw
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def _norm(value: Any) -> str:
    return " ".join(_text(value).casefold().split())


def deduplicate_research_records(
    records: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deduplicate by canonical URL, then title/employer/date; retain audit trail."""
    kept: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    seen_urls: dict[str, int] = {}
    seen_identity: dict[tuple[str, str, str], int] = {}
    for index, source in enumerate(records):
        row = dict(source)
        url = _canonical_url(row.get("source_url") or row.get("url"))
        identity = (
            _norm(row.get("title") or row.get("job_title")),
            _norm(row.get("employer") or row.get("organisation") or row.get("organization") or row.get("company")),
            _norm(infer_publication_date(row) or row.get("publication_date")),
        )
        duplicate_of = None
        if url and url in seen_urls:
            duplicate_of = seen_urls[url]
        elif all(identity) and identity in seen_identity:
            duplicate_of = seen_identity[identity]
        if duplicate_of is not None:
            duplicates.append({
                "record_index": index,
                "duplicate_of_index": duplicate_of,
                "source_url": url or _text(row.get("source_url") or row.get("url")),
                "deduplication_method": "canonical_url" if url and url in seen_urls else "title_employer_date",
            })
            continue
        kept_index = len(kept)
        kept.append(row)
        if url:
            seen_urls[url] = index
        if all(identity):
            seen_identity[identity] = index
    return kept, duplicates


def build_coverage_report(
    records: Iterable[Mapping[str, Any]],
    *,
    years: Iterable[int] = (),
) -> dict[str, Any]:
    """Summarize observed record coverage; never imply undiscovered-source coverage."""
    rows = [dict(row) for row in records]
    requested_years = sorted(set(int(year) for year in years))
    publication_counts: Counter[str] = Counter()
    url_evidence_counts: Counter[str] = Counter()
    unknown_publication_dates = 0
    unknown_url_dates = 0
    for row in rows:
        published = infer_metadata_publication_date(row)
        url_evidence = infer_url_date_evidence(row)
        if published:
            publication_counts[published[:4]] += 1
        else:
            unknown_publication_dates += 1
        if url_evidence:
            url_evidence_counts[url_evidence[:4]] += 1
        else:
            unknown_url_dates += 1
    year_keys = [str(year) for year in requested_years]
    return {
        "record_count": len(rows),
        "records_by_publication_year": {year: publication_counts.get(year, 0) for year in year_keys}
            if year_keys else dict(sorted(publication_counts.items())),
        "observed_publication_year_counts": dict(sorted(publication_counts.items())),
        "url_date_evidence_by_year": {year: url_evidence_counts.get(year, 0) for year in year_keys}
            if year_keys else dict(sorted(url_evidence_counts.items())),
        "observed_url_date_evidence_year_counts": dict(sorted(url_evidence_counts.items())),
        "records_with_unknown_publication_date": unknown_publication_dates,
        "records_with_unknown_url_date_evidence": unknown_url_dates,
        "classification_counts": dict(sorted(Counter(
            str(row.get("classification_status") or "not_classified") for row in rows
        ).items())),
        "quality_counts": dict(sorted(Counter(
            str(row.get("quality_status") or "not_assessed") for row in rows
        ).items())),
        "scope_note": "Counts describe records actually collected; they do not measure undiscovered URLs or total source coverage.",
    }

def _url_date_period(url: str) -> tuple[date, date, str] | None:
    """Read explicit YYYY, YYYY/MM or YYYY/MM/DD date evidence from a URL path."""
    path = urlsplit(url).path
    match = re.search(r"/((?:19|20|21)\d{2})(?:/(0?[1-9]|1[0-2]))?(?:/(0?[1-9]|[12]\d|3[01]))?(?:/|$)", path)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2)) if match.group(2) else None
    day = int(match.group(3)) if match.group(3) else None
    try:
        if month is None:
            return date(year, 1, 1), date(year, 12, 31), "year"
        if day is None:
            from calendar import monthrange
            return date(year, month, 1), date(year, month, monthrange(year, month)[1]), "month"
        point = date(year, month, day)
        return point, point, "day"
    except ValueError:
        return None


def prioritize_urls_by_date(
    urls: Iterable[str],
    *,
    start_date: str,
    end_date: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Prioritize date-scoped URL paths while retaining unknown-date candidates.

    YYYY, YYYY/MM and YYYY/MM/DD path segments are treated as date *period
    evidence*, not verified publication dates. Periods overlapping the requested
    window rank first, unknown dates second, and non-overlapping periods last.
    """
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    unique = list(dict.fromkeys(str(url) for url in urls))
    ranked: list[tuple[int, int, str]] = []
    diagnostics: list[dict[str, Any]] = []
    for index, url in enumerate(unique):
        period = _url_date_period(url)
        if period is None:
            bucket = 1
            status = "unknown_date"
            period_start = period_end = precision = None
        else:
            period_start, period_end, precision = period
            if period_start <= end and period_end >= start:
                bucket = 0
                status = "in_window"
            else:
                bucket = 2
                status = "outside_window"
        ranked.append((bucket, index, url))
        diagnostics.append({
            "url": url,
            "url_date_period_start": period_start.isoformat() if period_start else None,
            "url_date_period_end": period_end.isoformat() if period_end else None,
            "url_date_precision": precision,
            "date_scope": status,
            "original_order": index,
        })
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in ranked], diagnostics

def extract_requested_year_window(goal: str) -> tuple[str, str] | None:
    """Extract one explicit year range from a research goal, without guessing."""
    match = re.search(
        r"\b((?:19|20|21)\d{2})\s*(?:-|–|—|to|through|until)\s*((?:19|20|21)\d{2})\b",
        str(goal),
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    first, last = int(match.group(1)), int(match.group(2))
    if last < first:
        first, last = last, first
    return f"{first:04d}-01-01", f"{last:04d}-12-31"

def analyze_research_records(
    records: Iterable[Mapping[str, Any]],
    *,
    include_terms: Iterable[str] = (),
    exclude_terms: Iterable[str] = (),
    years: Iterable[int] = (),
) -> dict[str, Any]:
    """Annotate records and report duplicate candidates without deleting source rows.

    This is the safe application-facing integration: classification is opt-in,
    duplicate candidates remain visible, and coverage describes observed rows.
    """
    rows = [dict(row) for row in records]
    include = [str(term).strip() for term in include_terms if str(term).strip()]
    exclude = [str(term).strip() for term in exclude_terms if str(term).strip()]
    classified = []
    for row in rows:
        if include or exclude:
            classified.append(classify_research_record(
                row, include_terms=include, exclude_terms=exclude
            ))
        else:
            classified.append({
                **row,
                "classification_status": "not_classified",
                "classification_evidence": {
                    "include_matches": [],
                    "exclude_matches": [],
                    "reason": "No classification rules were configured.",
                },
            })
    _deduplicated, duplicates = deduplicate_research_records(classified)
    duplicate_indices = {item["record_index"]: item for item in duplicates}
    annotated = []
    for index, row in enumerate(classified):
        duplicate = duplicate_indices.get(index)
        annotated.append({
            **row,
            "duplicate_candidate": duplicate is not None,
            "duplicate_evidence": duplicate,
        })
    return {
        "records": annotated,
        "duplicate_candidates": duplicates,
        "coverage": build_coverage_report(annotated, years=years),
        "classification_configured": bool(include or exclude),
    }

