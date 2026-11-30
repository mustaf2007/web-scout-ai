from __future__ import annotations

import re
from typing import Any

_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").replace("\n", " ").split())


def _numeric_token(value: str) -> str | None:
    raw = _clean(value).replace("−", "-")
    match = _NUMBER_RE.search(raw)
    if not match:
        return None
    token = match.group(0)
    return token if re.search(r"\d", token) else None


def _number(value: str, context: str = "") -> tuple[float | None, str | None]:
    raw = _clean(value).replace("−", "-")
    token = _numeric_token(raw)
    if token is None:
        return None, None
    is_percent = token.endswith("%")
    try:
        numeric = float(token.rstrip("%").replace(",", ""))
    except ValueError:
        return None, None
    combined = f"{context} {raw}"
    currency = re.search(r"(US\$|USD|SOS|\$|EUR|€)", combined, re.I)
    scale = re.search(r"\b(billion|million|thousand|bn|mn|000s)\b", combined, re.I)
    unit = "%" if is_percent else None
    if not is_percent and currency:
        unit = currency.group(1).upper()
    if not is_percent and scale:
        unit = f"{unit} {scale.group(1).lower()}".strip() if unit else scale.group(1).lower()
    return numeric, unit


def _series_type(context: str) -> str:
    value = context.casefold()
    if any(term in value for term in ("growth rate", "growth", "percentage", "share", "shares", "%")):
        return "percentage_or_growth"
    if "constant price" in value or "volume" in value or "real " in value:
        return "constant_price_or_volume"
    if "current price" in value or "nominal" in value:
        return "current_price_or_nominal"
    if "per capita" in value:
        return "per_capita"
    return "unspecified"


def _contextual_percentage(title: str, context: str) -> bool:
    combined = f"{title} {context}".casefold()
    return any(term in combined for term in ("gdp shares", "share of gdp", "gdp growth rate", "growth rate"))


def extract_statistical_observations(
    tables: list[list[list[Any]]],
    source_url: str,
    source_page: int | None = None,
    table_titles: list[str] | None = None,
    table_indices: list[int] | None = None,
    source_title: str = "",
) -> list[dict[str, Any]]:
    """Extract year/value observations while preserving ambiguous source structure.

    Duplicate year headers are not collapsed blindly: for each row, a duplicated year
    is assigned only when exactly one of its columns contains a value. If multiple
    duplicate columns contain values, that year is omitted for that row and flagged.
    """
    observations: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for table_index, table in enumerate(tables):
        rows = [[_clean(cell) for cell in (row or [])] for row in (table or [])]
        rows = [row for row in rows if any(row)]
        if len(rows) < 2:
            continue
        title = _clean(table_titles[table_index]) if table_titles and table_index < len(table_titles) else ""
        year_header_index: int | None = None
        year_columns: list[tuple[int, int]] = []
        for row_index, row in enumerate(rows[:8]):
            found = [
                (col_index, int(match.group(0)))
                for col_index, cell in enumerate(row)
                if (match := _YEAR_RE.fullmatch(cell))
            ]
            header_marker = any(
                cell.casefold() in {"indicator", "description", "item", "year", "years", "variable", "expenditure items"}
                for cell in row
            )
            if len(found) >= 2 or (len(found) == 1 and header_marker):
                year_header_index, year_columns = row_index, found
                break
        if year_header_index is None:
            continue

        header_parts = rows[: year_header_index + 1]
        headers: list[str] = []
        for col_index in range(max(map(len, header_parts), default=0)):
            parts = [
                _clean(r[col_index])
                for r in header_parts
                if col_index < len(r) and _clean(r[col_index])
            ]
            headers.append(" / ".join(dict.fromkeys(parts)))

        columns_by_year: dict[int, list[int]] = {}
        for col_index, year in year_columns:
            columns_by_year.setdefault(year, []).append(col_index)

        for row in rows[year_header_index + 1:]:
            if not row:
                continue
            label_index = next(
                (
                    i for i, cell in enumerate(row)
                    if cell and not _numeric_token(cell) and not _YEAR_RE.fullmatch(cell)
                ),
                None,
            )
            if label_index is None:
                continue
            label = row[label_index]
            if label.casefold() in {"indicator", "description", "item", "year", "years", "expenditure items"}:
                continue

            context = " ".join([source_title, title, label, *headers])
            detected_series = _series_type(f"{title} {context}")
            for year, candidate_columns in columns_by_year.items():
                populated = [
                    col for col in candidate_columns
                    if col < len(row) and _clean(row[col])
                ]
                duplicate_header = len(candidate_columns) > 1
                mapping_warning: list[str] = []
                if not populated:
                    continue
                if len(populated) > 1:
                    # Surface the ambiguous year as an incomplete observation instead
                    # of silently dropping it or choosing an arbitrary source column.
                    geography_match = re.search(
                        r"\\b(Somalia)\\b",
                        f"{source_title} {title} {context}",
                        re.I,
                    )
                    warnings = [
                        f"Duplicate year header {year} has multiple populated columns; value mapping is ambiguous",
                        "Value omitted because the source does not identify the authoritative duplicate column",
                    ]
                    if not title:
                        warnings.append("Table title not captured")
                    if not geography_match:
                        warnings.append("Geographic coverage not explicit in captured page or table context")
                    observations.append({
                        "indicator": label,
                        "year": year,
                        "value": None,
                        "unit": None,
                        "unit_source": "unknown",
                        "series_type": detected_series,
                        "geography": geography_match.group(1) if geography_match else None,
                        "source_title": _clean(source_title) or None,
                        "source_url": source_url,
                        "source_page": source_page,
                        "source_page_type": "pdf_page" if source_page is not None else "html_page",
                        "table_index": table_indices[table_index] if table_indices and table_index < len(table_indices) else table_index,
                        "table_title": title or None,
                        "table_headers": headers,
                        "year_header_mapping": {str(y): cols for y, cols in columns_by_year.items()},
                        "original_row": row,
                        "unit_context": context[:800],
                        "evidence": " | ".join(row)[:1200],
                        "quality_status": "incomplete",
                        "quality_warnings": warnings,
                    })
                    continue
                value_column = populated[0]
                if duplicate_header:
                    mapping_warning.append(
                        f"Duplicate year header {year}; selected the sole non-empty data column"
                    )

                value, detected_unit = _number(row[value_column], context)
                if value is None:
                    continue

                unit = detected_unit
                unit_source = "explicit" if detected_unit else "unknown"
                if not unit and _contextual_percentage(title, context):
                    unit = "%"
                    unit_source = "table_context"
                series_type = (
                    "percentage_or_growth"
                    if unit == "%" and unit_source == "table_context"
                    else detected_series
                )
                geography_match = re.search(
                    r"\b(Somalia)\b",
                    f"{source_title} {title} {context}",
                    re.I,
                )
                geography = geography_match.group(1) if geography_match else None
                warnings = list(mapping_warning)
                if not unit:
                    warnings.append("Measurement unit is not stated in the captured table or page context")
                elif unit_source == "table_context":
                    warnings.append("Percentage unit interpreted from table title; verify against publication notes")
                if not title:
                    warnings.append("Table title not captured")
                if not geography:
                    warnings.append("Geographic coverage not explicit in captured page or table context")

                evidence = " | ".join(row)
                key = (label.casefold(), year, value, unit, source_url, source_page, table_index)
                if key in seen:
                    continue
                seen.add(key)
                core_complete = bool(label and year and source_url)
                quality_status = (
                    "incomplete" if not core_complete
                    else "needs_review" if warnings or unit_source != "explicit"
                    else "validated"
                )
                observations.append({
                    "indicator": label,
                    "year": year,
                    "value": value,
                    "unit": unit,
                    "unit_source": unit_source,
                    "series_type": series_type,
                    "geography": geography,
                    "source_title": _clean(source_title) or None,
                    "source_url": source_url,
                    "source_page": source_page,
                    "source_page_type": "pdf_page" if source_page is not None else "html_page",
                    "table_index": table_indices[table_index] if table_indices and table_index < len(table_indices) else table_index,
                    "table_title": title or None,
                    "table_headers": headers,
                    "year_header_mapping": {str(y): cols for y, cols in columns_by_year.items()},
                    "original_row": row,
                    "unit_context": context[:800],
                    "evidence": evidence[:1200],
                    "quality_status": quality_status,
                    "quality_warnings": warnings,
                })
    return observations
