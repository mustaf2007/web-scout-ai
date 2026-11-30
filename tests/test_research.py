from webscout.research import build_evidence_summary, count_words, validate_word_limits


def test_word_count_and_section_limits_are_enforced_without_rewriting():
    sections = {
        "executive_summary": "One two three.",
        "key_finding_1": "Four five.",
        "source_description": "Six seven.",
    }
    report = validate_word_limits(
        sections,
        limits={"executive_summary": 3, "key_finding": 2, "source_description": 2},
        total_limit=7,
    )
    assert report["compliant"] is True
    assert report["total_words"] == 7
    assert count_words("GDP growth: 3.1% in 2025.") == 6


def test_word_limit_validator_flags_overlong_sections_and_total():
    report = validate_word_limits(
        {"executive_summary": "one two three four", "key_finding_1": "five six"},
        limits={"executive_summary": 3, "key_finding": 1},
        total_limit=4,
    )
    assert report["compliant"] is False
    assert report["sections"]["executive_summary"]["compliant"] is False
    assert report["sections"]["key_finding_1"]["compliant"] is False
    assert report["total_compliant"] is False


def test_evidence_brief_is_deterministic_and_within_default_limits():
    records = [{"source_url": "https://example.org/gdp"}]
    observations = [
        {"quality_status": "needs_review", "source_url": "https://example.org/gdp"},
        {"quality_status": "incomplete", "source_url": "https://example.org/gdp"},
    ]
    brief = build_evidence_summary(records, observations)
    assert brief["mode"] == "deterministic_evidence_status"
    assert brief["validation"]["compliant"] is True
    assert brief["validation"]["total_words"] <= 200
    assert brief["validation"]["sections"]["key_findings"]["limit"] == 25


def test_review_dataset_preserves_original_values_when_corrections_are_made():
    from webscout.research import prepare_review_dataset

    observations = [{
        "indicator": "GDP",
        "year": 2025,
        "value": 12.5,
        "unit": None,
        "geography": "Somalia",
        "quality_status": "needs_review",
        "evidence": "GDP | 2025 | 12.5",
    }]
    reviewed = prepare_review_dataset(observations)
    reviewed[0]["reviewed_value"] = 12.6
    reviewed[0]["reviewed_unit"] = "US$ billion"
    reviewed[0]["review_decision"] = "approved"
    assert reviewed[0]["value"] == 12.5
    assert reviewed[0]["unit"] is None
    assert reviewed[0]["reviewed_value"] == 12.6
    assert reviewed[0]["reviewed_unit"] == "US$ billion"
    assert observations[0]["value"] == 12.5
