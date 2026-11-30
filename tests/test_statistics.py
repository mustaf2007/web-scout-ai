from webscout.statistics import extract_statistical_observations


def test_extracts_year_value_unit_and_source_from_table():
    tables = [[
        ["Indicator", "2024", "2025"],
        ["Real GDP growth", "4.0%", "3.1%"],
        ["GDP (US$ billion)", "12.3", "13.2"],
    ]]
    rows = extract_statistical_observations(tables, "https://example.org/report.pdf", 4, ["Somalia GDP, current prices (US$ billion)"], source_title="Somalia GDP report")
    assert len(rows) == 4
    gdp_growth = next(row for row in rows if row["indicator"] == "Real GDP growth" and row["year"] == 2025)
    assert gdp_growth["value"] == 3.1
    assert gdp_growth["unit"] == "%"
    assert gdp_growth["source_page"] == 4
    assert gdp_growth["source_page_type"] == "pdf_page"
    gdp = next(row for row in rows if row["indicator"] == "GDP (US$ billion)" and row["year"] == 2025)
    assert gdp["value"] == 13.2
    assert gdp["unit"] == "US$ billion"
    assert gdp["source_url"] == "https://example.org/report.pdf"
    assert gdp["table_title"] == "Somalia GDP, current prices (US$ billion)"
    assert gdp["geography"] == "Somalia"
    assert gdp["quality_status"] == "validated"


def test_skips_numeric_row_identifiers_and_uses_text_label_column():
    table = [
        ["No.", "Indicator", "2019", "2020", "2021"],
        ["1", "Household final consumption", "11,913", "11,828", "12,111"],
        ["2", "Government final consumption", "611", "680", "765"],
    ]
    rows = extract_statistical_observations([table], "https://example.org/gdp", table_titles=["GDP expenditure at current prices (US$ million)"], source_title="Somalia GDP report")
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


def test_negative_percent_values_are_preserved_and_missing_units_need_review():
    table = [
        ["Indicator", "2024", "2025"],
        ["Exports", "-2.5%", "3.1%"],
    ]
    rows = extract_statistical_observations([table], "https://example.org")
    assert [row["value"] for row in rows] == [-2.5, 3.1]
    assert all(row["unit"] == "%" for row in rows)
    assert all(row["quality_status"] == "needs_review" for row in rows)


def test_duplicate_year_header_uses_only_non_empty_column_without_shifting_values():
    table = [
        ["wdt_ID", "Expenditure items", "2019", "2019", "2020", "2021"],
        ["1", "Household final consumption", "", "10,558.07", "10,827.28", "11,539.37"],
    ]
    rows = extract_statistical_observations(
        [table],
        "https://nbs.gov.so/somalia-gross-domestic-product-gdp-2025/",
        table_titles=["GDP Current Prices"],
        source_title="Somalia Gross Domestic Product 2025 | NBS",
    )
    assert [(row["year"], row["value"]) for row in rows] == [
        (2019, 10558.07), (2020, 10827.28), (2021, 11539.37)
    ]
    first = rows[0]
    assert first["indicator"] == "Household final consumption"
    assert first["geography"] == "Somalia"
    assert first["unit"] is None
    assert first["unit_source"] == "unknown"
    assert first["quality_status"] == "needs_review"
    assert any("Duplicate year header 2019" in warning for warning in first["quality_warnings"])
    assert first["source_page_type"] == "html_page"
    assert first["table_headers"] == ["wdt_ID", "Expenditure items", "2019", "2019", "2020", "2021"]


def test_gdp_shares_and_growth_tables_get_transparent_contextual_percentage_unit():
    for title, label, expected_type in [
        ("GDP Shares", "Household final consumption", "percentage_or_growth"),
        ("GDP Growth Rate", "GDP at purchasers' prices", "percentage_or_growth"),
    ]:
        rows = extract_statistical_observations(
            [[["wdt_ID", "Expenditure items", "2019", "2020"], ["1", label, "12.5", "-2.0"]]],
            "https://nbs.gov.so/gdp",
            table_titles=[title],
            source_title="Somalia GDP 2025",
        )
        assert len(rows) == 2
        assert all(row["unit"] == "%" for row in rows)
        assert all(row["unit_source"] == "table_context" for row in rows)
        assert all(row["series_type"] == expected_type for row in rows)
        assert all(row["quality_status"] == "needs_review" for row in rows)
        assert all(any("interpreted from table title" in warning for warning in row["quality_warnings"]) for row in rows)


def test_ambiguous_duplicate_year_columns_are_not_silently_assigned():
    table = [
        ["Indicator", "2019", "2019", "2020"],
        ["GDP", "10", "11", "12"],
    ]
    rows = extract_statistical_observations([table], "https://example.org", table_titles=["GDP"])
    ambiguous = next(row for row in rows if row["year"] == 2019)
    assert ambiguous["value"] is None
    assert ambiguous["quality_status"] == "incomplete"
    assert any("value mapping is ambiguous" in warning for warning in ambiguous["quality_warnings"])
    assert next(row for row in rows if row["year"] == 2020)["value"] == 12.0


def test_does_not_emit_observations_without_explicit_year_headers():
    table = [["Indicator", "Value"], ["GDP", "13.2"], ["Growth", "3.1%"]]
    assert extract_statistical_observations([table], "https://example.org") == []


def test_deduplicates_repeated_rows_but_preserves_distinct_tables():
    table = [["Indicator", "2025"], ["Inflation", "6.8%"], ["Inflation", "6.8%"]]
    rows = extract_statistical_observations([table, table], "https://example.org/cpi")
    assert len(rows) == 2
    assert rows[0]["table_index"] == 0
    assert rows[1]["table_index"] == 1
