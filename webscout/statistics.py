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
    if "%" in value or "growth rate" in value or "percentage" in value or "share of" in value:
        return "percentage_or_growth"
    if "constant price" in value or "volume" in value or "real " in value:
        return "constant_price_or_volume"
    if "current price" in value or "nominal" in value:
        return "current_price_or_nominal"
    if "per capita" in value:
        return "per_capita"
    return "unspecified"


def extract_statistical_observations(
    tables: list[list[list[Any]]],
    source_url: str,
    source_page: int | None = None,
    table_titles: list[str] | None = None,
    table_indices: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Extract year/value observations only when a table exposes explicit year headers.

    Row labels are selected independently from numeric row identifiers. The original
    table evidence and structural metadata are retained; ambiguous units are not guessed.
    """
    observations: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for table_index, table in enumerate(tables):
        rows = [[_clean(cell) for cell in (row or [])] for row in (table or [])]
        rows = [row for row in rows if any(row)]
        if len(rows) < 2:
            continue
        title = _clean(table_titles[table_index]) if table_titles and table_index < len(table_titles) else ""
        year_header_index = None
        year_columns: dict[int, int] = {}
        for row_index, row in enumerate(rows[:6]):
            found = {
                col_index: int(match.group(0))
                for col_index, cell in enumerate(row)
                if (match := _YEAR_RE.search(cell))
            }
            header_marker = any(cell.casefold() in {"indicator", "description", "item", "year", "years", "variable"} for cell in row)
            if len(found) >= 2 or (len(found) == 1 and header_marker):
                year_header_index, year_columns = row_index, found
                break
        if year_header_index is None:
            continue
        header_parts = rows[: year_header_index + 1]
        headers = []
        for col_index in range(max(map(len, header_parts), default=0)):
            parts = [_clean(r[col_index]) for r in header_parts if col_index < len(r) and _clean(r[col_index])]
            headers.append(" / ".join(dict.fromkeys(parts)))
        header_context = " ".join([title, *headers])
        for row in rows[year_header_index + 1 :]:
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
            if label.casefold() in {"indicator", "description", "item", "year", "years"}:
                continue
            row_context = " ".join([title, label, *headers])
            for col_index, year in year_columns.items():
                if col_index >= len(row) or not row[col_index]:
                    continue
                value, detected_unit = _number(row[col_index], row_context)
                if value is None:
                    continue
                unit_context = " ".join([title, *headers, label])
                _, contextual_unit = _number(row[col_index], unit_context)
                unit = detected_unit or contextual_unit
                evidence = " | ".join(row)
                key = (label.casefold(), year, value, unit, source_url, source_page, table_index)
                if key in seen:
                    continue
                seen.add(key)
                geography_match = re.search(r"\b(Somalia)\b", f"{title} {header_context}", re.I)
                context = f"{title} {label} {header_context}"
                observations.append({
                    "indicator": label,
                    "year": year,
                    "value": value,
                    "unit": unit,
                    "series_type": _series_type(f"{context} {unit or ''}"),
                    "geography": geography_match.group(1) if geography_match else None,
                    "source_url": source_url,
                    "source_page": source_page,
                    "table_index": table_indices[table_index] if table_indices and table_index < len(table_indices) else table_index,
                    "table_title": title or None,
                    "table_headers": headers,
                    "original_row": row,
                    "unit_context": unit_context[:500],
                    "evidence": evidence[:1200],
                    "quality_status": "needs_review" if unit and title else "incomplete",
                    "quality_warnings": [] if unit and title else (["Unit not explicit in the table context"] if not unit else []) + (["Table title not captured"] if not title else []),
                })
    return observations
