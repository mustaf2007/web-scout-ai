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
