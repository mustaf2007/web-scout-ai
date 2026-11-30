from webscout.statistics import extract_statistical_observations


def test_extracts_year_value_unit_and_source_from_table():
    tables = [[
        ["Indicator", "2024", "2025"],
        ["Real GDP growth", "4.0%", "3.1%"],
        ["GDP (US$ billion)", "12.3", "13.2"],
    ]]
    rows = extract_statistical_observations(tables, "https://example.org/report.pdf", 4, ["Somalia GDP, current prices (US$ billion)"])
    assert len(rows) == 4
    gdp_growth = next(row for row in rows if row["indicator"] == "Real GDP growth" and row["year"] == 2025)
    assert gdp_growth["value"] == 3.1
    assert gdp_growth["unit"] == "%"
    assert gdp_growth["source_page"] == 4
    gdp = next(row for row in rows if row["indicator"] == "GDP (US$ billion)" and row["year"] == 2025)
    assert gdp["value"] == 13.2
    assert gdp["unit"] == "US$ billion"
    assert gdp["source_url"] == "https://example.org/report.pdf"
    assert gdp["table_title"] == "Somalia GDP, current prices (US$ billion)"
    assert gdp["geography"] == "Somalia"
    assert gdp["quality_status"] == "needs_review"


def test_skips_numeric_row_identifiers_and_uses_text_label_column():
    table = [
        ["No.", "Indicator", "2019", "2020", "2021"],
        ["1", "Household final consumption", "11,913", "11,828", "12,111"],
        ["2", "Government final consumption", "611", "680", "765"],
    ]
    rows = extract_statistical_observations([table], "https://example.org/gdp", table_titles=["GDP expenditure at current prices (US$ million)"])
    assert len(rows) == 6
    household = next(row for row in rows if row["indicator"] == "Household final consumption" and row["year"] == 2020)
    assert household["value"] == 11828
    assert household["unit"] == "US$ million"
    assert household["original_row"][0] == "1"


def test_supports_year_headers_after_multirow_heading():
    table = [
        ["Table 1. GDP components", "", "", ""],
        ["Code", "Indicator", "2019", "2020"],
        ["1", "Household final consumption", "100", "110"],
    ]
    rows = extract_statistical_observations([table], "https://example.org/gdp", table_titles=["GDP expenditure"])
    assert len(rows) == 2
    assert rows[0]["indicator"] == "Household final consumption"
    assert rows[0]["year"] == 2019


def test_preserves_negative_percent_and_marks_missing_unit_for_review():
    table = [
        ["Indicator", "2024", "2025"],
        ["Exports growth", "-2.5%", "3.1%"],
    ]
    rows = extract_statistical_observations([table], "https://example.org/gdp")
    assert [row["value"] for row in rows] == [-2.5, 3.1]
    assert all(row["unit"] == "%" for row in rows)
    assert all(row["quality_status"] == "needs_review" for row in rows)


def test_does_not_emit_observations_without_explicit_year_headers():
    table = [["Indicator", "Value"], ["GDP", "13.2"], ["Growth", "3.1%"]]
    assert extract_statistical_observations([table], "https://example.org") == []


def test_deduplicates_repeated_rows_but_preserves_distinct_tables():
    table = [["Indicator", "2025"], ["Inflation", "6.8%"], ["Inflation", "6.8%"]]
    rows = extract_statistical_observations([table, table], "https://example.org/cpi")
    assert len(rows) == 2
    assert rows[0]["table_index"] == 0
    assert rows[1]["table_index"] == 1
