from webscout.ocr_tables import extract_ocr_table_candidates


def _ocr_data(rows, *, confidence=92):
    data = {
        "text": [],
        "conf": [],
        "left": [],
        "top": [],
        "width": [],
        "height": [],
        "block_num": [],
        "par_num": [],
        "line_num": [],
    }
    for line_number, row in enumerate(rows, start=1):
        x_positions = [100, 520, 940]
        for column_index, text in enumerate(row):
            data["text"].append(text)
            data["conf"].append(str(confidence))
            data["left"].append(x_positions[column_index])
            data["top"].append(line_number * 70)
            data["width"].append(max(50, len(text) * 18))
            data["height"].append(32)
            data["block_num"].append(1)
            data["par_num"].append(1)
            data["line_num"].append(line_number)
    return data


def test_reconstructs_conservative_ocr_table_candidate_with_provenance():
    data = _ocr_data([
        ["Year", "GDP", "Growth"],
        ["2023", "10.5", "4.2%"],
        ["2024", "11.1", "3.8%"],
    ])
    candidates = extract_ocr_table_candidates(
        data,
        source_url="https://example.org/scanned.pdf",
        page_number=4,
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["rows"] == [
        ["Year", "GDP", "Growth"],
        ["2023", "10.5", "4.2%"],
        ["2024", "11.1", "3.8%"],
    ]
    assert candidate["page"] == 4
    assert candidate["source_url"] == "https://example.org/scanned.pdf"
    assert candidate["row_count"] == 3
    assert candidate["column_count"] == 3
    assert candidate["mean_confidence"] == 92.0
    assert candidate["review_status"] == "needs_review"
    assert candidate["extraction_method"] == "tesseract_word_geometry"
    assert candidate["warnings"]


def test_rejects_short_or_low_confidence_text_as_table():
    short = _ocr_data([["Year", "Value"], ["2024", "12"]])
    low_confidence = _ocr_data(
        [["Year", "Value"], ["2023", "10"], ["2024", "12"]],
        confidence=20,
    )
    assert extract_ocr_table_candidates(short, source_url="x", page_number=1) == []
    assert extract_ocr_table_candidates(low_confidence, source_url="x", page_number=1) == []


def test_rejects_malformed_tesseract_output():
    malformed = _ocr_data([["Year", "Value"], ["2023", "10"], ["2024", "12"]])
    malformed["left"] = malformed["left"][:-1]
    assert extract_ocr_table_candidates(malformed, source_url="x", page_number=1) == []
