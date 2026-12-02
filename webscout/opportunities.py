"""Conservative extraction of one structured opportunity from a standalone page.

This complements repeated-card extraction: a detail page can represent one
real opportunity even when it contains no repeated HTML items.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Mapping, Sequence


_DATE = (
    r"(?:"
    r"\d{1,2}\s*(?:st|nd|rd|th)?\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|"
    r"May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)\s*,?\s+\d{4}"
    r"|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+\d{4}"
    r"|\d{4}-\d{2}-\d{2}"
    r")"
)


def _clean(value: object) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _date_iso(value: str) -> str:
    candidate = re.sub(r"(?i)(\d)(st|nd|rd|th)\b", r"\1", value.strip())
    candidate = re.sub(r"(?i)(\d)\s+(st|nd|rd|th)\b", r"\1", candidate)
    for fmt in (
        "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y",
    ):
        try:
            return datetime.strptime(candidate.replace(",", ""), fmt).date().isoformat()
        except ValueError:
            continue
    return value.strip()


def _first_date(patterns: Sequence[str], text: str) -> tuple[str, str]:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            raw = _clean(match.group(1)).rstrip(".,;")
            return _date_iso(raw), match.group(0)
    return "", ""


def _labelled_value(lines: Sequence[str], labels: Sequence[str]) -> tuple[str, str]:
    for line in lines:
        for label in labels:
            match = re.match(rf"(?i)^\s*{re.escape(label)}\s*[:：–—-]\s*(.+?)\s*$", line)
            if match:
                return _clean(match.group(1)), _clean(line)
    return "", ""


def _section_text(segments: Sequence[Mapping[str, object]], starts: Sequence[str],
                  stops: Sequence[str], limit: int = 8000) -> tuple[str, str]:
    collecting = False
    values: list[str] = []
    evidence: list[str] = []
    for segment in segments:
        text = _clean(segment.get("text"))
        if not text:
            continue
        lowered = text.casefold().rstrip(":")
        if any(lowered == marker.casefold() for marker in starts):
            collecting = True
            evidence.append(text)
            continue
        if collecting and any(lowered == marker.casefold() for marker in stops):
            break
        if collecting:
            values.append(text)
            evidence.append(text)
            if sum(len(item) for item in values) >= limit:
                break
    return _clean(" ".join(values))[:limit], " | ".join(evidence)[:limit]


def extract_single_page_opportunity(
    page: Mapping[str, object],
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
) -> dict | None:
    """Build at most one evidence-backed opportunity record from a detail page.

    The extractor requires a plausible opportunity title, substantive page
    content, and independent publication/deadline or labelled metadata signals.
    It never fabricates missing values and keeps the original source warnings.
    """
    source_url = _clean(page.get("source_url"))
    if not source_url:
        return None

    segments_raw = page.get("narrative_segments", [])
    segments = [item for item in segments_raw if isinstance(item, Mapping)] if isinstance(segments_raw, list) else []
    page_text = _clean(page.get("text"))
    segment_texts = [_clean(item.get("text")) for item in segments if _clean(item.get("text"))]
    full_text = page_text or _clean(" ".join(segment_texts))
    if len(full_text) < 180:
        return None

    source_title = _clean(page.get("title") or page.get("source_title"))
    title = source_title
    for separator in (" - QaranJobs.com", " – QaranJobs.com", " | QaranJobs"):
        if separator in title:
            title = title.split(separator, 1)[0].strip()
    if not title and segments:
        title = _clean(segments[0].get("source_section") or segments[0].get("text"))
    if not title:
        return None

    lines = [line.strip() for line in full_text.splitlines() if line.strip()]
    lines.extend(segment_texts)
    # The page title and substantive opportunity language must agree that this
    # is a detail page, not a generic home, category, or navigation page.
    opportunity_signal = re.search(
        r"\b(job description|job requirements|terms of reference|consultancy|"
        r"consultant|employment type|how to apply|project/consultancy title|"
        r"scope of work|qualifications)\b",
        f"{title}\n{full_text}",
        flags=re.I,
    )
    publication_date, publication_evidence = _first_date(
        [rf"\b(?:posted|published|date posted|publication date)\s*(?:on|:|-)?\s*({_DATE})"],
        full_text,
    )
    deadline, deadline_evidence = _first_date(
        [
            rf"\b(?:application\s+)?deadline\s*(?:is|:|-)?\s*({_DATE})",
            rf"\bclosing\s+date\s*(?:is|:|-)?\s*({_DATE})",
            rf"\bapply\s+by\s+({_DATE})",
            rf"\blatest\s+on\s+({_DATE})",
            rf"\bsubmit(?:ted)?\s+(?:your\s+)?application\s+(?:by|before)\s+({_DATE})",
        ],
        full_text,
    )

    aliases = {
        "location": ("location", "project location", "project location(s)", "duty station"),
        "employment_type": ("employment type", "contract type", "job type"),
        "category": ("category", "job category"),
        "sector": ("sector", "industry"),
        "employer": ("employer", "organization", "organisation", "company", "institution", "publisher"),
        "job_title": ("job title", "position", "position title", "project/consultancy title"),
    }
    aliases.update({str(key): tuple(value) for key, value in (schema or {}).items()})
    extracted: dict[str, str] = {}
    field_evidence: dict[str, str] = {}

    for field, names in aliases.items():
        value, evidence = _labelled_value(lines, names)
        if value:
            extracted[field] = value
            field_evidence[field] = evidence

    if publication_date:
        extracted["publication_date"] = publication_date
        field_evidence["publication_date"] = publication_evidence
    if deadline:
        extracted["application_deadline"] = deadline
        field_evidence["application_deadline"] = deadline_evidence

    if "job_title" not in extracted:
        fallback_title = re.split(r"\s+[-–—]\s+", title, maxsplit=1)[0].strip()
        extracted["job_title"] = fallback_title or title
        field_evidence["job_title"] = title

    # Employer is accepted only from an explicit label or a short source
    # heading that visibly names an organisation; no organisation is guessed.
    if not extracted.get("employer"):
        for segment in segments[:30]:
            heading = _clean(segment.get("source_section"))
            candidate = _clean(segment.get("text"))
            for value in (heading, candidate):
                if (
                    value and len(value) <= 100 and value.casefold() != title.casefold()
                    and re.search(
                        r"\b(incorporated|institute|international|organisation|organization|"
                        r"foundation|university|agency|council|bank|association|corps|"
                        r"committee|commission|company|ltd|ngo)\b",
                        value, flags=re.I,
                    )
                ):
                    extracted["employer"] = value
                    field_evidence["employer"] = value
                    break
            if extracted.get("employer"):
                break

        if not extracted.get("employer"):
            for segment in segments[:25]:
                candidate = _clean(segment.get("text"))
                if re.fullmatch(r"[A-Z][A-Z&.]{1,7}", candidate) and candidate.casefold() not in {
                    "home", "jobs", "about", "contact", "apply", "ngo", "usa", "uk",
                }:
                    extracted["employer"] = candidate
                    field_evidence["employer"] = candidate
                    break

    description, description_evidence = _section_text(
        segments,
        starts=("Job Description", "Description", "Background"),
        stops=("Job Requirements", "Requirements", "Qualifications", "How to Apply", "How to apply"),
    )
    if description:
        extracted["description"] = description
        field_evidence["description"] = description_evidence

    qualifications, qualifications_evidence = _section_text(
        segments,
        starts=("Job Requirements", "Requirements", "Qualifications"),
        stops=("How to Apply", "How to apply", "Selection Criteria", "Selection criteria"),
    )
    if qualifications:
        extracted["qualifications"] = qualifications
        field_evidence["qualifications"] = qualifications_evidence

    if not opportunity_signal:
        return None
    signal_count = sum(bool(value) for value in (
        publication_date, deadline, extracted.get("location"),
        extracted.get("employment_type"), extracted.get("category"),
        extracted.get("employer"),
    ))
    if signal_count < 2 and not (
        publication_date and deadline and re.search(r"\b(job description|terms of reference|consultancy)\b", full_text, re.I)
    ):
        return None

    consultancy_evidence = list(dict.fromkeys(
        match.group(0) for match in re.finditer(
            r"\b(consultancy work|individual consultants?|consultant/firm|"
            r"consultant will|consultants? to|terms of reference)\b",
            full_text, flags=re.I,
        )
    ))
    employment_evidence = list(dict.fromkeys(
        match.group(0) for match in re.finditer(
            r"\b(employment type|job description|job requirements|vacancy|"
            r"recruitment|position available)\b",
            full_text, flags=re.I,
        )
    ))
    if consultancy_evidence and not employment_evidence:
        opportunity_type = "consultancy"
        type_evidence = consultancy_evidence
    elif employment_evidence and not consultancy_evidence:
        opportunity_type = "employment"
        type_evidence = employment_evidence
    else:
        # Conflicting or absent type signals are retained for human review.
        opportunity_type = "uncertain"
        type_evidence = consultancy_evidence + employment_evidence

    warnings = page.get("extraction_warnings") or page.get("warnings") or []
    if isinstance(warnings, str):
        warnings = [warnings]
    warnings = [_clean(item) for item in warnings if _clean(item)]
    quality_status = _clean(page.get("quality_status")) or ("needs_review" if warnings else "passed")
    completeness_status = _clean(page.get("completeness_status")) or "unknown"

    evidence_text = full_text[:12000]
    digest = hashlib.sha256((source_url + "|" + title + "|" + evidence_text).encode("utf-8")).hexdigest()
    record = {
        **extracted,
        "record_id": digest[:20],
        "record_type": "opportunity",
        "classification": opportunity_type,
        "opportunity_type": opportunity_type,
        "classification_evidence": type_evidence,
        "field_evidence": field_evidence,
        "source_url": source_url,
        "source_title": source_title or title,
        "evidence_text": evidence_text,
        "evidence_hash": hashlib.sha256(evidence_text.encode("utf-8")).hexdigest(),
        "extraction_method": "single_page_opportunity",
        "extraction_status": "partial" if completeness_status == "partial" else "extracted",
        "quality_status": quality_status,
        "extraction_warnings": warnings,
    }
    return record
