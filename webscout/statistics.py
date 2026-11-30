from __future__ import annotations

import re
from typing import Any

_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?%?")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").replace("\n", " ").split())


def _number(value: str, context: str = "") -> tuple[float | None, str | None]:
    raw = _clean(value)
    match = _NUMBER_RE.search(raw)
    if not match or not re.search(r"\d", match.group(0)):
        return None, None
    token = match.group(0).replace(",", "")
    is_percent = token.endswith("%")
    token = token.rstrip("%")
    try:
        numeric = float(token)
    except ValueError:
        return None, None
    unit = "%" if is_percent else None
    combined = f"{context} {raw}"
    currency = re.search(r"(US\$|USD|\$|SOS|EUR|€)", combined, re.I)
    scale = re.search(r"\b(billion|million|thousand|bn|mn|000s)\b", combined, re.I)
    if currency:
        unit = currency.group(1).upper()
    if scale:
        unit = f"{unit} {scale.group(1).lower()}".strip() if unit else scale.group(1).lower()
    return numeric, unit


def extract_statistical_observations(
    tables: list[list[list[Any]]],
    source_url: str,
    source_page: int | None = None,
) -> list[dict[str, Any]]:
    """Extract conservative, traceable numeric observations from tabular rows.

    This is deterministic table parsing, not semantic interpretation. It preserves
    the original row/cell text so users can verify every extracted value.
    """
    observations: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for table in tables:
        rows = [[_clean(cell) for cell in (row or [])] for row in (table or [])]
        rows = [row for row in rows if any(row)]
        if len(rows) < 2:
            continue
        header = rows[0]
        year_columns = {
            index: int(match.group(0))
            for index, cell in enumerate(header)
            if (match := _YEAR_RE.search(cell))
        }
        for row in rows[1:]:
            if not row:
                continue
            label = next((cell for cell in row if cell), "")
            if not label or _YEAR_RE.fullmatch(label):
                continue
            for index, cell in enumerate(row):
                if index == 0 or not cell:
                    continue
                value, unit = _number(cell, label)
                if value is None:
                    continue
                year = year_columns.get(index)
                evidence = " | ".join(part for part in row if part)
                key = (label.casefold(), year, value, unit, source_url, source_page)
                if key in seen:
                    continue
                seen.add(key)
                observations.append({
                    "indicator": label,
                    "year": year,
                    "value": value,
                    "unit": unit,
                    "geography": None,
                    "source_url": source_url,
                    "source_page": source_page,
                    "evidence": evidence[:1200],
                })
    return observations
