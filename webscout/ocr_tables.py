from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any


def extract_ocr_table_candidates(
    ocr_data: dict[str, Any],
    *,
    source_url: str,
    page_number: int,
    minimum_rows: int = 3,
    minimum_confidence: float = 35.0,
    maximum_columns: int = 12,
) -> list[dict[str, Any]]:
    """Recover conservative row/column candidates from Tesseract word boxes.

    This deliberately returns review-only candidates. It does not claim that
    geometric whitespace is equivalent to source table borders.
    """
    required = ("text", "conf", "left", "top", "width", "height", "block_num", "par_num", "line_num")
    if any(key not in ocr_data for key in required):
        return []
    lengths = [len(ocr_data[key]) for key in required]
    if not lengths or len(set(lengths)) != 1:
        return []

    lines: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for index, raw_text in enumerate(ocr_data["text"]):
        text = str(raw_text or "").strip()
        try:
            confidence = float(ocr_data["conf"][index])
            left = int(ocr_data["left"][index])
            top = int(ocr_data["top"][index])
            width = int(ocr_data["width"][index])
            height = int(ocr_data["height"][index])
            block = int(ocr_data["block_num"][index])
            paragraph = int(ocr_data["par_num"][index])
            line = int(ocr_data["line_num"][index])
        except (TypeError, ValueError, IndexError):
            continue
        if not text or confidence < minimum_confidence or width <= 0 or height <= 0:
            continue
        lines[(block, paragraph, line)].append({
            "text": text, "confidence": confidence, "left": left,
            "top": top, "width": width, "height": height,
        })

    parsed_lines: list[dict[str, Any]] = []
    for key, words in lines.items():
        words.sort(key=lambda word: word["left"])
        typical_height = median([word["height"] for word in words])
        gap_threshold = max(14.0, typical_height * 1.6)
        cells: list[list[dict[str, Any]]] = []
        for word in words:
            if not cells:
                cells.append([word])
                continue
            previous = cells[-1][-1]
            gap = word["left"] - (previous["left"] + previous["width"])
            if gap > gap_threshold:
                cells.append([word])
            else:
                cells[-1].append(word)
        if 2 <= len(cells) <= maximum_columns:
            parsed_lines.append({
                "key": key,
                "top": min(word["top"] for word in words),
                "cells": [" ".join(word["text"] for word in cell) for cell in cells],
                "confidence": sum(word["confidence"] for word in words) / len(words),
                "anchors": [min(word["left"] for word in cell) for cell in cells],
            })

    parsed_lines.sort(key=lambda line: (line["key"][0], line["top"], line["key"][1], line["key"][2]))
    candidates: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_block: int | None = None

    def emit(rows: list[dict[str, Any]]) -> None:
        if len(rows) < minimum_rows:
            return
        column_count = len(rows[0]["cells"])
        if any(len(row["cells"]) != column_count for row in rows):
            return
        anchor_spreads = [
            max(row["anchors"][column] for row in rows)
            - min(row["anchors"][column] for row in rows)
            for column in range(column_count)
        ]
        if any(spread > 80 for spread in anchor_spreads):
            return
        anchors = [
            sum(row["anchors"][column] for row in rows) / len(rows)
            for column in range(column_count)
        ]
        confidence_values = [row["confidence"] for row in rows]
        candidates.append({
            "page": page_number,
            "source_url": source_url,
            "rows": [row["cells"] for row in rows],
            "column_count": column_count,
            "row_count": len(rows),
            "mean_confidence": round(sum(confidence_values) / len(confidence_values), 1),
            "minimum_confidence": round(min(confidence_values), 1),
            "column_start_positions": [round(value) for value in anchors],
            "extraction_method": "tesseract_word_geometry",
            "review_status": "needs_review",
            "warnings": [
                "OCR table structure inferred from word spacing; original table borders and merged cells are not preserved.",
                "Review every cell against the source PDF before analysis or publication.",
            ],
        })

    for line in parsed_lines:
        block = line["key"][0]
        compatible = (
            current
            and block == current_block
            and len(line["cells"]) == len(current[-1]["cells"])
            and line["top"] > current[-1]["top"]
        )
        if not compatible:
            emit(current)
            current = []
        current.append(line)
        current_block = block
    emit(current)
    return candidates
