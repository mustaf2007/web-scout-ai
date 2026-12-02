from webscout.research_quality import (
    analyze_research_records,
    build_coverage_report,
    classify_research_record,
    deduplicate_research_records,
    extract_requested_year_window,
    infer_metadata_publication_date,
    infer_publication_date,
    infer_url_date_evidence,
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
    assert report["records_by_publication_year"] == {"2020": 0, "2021": 0, "2022": 0}
    assert report["url_date_evidence_by_year"] == {"2020": 1, "2021": 0, "2022": 0}
    assert report["records_with_unknown_publication_date"] == 2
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



def test_application_analysis_annotates_records_without_dropping_duplicate_candidates():
    rows = [
        {"source_url": "https://example.org/jobs/1", "title": "Data Analyst vacancy", "employer": "A", "publication_date": "2024-01-02"},
        {"source_url": "https://example.org/jobs/1/", "title": "Data Analyst vacancy", "employer": "A", "publication_date": "2024-01-02"},
        {"source_url": "https://example.org/scholarship", "title": "Data Science scholarship", "employer": "B", "publication_date": "2024-02-02"},
    ]
    result = analyze_research_records(
        rows,
        include_terms=["vacancy", "job"],
        exclude_terms=["scholarship"],
        years=[2024, 2025],
    )
    assert len(result["records"]) == 3
    assert result["records"][0]["classification_status"] == "relevant"
    assert result["records"][2]["classification_status"] == "excluded"
    assert result["records"][1]["duplicate_candidate"] is True
    assert result["coverage"]["record_count"] == 3
    assert result["coverage"]["records_by_publication_year"] == {"2024": 3, "2025": 0}


def test_application_analysis_does_not_classify_without_user_rules():
    result = analyze_research_records([{"title": "Any record"}])
    assert result["records"][0]["classification_status"] == "not_classified"
    assert result["classification_configured"] is False



def test_qaranjobs_fixture_is_a_domain_case_not_a_universal_rule():
    import json
    from pathlib import Path

    fixture_path = Path(__file__).parent / "fixtures" / "qaranjobs_crawl_cases.json"
    records = json.loads(fixture_path.read_text(encoding="utf-8"))
    include = ["officer", "coordinator", "vacancy", "recruitment"]
    exclude = ["scholarships", "career advice", "how to", "training", "tenders", "academic programmes"]
    result = analyze_research_records(
        records,
        include_terms=include,
        exclude_terms=exclude,
        years=range(2020, 2026),
    )
    by_url = {row["source_url"]: row for row in result["records"]}
    for expected in records:
        actual = by_url[expected["source_url"]]
        assert actual["classification_status"] == expected["expected_classification"]
        date_evidence = infer_url_date_evidence(actual)
        actual_scope = "unknown_date" if date_evidence is None else (
            "in_window" if "2020" <= date_evidence[:4] <= "2025" else "outside_window"
        )
        assert actual_scope == expected["expected_scope"]
    assert result["coverage"]["records_by_publication_year"] == {
        "2020": 0, "2021": 0, "2022": 0, "2023": 0, "2024": 0, "2025": 0
    }
    assert result["coverage"]["url_date_evidence_by_year"] == {
        "2020": 3, "2021": 0, "2022": 0, "2023": 0, "2024": 0, "2025": 0
    }
    assert result["coverage"]["records_with_unknown_publication_date"] == 6
    assert result["coverage"]["records_with_unknown_url_date_evidence"] == 1


def test_duplicate_audit_points_to_original_input_index_after_prior_duplicates():
    records = [
        {"source_url": "https://example.org/a", "title": "A", "employer": "X", "publication_date": "2024-01-01"},
        {"source_url": "https://example.org/a/", "title": "A", "employer": "X", "publication_date": "2024-01-01"},
        {"source_url": "https://example.org/b", "title": "B", "employer": "Y", "publication_date": "2024-01-02"},
        {"source_url": "https://example.org/c", "title": "B", "employer": "Y", "publication_date": "2024-01-02"},
    ]
    _kept, duplicates = deduplicate_research_records(records)
    assert duplicates[0]["record_index"] == 1
    assert duplicates[0]["duplicate_of_index"] == 0
    assert duplicates[1]["record_index"] == 3
    assert duplicates[1]["duplicate_of_index"] == 2



def test_historical_dates_support_older_years_and_explicit_ranges():
    assert infer_publication_date({"source_url": "https://example.org/1998/04/07/archive/"}) == "1998-04-07"
    assert extract_requested_year_window("Historical records from 1998–2002") == (
        "1998-01-01", "2002-12-31"
    )



def test_classification_and_deduplication_support_extracted_field_aliases():
    record = classify_research_record(
        {"job_title": "Project Officer", "evidence_text": "The organisation invites applications for this position."},
        include_terms=["applications", "position"],
    )
    assert record["classification_status"] == "relevant"
    rows = [
        {"source_url": "https://example.org/1", "job_title": "Project Officer", "organization": "Agency A", "published_date": "2024-02-03"},
        {"source_url": "https://example.org/2", "job_title": "Project Officer", "organization": "Agency A", "published_date": "2024-02-03"},
    ]
    _kept, duplicates = deduplicate_research_records(rows)
    assert len(duplicates) == 1
    assert duplicates[0]["deduplication_method"] == "title_employer_date"



def test_coverage_preserves_observed_years_outside_requested_window():
    report = build_coverage_report(
        [
            {"source_url": "https://example.org/2018/04/07/old/"},
            {"source_url": "https://example.org/2020/04/07/current/"},
        ],
        years=range(2020, 2023),
    )
    assert report["records_by_publication_year"] == {"2020": 0, "2021": 0, "2022": 0}
    assert report["observed_publication_year_counts"] == {}
    assert report["observed_url_date_evidence_year_counts"] == {"2018": 1, "2020": 1}



def test_ambiguous_generic_date_is_not_misreported_as_publication_date():
    assert infer_metadata_publication_date({"date": "2024-03-07"}) is None
    assert infer_metadata_publication_date({"deadline": "2024-03-07"}) is None
    assert infer_metadata_publication_date({"published_date": "2024-03-07"}) == "2024-03-07"
