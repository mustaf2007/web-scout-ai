"""Schema-aware normalization for nested public JSON APIs.

Generic JSON collections remain generic records. Statistical observations are
created only when a recognized schema supplies indicator, geography, period
and value context. The World Bank v2 response is the first explicit adapter.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit


DEFAULT_MAX_BYTES = 10_000_000
DEFAULT_MAX_RECORDS = 20_000


def _evidence(value: Any) -> tuple[str, str]:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return raw[:20_000], hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _walk_collections(value: Any, *, depth: int = 0, path: str = "$"):
    if depth > 12:
        return
    if isinstance(value, list):
        objects = [item for item in value if isinstance(item, dict)]
        if objects:
            yield path, objects
        for index, item in enumerate(value):
            if isinstance(item, (dict, list)):
                yield from _walk_collections(item, depth=depth + 1, path=f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                yield from _walk_collections(child, depth=depth + 1, path=f"{path}.{key}")


def _world_bank_parts(payload: Any, source_url: str):
    if not isinstance(payload, list) or len(payload) < 2:
        return None
    metadata, observations = payload[0], payload[1]
    if not isinstance(metadata, dict) or not isinstance(observations, list):
        return None
    if not any(key in metadata for key in ("page", "pages", "per_page", "total")):
        return None
    if observations and not all(
        isinstance(item, dict) and {"date", "value"}.issubset(item)
        for item in observations
    ):
        return None
    if not observations:
        parsed = urlsplit(source_url)
        if parsed.hostname != "api.worldbank.org" or not parsed.path.startswith("/v2/"):
            return None
        return metadata, observations
    sample = observations[0]
    if not isinstance(sample.get("indicator"), dict) or not isinstance(sample.get("country"), dict):
        return None
    return metadata, observations


def _as_number(value: Any) -> float | int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            number = float(raw)
        except ValueError:
            return None
        if not math.isfinite(number):
            return None
        return int(number) if number.is_integer() else number
    return None


def _pagination(metadata: Any, source_url: str) -> dict[str, Any]:
    parsed = parse_qs(urlsplit(source_url).query)
    if not isinstance(metadata, dict):
        return {
            "page": None, "pages": None, "per_page": None, "total": None,
            "has_more": None, "next_page": None,
        }
    page = metadata.get("page")
    pages = metadata.get("pages")
    try:
        page_number = int(page) if page is not None else None
        page_count = int(pages) if pages is not None else None
    except (TypeError, ValueError):
        page_number, page_count = None, None
    has_more = page_number < page_count if page_number is not None and page_count is not None else None
    return {
        "page": page_number,
        "pages": page_count,
        "per_page": metadata.get("per_page"),
        "total": metadata.get("total"),
        "has_more": has_more,
        "next_page": page_number + 1 if has_more else None,
        "requested_page": parsed.get("page", [None])[0],
    }


def _generic_metadata_and_pagination(payload: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Detect common metadata and pagination conventions without assuming one API."""
    metadata: dict[str, Any] = {}
    pagination_source: dict[str, Any] = {}

    def visit(value: Any, depth: int = 0):
        nonlocal metadata, pagination_source
        if depth > 8 or not isinstance(value, dict):
            return
        for key in ("meta", "metadata", "pagination"):
            candidate = value.get(key)
            if isinstance(candidate, dict):
                metadata = dict(candidate)
                pagination_source = dict(candidate)
                break
        if not pagination_source and any(
            key in value for key in ("page", "pages", "per_page", "total", "next", "next_page", "has_more")
        ):
            pagination_source = dict(value)
        for child in value.values():
            if isinstance(child, dict) and not pagination_source:
                visit(child, depth + 1)

    visit(payload)
    if not pagination_source:
        return metadata, {}
    page = pagination_source.get("page", pagination_source.get("current_page"))
    pages = pagination_source.get("pages", pagination_source.get("total_pages"))
    next_value = pagination_source.get("next", pagination_source.get("next_page", pagination_source.get("nextPage")))
    has_more = pagination_source.get("has_more", pagination_source.get("hasNextPage"))
    if has_more is None and isinstance(next_value, (str, int)):
        has_more = bool(next_value)
    try:
        page_number = int(page) if page is not None else None
        page_count = int(pages) if pages is not None else None
    except (TypeError, ValueError):
        page_number, page_count = None, None
    if has_more is None and page_number is not None and page_count is not None:
        has_more = page_number < page_count
    return metadata, {
        "page": page_number,
        "pages": page_count,
        "per_page": pagination_source.get("per_page", pagination_source.get("limit")),
        "total": pagination_source.get("total", pagination_source.get("total_count")),
        "has_more": bool(has_more) if has_more is not None else None,
        "next_page": page_number + 1 if has_more and page_number is not None else None,
        "next": next_value,
    }


def _world_bank_observations(
    metadata: dict[str, Any],
    rows: list[Any],
    source_url: str,
    max_records: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    output: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen: Counter[tuple[str, str, str]] = Counter()
    if len(rows) > max_records:
        warnings.append(f"Observation limit reached: normalized first {max_records} of {len(rows)} source rows")
    for index, item in enumerate(rows[:max_records]):
        indicator = item.get("indicator") if isinstance(item.get("indicator"), dict) else {}
        country = item.get("country") if isinstance(item.get("country"), dict) else {}
        year_raw = item.get("date")
        year_match = re.fullmatch(r"\d{4}", str(year_raw or "").strip())
        year = int(year_match.group(0)) if year_match else None
        indicator_code = item.get("indicator", {}).get("id") if isinstance(item.get("indicator"), dict) else None
        country_code = item.get("countryiso3code") or (
            item.get("country", {}).get("id") if isinstance(item.get("country"), dict) else None
        )
        raw_value = item.get("value")
        numeric_value = _as_number(raw_value)
        evidence_text, evidence_hash = _evidence(item)
        key = (str(country_code or ""), str(indicator_code or ""), str(year_raw or ""))
        seen[key] += 1
        row_warnings: list[str] = []
        if not indicator_code:
            row_warnings.append("Indicator identifier is missing from the source observation")
        if not country_code:
            row_warnings.append("Country identifier is missing from the source observation")
        if year is None:
            row_warnings.append("Observation date is missing or is not a four-digit year")
        if raw_value is None:
            row_warnings.append("Source observation value is null; no value was imputed")
        elif numeric_value is None:
            row_warnings.append("Source value is not numeric; original value retained")
        if seen[key] > 1:
            row_warnings.append("Duplicate country-indicator-year key retained for manual review")
        output.append({
            "indicator": indicator.get("value") or indicator_code or "Unknown indicator",
            "indicator_code": indicator_code,
            "country": country.get("value") or country_code or "Unknown country",
            "country_code": country_code,
            "geography": country.get("value") or country_code,
            "year": year,
            "source_year": year_raw,
            "value": numeric_value,
            "source_value": raw_value,
            "unit": item.get("unit"),
            "observation_status": item.get("obs_status"),
            "decimal": item.get("decimal"),
            "source_url": source_url,
            "source_title": "World Bank Indicators API",
            "source_provider": "World Bank",
            "source_database_id": metadata.get("sourceid") or metadata.get("sourceId"),
            "source_last_updated": metadata.get("lastupdated") or metadata.get("last_updated"),
            "source_api_page": metadata.get("page"),
            "source_api_pages": metadata.get("pages"),
            "source_page": None,
            "source_page_type": "json_api",
            "source_record_index": index,
            "source_evidence": item,
            "evidence": evidence_text,
            "evidence_hash": evidence_hash,
            "quality_status": "incomplete" if year is None or raw_value is None or not indicator_code or not country_code else "needs_review",
            "quality_warnings": row_warnings + (
                ["Unit field is not supplied by the source record"] if "unit" not in item or item.get("unit") is None else []
            ),
            "extraction_method": "world_bank_api",
            "pagination": _pagination(metadata, source_url),
        })
    return output, warnings



def flag_duplicate_observations(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copied observations with duplicate country/indicator/year keys flagged."""
    counts: Counter[tuple[str, str, str]] = Counter()
    output: list[dict[str, Any]] = []
    for observation in observations:
        row = dict(observation)
        warnings = list(row.get("quality_warnings") or [])
        key_parts = (row.get("country_code"), row.get("indicator_code"), row.get("year"))
        if all(value not in (None, "") for value in key_parts):
            key = tuple(str(value) for value in key_parts)
            counts[key] += 1
            if counts[key] > 1 and not any("Duplicate country-indicator-year" in item for item in warnings):
                warnings.append("Duplicate country-indicator-year key across collected API pages; source row retained for manual review")
                if row.get("quality_status") == "validated":
                    row["quality_status"] = "needs_review"
        row["quality_warnings"] = warnings
        output.append(row)
    return output


def normalize_json_payload(
    payload: Any,
    source_url: str,
    *,
    field_mapping: Mapping[str, str] | None = None,
    retrieval_metadata: Mapping[str, Any] | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_records: int = DEFAULT_MAX_RECORDS,
) -> dict[str, Any]:
    """Normalize nested JSON conservatively while preserving raw evidence.

    Generic collections are exposed as raw object records; they are not
    automatically promoted to statistics. field_mapping maps output names to
    dotted source paths for callers with a documented API schema.
    """
    if max_bytes < 1 or max_records < 1:
        raise ValueError("max_bytes and max_records must be positive")
    if isinstance(payload, (str, bytes, bytearray)):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError, UnicodeDecodeError) as exc:
            return {
                "normalization_status": "invalid", "normalization_method": "generic_json",
                "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
                "statistical_observations": [], "metadata": {}, "pagination": {},
                "missing_value_count": 0, "warnings": [f"Invalid JSON: {exc}"],
            }
    try:
        raw_json = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        return {
            "normalization_status": "invalid", "normalization_method": "generic_json",
            "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
            "statistical_observations": [], "metadata": {}, "pagination": {},
            "missing_value_count": 0, "warnings": [f"JSON serialization failed: {exc}"],
        }
    if len(raw_json.encode("utf-8")) > max_bytes:
        return {
            "normalization_status": "limited", "normalization_method": "generic_json",
            "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
            "statistical_observations": [], "metadata": {}, "pagination": {},
            "missing_value_count": 0, "warnings": [f"JSON payload exceeds normalization limit ({max_bytes} bytes)"],
        }

    wb = _world_bank_parts(payload, source_url)
    warnings: list[str] = []
    normalized: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    metadata: dict[str, Any] = {}
    pagination: dict[str, Any] = {}

    if wb is not None:
        metadata, rows = wb
        observations, warnings = _world_bank_observations(metadata, rows, source_url, max_records)
        normalized = [
            {
                "record_type": "statistical_observation",
                "source_url": row["source_url"],
                "evidence_hash": row["evidence_hash"],
                "evidence": row["evidence"],
                "fields": {
                    "country": row["country"], "country_code": row["country_code"],
                    "indicator": row["indicator"], "indicator_code": row["indicator_code"],
                    "year": row["year"], "value": row["value"], "unit": row["unit"],
                    "observation_status": row["observation_status"], "decimal": row["decimal"],
                    "source_provider": row["source_provider"],
                    "source_database_id": row["source_database_id"],
                    "source_last_updated": row["source_last_updated"],
                },
            }
            for row in observations
        ]
        pagination = _pagination(metadata, source_url)
        missing_count = sum(row.get("source_value") is None for row in observations)
        method = "world_bank_api"
    else:
        examined = 0
        for path, items in _walk_collections(payload):
            for item in items:
                examined += 1
                if examined > max_records:
                    warnings.append(f"Generic JSON record limit reached ({max_records}); remaining objects were not normalized")
                    break
                flat: dict[str, Any] = {}
                def flatten(value: Any, prefix: str = "", depth: int = 0):
                    if depth > 8:
                        return
                    if isinstance(value, dict):
                        for key, child in value.items():
                            flatten(child, f"{prefix}.{key}" if prefix else str(key), depth + 1)
                    elif isinstance(value, list):
                        return
                    else:
                        flat[prefix] = value
                flatten(item)
                mapped = {}
                for output_field, source_path in (field_mapping or {}).items():
                    if source_path in flat:
                        mapped[output_field] = flat[source_path]
                evidence, digest = _evidence(item)
                normalized.append({
                    "record_type": "raw_json_record", "collection_path": path,
                    "source_url": source_url, "fields": flat, "mapped_fields": mapped,
                    "evidence": evidence, "evidence_hash": digest,
                })
            if examined > max_records:
                break
        missing_count = sum(
            value is None for record in normalized for value in record.get("fields", {}).values()
        )
        metadata, pagination = _generic_metadata_and_pagination(payload)
        method = "generic_json"
        if not normalized:
            warnings.append("No nested arrays of JSON objects were found; raw JSON remains available without inferred records")

    return {
        "normalization_status": "complete" if not warnings else "complete_with_warnings",
        "normalization_method": method,
        "source_url": source_url,
        "retrieval_metadata": dict(retrieval_metadata or {}),
        "raw_record_count": len(observations) if wb is not None else len(normalized),
        "normalized_records": normalized,
        "statistical_observations": observations,
        "metadata": metadata,
        "pagination": pagination,
        "missing_value_count": missing_count,
        "warnings": warnings,
    }
