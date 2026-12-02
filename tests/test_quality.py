from webscout.quality import summarize_collection_quality, validate_extraction_record


def test_quality_gate_preserves_record_and_passes_complete_source():
    source = {"source_url": "https://example.org/report", "document_type": "html",
              "title": "Annual report", "text": "This is a sufficiently detailed public report body containing enough substantive text to support a basic automated completeness review.",
              "completeness_status": "complete", "is_truncated": False,
              "extraction_warnings": []}
    result = validate_extraction_record(source)
    assert result["title"] == source["title"]
    assert result["source_url"] == source["source_url"]
    assert result["quality_status"] == "passed"
    assert result["completeness_status"] == "complete"


def test_quality_gate_downgrades_missing_provenance_and_inconsistent_truncation():
    result = validate_extraction_record({"document_type": "html", "completeness_status": "complete",
                                         "is_truncated": True, "extraction_warnings": []})
    assert result["quality_status"] == "needs_review"
    assert result["completeness_status"] == "partial"
    assert any("Source URL is missing" in warning for warning in result["extraction_warnings"])
    assert any("marked truncated" in warning for warning in result["extraction_warnings"])


def test_quality_gate_flags_content_protection_without_claiming_success():
    result = validate_extraction_record({"source_url": "https://example.org/protected",
                                         "document_type": "html", "text": "Error: Content is protected !!",
                                         "completeness_status": "complete", "extraction_warnings": []})
    assert result["quality_status"] == "needs_review"
    assert result["completeness_status"] == "partial"
    assert any("content-protection" in warning for warning in result["extraction_warnings"])


def test_quality_gate_normalizes_invalid_warning_container():
    result = validate_extraction_record({"source_url": "https://example.org",
                                         "completeness_status": "complete",
                                         "extraction_warnings": "not-a-list"})
    assert result["quality_status"] == "needs_review"
    assert isinstance(result["extraction_warnings"], list)


def test_collection_summary_distinguishes_sources_from_extracted_records():
    rows = [
        validate_extraction_record({"source_url": "https://example.org/a", "document_type": "html",
                                    "completeness_status": "complete", "text": "This HTML page contains enough substantive body text for the automated quality check to pass.", "extraction_warnings": []}),
        validate_extraction_record({"source_url": "https://example.org/b", "document_type": "pdf",
                                    "completeness_status": "partial", "extraction_warnings": ["OCR uncertain"]}),
    ]
    summary = summarize_collection_quality(rows)
    assert summary["source_records"] == 2
    assert summary["quality_status_counts"] == {"needs_review": 1, "passed": 1}
    assert summary["completeness_status_counts"] == {"complete": 1, "partial": 1}
    assert summary["document_type_counts"] == {"html": 1, "pdf": 1}
    assert summary["records_with_warnings"] == 1



def test_html_title_or_shell_only_is_not_accepted_as_substantive_extraction():
    result = validate_extraction_record({
        "source_url": "https://example.org/empty",
        "document_type": "html",
        "title": "Annual report",
        "text": "Home About Contact Privacy",
        "completeness_status": "complete",
        "extraction_warnings": [],
    })
    assert result["quality_status"] == "needs_review"
    assert any(item["check"] == "substantive_content" and item["status"] == "review_required"
               for item in result["quality_checks"])
