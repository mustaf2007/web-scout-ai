from __future__ import annotations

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
    """Infer review-only table candidates from Tesseract word geometry."""
    required = ("text", "conf", "left", "top", "width", "height")
    if any(key not in ocr_data for key in required):
        return []
    lengths = [len(ocr_data[key]) for key in required]
    if not lengths or len(set(lengths)) != 1:
        return []

    words: list[dict[str, Any]] = []
    for index, raw_text in enumerate(ocr_data["text"]):
        text = str(raw_text or "").strip()
        try:
            confidence = float(ocr_data["conf"][index])
            left = int(ocr_data["left"][index])
            top = int(ocr_data["top"][index])
            width = int(ocr_data["width"][index])
            height = int(ocr_data["height"][index])
        except (TypeError, ValueError, IndexError):
            continue
        if not text or confidence < minimum_confidence or width <= 0 or height <= 0:
            continue
        words.append({
            "text": text, "confidence": confidence, "left": left,
            "top": top, "width": width, "height": height,
            "center_y": top + height / 2,
        })
    if not words:
        return []

    typical_height = median([word["height"] for word in words])
    row_tolerance = max(10.0, typical_height * 0.65)
    words.sort(key=lambda word: (word["center_y"], word["left"]))
    visual_rows: list[list[dict[str, Any]]] = []
    for word in words:
        if not visual_rows:
            visual_rows.append([word])
            continue
        current_center = median([item["center_y"] for item in visual_rows[-1]])
        if abs(word["center_y"] - current_center) <= row_tolerance:
            visual_rows[-1].append(word)
        else:
            visual_rows.append([word])

    parsed_rows: list[dict[str, Any]] = []
    for row_index, row_words in enumerate(visual_rows):
        row_words.sort(key=lambda word: word["left"])
        row_height = median([word["height"] for word in row_words])
        gap_threshold = max(14.0, row_height * 1.6)
        cells: list[list[dict[str, Any]]] = []
        for word in row_words:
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
            parsed_rows.append({
                "top": min(word["top"] for word in row_words),
                "cells": [" ".join(word["text"] for word in cell) for cell in cells],
                "confidence": sum(word["confidence"] for word in row_words) / len(row_words),
                "anchors": [min(word["left"] for word in cell) for cell in cells],
            })

    candidates: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def emit(rows: list[dict[str, Any]]) -> None:
        if len(rows) < minimum_rows:
            return
        column_count = len(rows[0]["cells"])
        if any(len(row["cells"]) != column_count for row in rows):
            return
        spreads = [
            max(row["anchors"][column] for row in rows)
            - min(row["anchors"][column] for row in rows)
            for column in range(column_count)
        ]
        if any(spread > 80 for spread in spreads):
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

    for row in parsed_rows:
        compatible = (
            current
            and len(row["cells"]) == len(current[-1]["cells"])
            and row["top"] > current[-1]["top"]
        )
        if not compatible:
            emit(current)
            current = []
        current.append(row)
    emit(current)
    return candidates
