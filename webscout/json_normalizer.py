"""Schema-aware normalization for nested public JSON APIs.

Generic JSON collections remain generic records. Statistical observations are
created only when a recognized schema supplies indicator, geography, period
and value context. The World Bank v2 response is the first explicit adapter.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from decimal import Decimal, InvalidOperation
from collections import Counter
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit


DEFAULT_MAX_BYTES = 10_000_000
DEFAULT_MAX_RECORDS = 20_000


def json_dumps_preserving_numbers(value: Any, *, ensure_ascii: bool = False, indent: int | None = None, sort_keys: bool = False) -> str:
    """Serialize Decimal values as JSON number tokens rather than quoted strings."""
    decimal_tokens: dict[str, str] = {}

    def prepare(item: Any) -> Any:
        if isinstance(item, Decimal):
            if not item.is_finite():
                return None
            marker = f"__WEBSCOUT_DECIMAL_{len(decimal_tokens)}__"
            decimal_tokens[marker] = str(item)
            return marker
        if isinstance(item, dict):
            return {key: prepare(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [prepare(child) for child in item]
        return item

    encoded = json.dumps(prepare(value), ensure_ascii=ensure_ascii, indent=indent, sort_keys=sort_keys)
    for marker, number in decimal_tokens.items():
        encoded = encoded.replace(json.dumps(marker), number)
    return encoded


def _evidence(value: Any) -> tuple[str, str]:
    raw = json_dumps_preserving_numbers(value, ensure_ascii=False, sort_keys=True)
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


def _as_number(value: Any) -> Decimal | int | None:
    """Return an exact decimal representation; never apply source decimal metadata."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, float):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return None
        return number if number.is_finite() else None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            number = Decimal(raw)
        except InvalidOperation:
            return None
        return number if number.is_finite() else None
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
    seen_evidence: Counter[str] = Counter()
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
        base_record_id = hashlib.sha256(
            f"{source_url}|||{evidence_hash}".encode("utf-8")
        ).hexdigest()[:20]
        occurrence = seen_evidence[evidence_hash]
        seen_evidence[evidence_hash] += 1
        record_id = (
            base_record_id if occurrence == 0
            else hashlib.sha256(f"{base_record_id}|duplicate|{occurrence}".encode("utf-8")).hexdigest()[:20]
        )
        country_id = country.get("id")
        country_iso3_code = item.get("countryiso3code")
        source_organization = metadata.get("source_organization")
        if source_organization is None:
            source_organization = metadata.get("organization")
        if source_organization is None:
            source_organization = metadata.get("provider")
        output.append({
            "indicator": indicator.get("value"),
            "indicator_name": indicator.get("value"),
            "indicator_code": indicator_code,
            "country": country.get("value"),
            "country_name": country.get("value"),
            "country_id": country_id,
            "country_iso3_code": country_iso3_code,
            "country_code": country_code,
            "geography": country.get("value"),
            "year": year,
            "source_year": year_raw,
            "value": numeric_value,
            "original_numeric_value": numeric_value,
            "source_value": raw_value,
            "value_display": str(numeric_value) if isinstance(numeric_value, Decimal) else (str(numeric_value) if numeric_value is not None else None),
            "unit": item.get("unit"),
            "observation_status": item.get("obs_status"),
            "decimal": item.get("decimal"),
            "source_url": source_url,
            "source_title": "World Bank Indicators API",
            "source_provider": "World Bank",
            "source_organization": source_organization,
            "source_database_id": metadata.get("sourceid") or metadata.get("sourceId"),
            "source_last_updated": metadata.get("lastupdated") or metadata.get("last_updated"),
            "source_api_page": metadata.get("page"),
            "source_api_pages": metadata.get("pages"),
            "source_page": None,
            "source_page_type": "json_api",
            "source_record_index": index,
            "record_id": record_id,
            "source_evidence": item,
            "evidence": evidence_text,
            "evidence_hash": evidence_hash,
            "quality_status": "incomplete" if year is None or raw_value is None or not indicator_code or not country_code else "needs_review",
            "quality_warnings": row_warnings + (
                ["Unit field is not supplied by the source record"] if "unit" not in item or item.get("unit") is None
                else ["Unit field is blank in the source record; verify the measurement unit"] if item.get("unit") == ""
                else []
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
        key_parts = (row.get("country_code") or row.get("country_id") or row.get("country"), row.get("indicator_code") or row.get("indicator"), row.get("year"))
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
            payload = json.loads(payload, parse_float=Decimal)
        except (TypeError, ValueError, UnicodeDecodeError) as exc:
            return {
                "normalization_status": "invalid", "normalization_method": "generic_json",
                "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
                "statistical_observations": [], "metadata": {}, "pagination": {},
                "missing_value_count": 0, "warnings": [f"Invalid JSON: {exc}"],
                "completeness_status": "failed", "is_truncated": False,
                "extraction_warnings": [f"Invalid JSON: {exc}"],
            }
    try:
        raw_json = json_dumps_preserving_numbers(payload, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        return {
            "normalization_status": "invalid", "normalization_method": "generic_json",
            "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
            "statistical_observations": [], "metadata": {}, "pagination": {},
            "missing_value_count": 0, "warnings": [f"JSON serialization failed: {exc}"],
            "completeness_status": "failed", "is_truncated": False,
            "extraction_warnings": [f"JSON serialization failed: {exc}"],
        }
    if len(raw_json.encode("utf-8")) > max_bytes:
        return {
            "normalization_status": "limited", "normalization_method": "generic_json",
            "source_url": source_url, "raw_record_count": 0, "normalized_records": [],
            "statistical_observations": [], "metadata": {}, "pagination": {},
            "missing_value_count": 0, "warnings": [f"JSON payload exceeds normalization limit ({max_bytes} bytes)"],
            "completeness_status": "partial", "is_truncated": True,
            "extraction_warnings": [f"JSON payload exceeds normalization limit ({max_bytes} bytes)"],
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
                "record_id": row["record_id"],
                "extraction_method": row["extraction_method"],
                "evidence_hash": row["evidence_hash"],
                "evidence": row["evidence"],
                "fields": {
                    "country": row["country"], "country_name": row["country_name"],
                    "country_id": row["country_id"], "country_iso3_code": row["country_iso3_code"],
                    "country_code": row["country_code"],
                    "indicator": row["indicator"], "indicator_name": row["indicator_name"],
                    "indicator_code": row["indicator_code"],
                    "year": row["year"], "value": row["value"],
                    "original_numeric_value": row["original_numeric_value"],
                    "source_value": row["source_value"], "value_display": row["value_display"],
                    "unit": row["unit"], "observation_status": row["observation_status"],
                    "decimal": row["decimal"], "source_provider": row["source_provider"],
                    "source_organization": row["source_organization"],
                    "source_database_id": row["source_database_id"],
                    "source_last_updated": row["source_last_updated"],
                    "record_id": row["record_id"],
                },
            }
            for row in observations
        ]
        pagination = _pagination(metadata, source_url)
        missing_count = sum(row.get("source_value") is None for row in observations)
        method = "world_bank_api"
    else:
        examined = 0
        generic_observations: list[dict[str, Any]] = []
        seen_generic_evidence: Counter[str] = Counter()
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
                base_record_id = hashlib.sha256(
                    f"{source_url}|{str(flat.get('url', ''))}|{str(flat.get('title', ''))}|{digest}".encode("utf-8")
                ).hexdigest()[:20]
                occurrence = seen_generic_evidence[digest]
                seen_generic_evidence[digest] += 1
                record_id = (
                    base_record_id if occurrence == 0
                    else hashlib.sha256(f"{base_record_id}|duplicate|{occurrence}".encode("utf-8")).hexdigest()[:20]
                )
                normalized.append({
                    "record_type": "raw_json_record", "collection_path": path,
                    "source_url": source_url, "fields": flat, "mapped_fields": mapped,
                    "evidence": evidence, "evidence_hash": digest, "record_id": record_id,
                })
                # Promote only when the caller supplied an explicit documented
                # mapping for indicator, period, value and geographic context.
                indicator = mapped.get("indicator")
                geography = mapped.get("country", mapped.get("geography"))
                year_raw = mapped.get("year")
                year_match = re.fullmatch(r"\d{4}", str(year_raw or "").strip())
                year = int(year_match.group(0)) if year_match else None
                source_value = mapped.get("value")
                numeric_value = _as_number(source_value)
                if indicator not in (None, "") and geography not in (None, "") and year is not None:
                    row_warnings: list[str] = []
                    if source_value is None:
                        row_warnings.append("Source observation value is null; no value was imputed")
                    elif numeric_value is None:
                        row_warnings.append("Source value is not numeric; original value retained")
                    if mapped.get("unit") in (None, ""):
                        row_warnings.append("Measurement unit is blank or not supplied by the mapped source fields")
                    generic_observations.append({
                        "indicator": indicator,
                        "indicator_name": indicator,
                        "indicator_code": mapped.get("indicator_code"),
                        "country": geography,
                        "country_name": geography,
                        "country_id": mapped.get("country_id"),
                        "country_iso3_code": mapped.get("country_iso3_code"),
                        "country_code": mapped.get("country_iso3_code") or mapped.get("country_code"),
                        "geography": geography,
                        "year": year,
                        "source_year": year_raw,
                        "value": numeric_value,
                        "original_numeric_value": numeric_value,
                        "source_value": source_value,
                        "value_display": str(numeric_value) if isinstance(numeric_value, Decimal) else (str(numeric_value) if numeric_value is not None else None),
                        "unit": mapped.get("unit"),
                        "observation_status": mapped.get("observation_status"),
                        "decimal": mapped.get("decimal"),
                        "source_url": source_url,
                        "source_title": None,
                        "source_provider": mapped.get("source_provider"),
                        "source_organization": mapped.get("source_organization"),
                        "source_database_id": None,
                        "source_last_updated": None,
                        "source_page": None,
                        "source_page_type": "json_api",
                        "source_record_index": examined - 1,
                        "record_id": record_id,
                        "source_evidence": item,
                        "evidence": evidence,
                        "evidence_hash": digest,
                        "quality_status": "incomplete" if source_value is None or numeric_value is None else "needs_review",
                        "quality_warnings": row_warnings,
                        "extraction_method": "generic_json_field_mapping",
                    })
            if examined > max_records:
                break
        observations = flag_duplicate_observations(generic_observations)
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
        "completeness_status": (
            "partial" if any("record limit reached" in warning.lower() for warning in warnings)
            else "complete"
        ),
        "is_truncated": any("record limit reached" in warning.lower() for warning in warnings),
        "extraction_warnings": warnings,
    }


def collect_statistical_observations(
    records: list[dict[str, Any]],
    json_normalizations: list[tuple[dict[str, Any], dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Combine document and JSON API observations without double-mapping a row."""
    output: list[dict[str, Any]] = []
    existing_ids: set[str] = set()
    for record in records:
        for observation in record.get("statistical_observations", []) or []:
            row = dict(observation)
            record_id = row.get("record_id")
            if record_id and record_id in existing_ids:
                continue
            if record_id:
                existing_ids.add(record_id)
            output.append(row)
    for _source, normalized in json_normalizations:
        for observation in normalized.get("statistical_observations", []) or []:
            row = dict(observation)
            record_id = row.get("record_id")
            if record_id and record_id in existing_ids:
                continue
            if record_id:
                existing_ids.add(record_id)
            output.append(row)
    return flag_duplicate_observations(output)


def count_unique_extracted_records(
    universal_records: list[dict[str, Any]],
    observations: list[dict[str, Any]],
) -> int:
    """Count source rows once across raw universal and classified observation views."""
    record_ids: set[str] = set()
    unkeyed_rows = 0
    for row in [*universal_records, *observations]:
        record_id = row.get("record_id")
        if record_id not in (None, ""):
            record_ids.add(str(record_id))
        else:
            unkeyed_rows += 1
    return len(record_ids) + unkeyed_rows


def observations_to_json(observations: list[dict[str, Any]]) -> str:
    """Serialize the complete observation dataset, retaining Decimal number tokens."""
    return json_dumps_preserving_numbers(observations, ensure_ascii=False, indent=2)


def observations_to_csv(observations: list[dict[str, Any]]) -> str:
    """Serialize all observation fields; encode null distinctly from an empty string."""
    if not observations:
        return ""
    fieldnames: list[str] = []
    for row in observations:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()

    def cell(value: Any) -> str:
        if value is None:
            return r"\N"
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, (dict, list, tuple)):
            return json_dumps_preserving_numbers(value, ensure_ascii=False)
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)

    for row in observations:
        writer.writerow({key: cell(row.get(key)) for key in fieldnames})
    return buffer.getvalue()
