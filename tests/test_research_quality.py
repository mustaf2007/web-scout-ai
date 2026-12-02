from webscout.research_quality import (
    build_coverage_report,
    classify_research_record,
    deduplicate_research_records,
    infer_publication_date,
    prioritize_urls_by_date,
)


def test_publication_date_uses_explicit_metadata_then_full_date_url_only():
    assert infer_publication_date({"publication_date": "2024-03-07T10:00:00Z"}) == "2024-03-07"
    assert infer_publication_date({"source_url": "https://example.org/2021/09/15/opening/"}) == "2021-09-15"
    assert infer_publication_date({"source_url": "https://example.org/2021/archive/"}) is None
    assert infer_publication_date({"source_url": "https://example.org/2021/13/45/"}) is None


def test_classification_is_transparent_and_does_not_force_unknown_to_irrelevant():
    relevant = classify_research_record(
        {"title": "Finance Officer vacancy", "text": "Apply for this position"},
        include_terms=["vacancy", "job"], exclude_terms=["scholarship", "tender"],
    )
    excluded = classify_research_record(
        {"title": "Fully funded scholarship for students"},
        include_terms=["vacancy", "job"], exclude_terms=["scholarship", "tender"],
    )
    uncertain = classify_research_record(
        {"title": "An announcement"},
        include_terms=["vacancy", "job"], exclude_terms=["scholarship", "tender"],
    )
    assert relevant["classification_status"] == "relevant"
    assert relevant["classification_evidence"]["include_matches"] == ["vacancy"]
    assert excluded["classification_status"] == "excluded"
    assert uncertain["classification_status"] == "uncertain"


def test_deduplication_uses_url_then_complete_identity_and_keeps_ambiguous_records():
    records = [
        {"source_url": "https://example.org/vacancy/1#apply", "title": "Officer", "employer": "A", "publication_date": "2024-01-02"},
        {"source_url": "https://example.org/vacancy/1/", "title": "Officer", "employer": "A", "publication_date": "2024-01-02"},
        {"source_url": "https://other.org/post", "title": "Officer", "employer": "A", "publication_date": "2024-01-02"},
        {"source_url": "https://other.org/unknown", "title": "Unclear"},
        {"source_url": "https://other.org/unknown2", "title": "Unclear"},
    ]
    kept, duplicates = deduplicate_research_records(records)
    assert len(kept) == 3
    assert len(duplicates) == 2
    assert duplicates[0]["deduplication_method"] == "canonical_url"
    assert duplicates[1]["deduplication_method"] == "title_employer_date"


def test_coverage_report_includes_zero_years_and_unknown_dates_without_claiming_total_coverage():
    rows = [
        {"source_url": "https://example.org/2020/01/02/a", "classification_status": "relevant"},
        {"source_url": "https://example.org/no-date", "classification_status": "uncertain"},
    ]
    report = build_coverage_report(rows, years=range(2020, 2023))
    assert report["records_by_publication_year"] == {"2020": 1, "2021": 0, "2022": 0}
    assert report["records_with_unknown_publication_date"] == 1
    assert "do not measure undiscovered URLs" in report["scope_note"]



def test_date_prioritisation_puts_in_window_first_and_retains_unknown_and_out_of_window():
    urls = [
        "https://example.org/2018/05/01/old/",
        "https://example.org/archive/undated/",
        "https://example.org/2022/10/04/in-window/",
        "https://example.org/2020/01/01/in-window/",
        "https://example.org/2021/archives/",
        "https://example.org/2023/02/month-outside/",
    ]
    ordered, diagnostics = prioritize_urls_by_date(
        urls, start_date="2020-01-01", end_date="2022-12-31"
    )
    assert ordered == [urls[2], urls[3], urls[4], urls[1], urls[0], urls[5]]
    assert [item["date_scope"] for item in diagnostics] == [
        "outside_window", "unknown_date", "in_window", "in_window", "in_window", "outside_window"
    ]


def test_date_prioritisation_rejects_invalid_or_reversed_window():
    import pytest
    with pytest.raises(ValueError):
        prioritize_urls_by_date([], start_date="2025-01-01", end_date="2024-12-31")
