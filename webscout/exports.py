"""Lossless delimited-text export helpers for heterogeneous extraction records."""
from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Mapping
from typing import Any


def _cell_value(value: Any) -> str:
    """Serialize nested values deterministically without discarding structure."""
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def records_to_delimited(
    records: Iterable[Mapping[str, Any]],
    *,
    delimiter: str = ",",
) -> str:
    """Serialize mappings with standards-compliant quoting and embedded-newline support.

    The first-seen union of keys defines a stable column order. Fields containing
    delimiters, quotes, tabs or newlines are quoted by csv.writer and survive a
    csv.reader round trip. Nested values are encoded as JSON in their cell.
    """
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValueError("delimiter must be exactly one character")
    rows = [dict(row) for row in records]
    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            name = str(key)
            if name not in seen:
                seen.add(name)
                fieldnames.append(name)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=fieldnames,
        delimiter=delimiter,
        quotechar='"',
        quoting=csv.QUOTE_MINIMAL,
        doublequote=True,
        lineterminator="\r\n",
        extrasaction="raise",
    )
    if fieldnames:
        writer.writeheader()
        for row in rows:
            writer.writerow({str(key): _cell_value(value) for key, value in row.items()})
    return buffer.getvalue()


def records_to_csv(records: Iterable[Mapping[str, Any]]) -> str:
    return records_to_delimited(records, delimiter=",")


def records_to_tsv(records: Iterable[Mapping[str, Any]]) -> str:
    return records_to_delimited(records, delimiter="\t")
