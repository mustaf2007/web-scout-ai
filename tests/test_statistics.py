from webscout.statistics import extract_statistical_observations


def test_extracts_year_value_unit_and_source_from_table():
    tables = [[
        ["Indicator", "2024", "2025"],
        ["Real GDP growth", "4.0%", "3.1%"],
        ["GDP (US$ billion)", "12.3", "13.2"],
    ]]
    rows = extract_statistical_observations(tables, "https://example.org/report.pdf", 4)
    assert len(rows) == 4
    gdp_growth = next(row for row in rows if row["indicator"] == "Real GDP growth" and row["year"] == 2025)
    assert gdp_growth["value"] == 3.1
    assert gdp_growth["unit"] == "%"
    assert gdp_growth["source_page"] == 4
    gdp = next(row for row in rows if row["indicator"] == "GDP (US$ billion)" and row["year"] == 2025)
    assert gdp["value"] == 13.2
    assert gdp["unit"] == "US$ billion"
    assert gdp["source_url"] == "https://example.org/report.pdf"


def test_deduplicates_repeated_rows():
    table = [["Indicator", "2025"], ["Inflation", "6.8%"], ["Inflation", "6.8%"]]
    rows = extract_statistical_observations([table], "https://example.org/cpi")
    assert len(rows) == 1
