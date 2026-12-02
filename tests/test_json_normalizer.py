import csv
import io
import json

import pytest

from webscout.engines import extract_response
from webscout.json_normalizer import (
    flag_duplicate_observations,
    normalize_json_payload,
    observations_to_json,
)
from webscout.models import ExtractionPlan
from webscout.records import extract_json_records


def wb_row(country_code="SOM", country="Somalia", indicator_code="NY.GDP.MKTP.CD",
           indicator="GDP (current US$)", date="2024", value=12000000000.0,
           unit="", obs_status="", decimal=0):
    return {
        "indicator": {"id": indicator_code, "value": indicator},
        "country": {"id": country_code, "value": country},
        "countryiso3code": country_code,
        "date": date,
        "value": value,
        "unit": unit,
        "obs_status": obs_status,
        "decimal": decimal,
    }


def wb_payload(rows=None, *, page=1, pages=2, per_page=50, total=60):
    return [
        {"page": page, "pages": pages, "per_page": per_page, "total": total,
         "sourceid": "2", "lastupdated": "2026-10-15"},
        rows if rows is not None else [wb_row()],
    ]


WB_URL = "https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.MKTP.CD?format=json"


def test_world_bank_nested_response_maps_fields_and_provenance():
    result = normalize_json_payload(wb_payload(), WB_URL)
    assert result["normalization_method"] == "world_bank_api"
    assert result["raw_record_count"] == 1
    row = result["statistical_observations"][0]
    assert row["country"] == "Somalia"
    assert row["country_code"] == "SOM"
    assert row["indicator_code"] == "NY.GDP.MKTP.CD"
    assert row["year"] == 2024
    assert row["value"] == 12_000_000_000
    assert row["unit"] == ""
    assert row["decimal"] == 0
    assert row["source_url"] == WB_URL
    assert row["source_evidence"]["value"] == 12_000_000_000
    assert row["evidence_hash"]


def test_multiple_indicators_and_countries_are_not_hardcoded():
    rows = [
        wb_row(indicator_code="NY.GDP.MKTP.CD"),
        wb_row(country_code="KEN", country="Kenya",
               indicator_code="NY.GDP.PCAP.CD", indicator="GDP per capita", date="2023", value=2200),
    ]
    result = normalize_json_payload(wb_payload(rows), WB_URL)
    observations = result["statistical_observations"]
    assert {(x["country_code"], x["indicator_code"], x["year"]) for x in observations} == {
        ("SOM", "NY.GDP.MKTP.CD", 2024), ("KEN", "NY.GDP.PCAP.CD", 2023)
    }


def test_null_observation_is_retained_without_imputation():
    result = normalize_json_payload(wb_payload([wb_row(value=None)]), WB_URL)
    row = result["statistical_observations"][0]
    assert row["value"] is None
    assert row["source_value"] is None
    assert "no value was imputed" in " ".join(row["quality_warnings"])
    assert result["missing_value_count"] == 1


def test_empty_world_bank_observation_array_is_recognized():
    result = normalize_json_payload(wb_payload([]), WB_URL)
    assert result["normalization_method"] == "world_bank_api"
    assert result["statistical_observations"] == []
    assert result["pagination"]["has_more"] is True


def test_empty_generic_array_is_not_misclassified_as_world_bank():
    result = normalize_json_payload([{"page": 1, "pages": 1}, []], "https://example.org/api")
    assert result["normalization_method"] == "generic_json"
    assert result["statistical_observations"] == []


def test_invalid_json_is_reported():
    result = normalize_json_payload("{not valid json", WB_URL)
    assert result["normalization_status"] == "invalid"
    assert "Invalid JSON" in result["warnings"][0]


def test_unexpected_json_shape_is_not_promoted_to_statistics():
    payload = {"items": [{"amount": 100}, {"amount": 200}]}
    result = normalize_json_payload(payload, "https://example.org/data")
    assert result["normalization_method"] == "generic_json"
    assert result["statistical_observations"] == []
    assert len(result["normalized_records"]) == 2


def test_generic_json_supports_explicit_dotted_field_mapping():
    payload = {"results": [{"geo": {"name": "Somalia"}, "metric": "GDP", "amount": 4.2}]}
    result = normalize_json_payload(
        payload, "https://example.org/data",
        field_mapping={"geography": "geo.name", "value": "amount"},
    )
    assert result["normalized_records"][0]["mapped_fields"] == {
        "geography": "Somalia", "value": 4.2
    }


def test_pagination_metadata_reports_next_page():
    result = normalize_json_payload(wb_payload(page=2, pages=4), WB_URL)
    assert result["pagination"]["page"] == 2
    assert result["pagination"]["pages"] == 4
    assert result["pagination"]["has_more"] is True
    assert result["pagination"]["next_page"] == 3


def test_duplicate_observations_are_preserved_and_flagged():
    row = wb_row()
    result = normalize_json_payload(wb_payload([row, row]), WB_URL)
    observations = result["statistical_observations"]
    assert len(observations) == 2
    assert any("Duplicate" in warning for warning in observations[1]["quality_warnings"])


def test_original_unit_status_and_precision_are_preserved():
    result = normalize_json_payload(
        wb_payload([wb_row(unit="US dollars", obs_status="A", decimal=2)]), WB_URL
    )
    row = result["statistical_observations"][0]
    assert row["unit"] == "US dollars"
    assert row["observation_status"] == "A"
    assert row["decimal"] == 2


def test_payload_limit_returns_warning_without_partial_silent_output():
    result = normalize_json_payload(wb_payload(), WB_URL, max_bytes=10)
    assert result["normalization_status"] == "limited"
    assert result["statistical_observations"] == []
    assert "exceeds normalization limit" in result["warnings"][0]
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert result["extraction_warnings"] == result["warnings"]


def test_max_record_limit_is_explicit():
    result = normalize_json_payload(wb_payload([wb_row(), wb_row(date="2023")]), WB_URL, max_records=1)
    assert len(result["statistical_observations"]) == 1
    assert result["warnings"]


def test_csv_and_json_export_keep_normalized_fields():
    result = normalize_json_payload(wb_payload(), WB_URL)
    rows = result["statistical_observations"]
    encoded_json = observations_to_json(rows)
    assert json.loads(encoded_json)[0]["source_url"] == WB_URL
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["country", "indicator_code", "year", "value", "unit"])
    writer.writeheader()
    writer.writerows({key: row.get(key) for key in writer.fieldnames} for row in rows)
    exported = list(csv.DictReader(io.StringIO(buffer.getvalue())))
    assert exported[0]["indicator_code"] == "NY.GDP.MKTP.CD"
    assert exported[0]["year"] == "2024"


def test_existing_json_engine_and_generic_array_extractor_remain_compatible():
    plan = ExtractionPlan(fields=["title", "text", "tables"])
    payload = {"items": [{"name": "Alpha"}, {"name": "Beta"}]}
    extracted = extract_response(
        json.dumps(payload).encode(), "application/json", "https://example.org/items.json",
        plan, html_extractor=lambda *args: {}, pdf_extractor=lambda *args: {},
    )
    assert extracted["document_type"] == "json"
    assert extracted["json_data"] == payload
    assert len(extract_json_records(payload, "https://example.org/items.json")) == 2



def test_generic_api_metadata_and_pagination_are_detected():
    payload = {
        "meta": {"page": 1, "total_pages": 3, "limit": 20, "total_count": 50},
        "results": [{"name": "A"}, {"name": "B"}],
    }
    result = normalize_json_payload(payload, "https://example.org/api")
    assert result["metadata"]["total_pages"] == 3
    assert result["pagination"]["has_more"] is True
    assert result["pagination"]["next_page"] == 2
    assert result["pagination"]["total"] == 50


def test_missing_world_bank_identifier_fields_are_flagged_and_retained():
    row = {"date": "2022", "value": 3.1, "unit": "%", "indicator": {}, "country": {}}
    result = normalize_json_payload(wb_payload([row]), WB_URL)
    observation = result["statistical_observations"][0]
    assert observation["indicator"] is None
    assert observation["country"] is None
    assert any("Indicator identifier is missing" in item for item in observation["quality_warnings"])
    assert any("Country identifier is missing" in item for item in observation["quality_warnings"])



def test_empty_string_unit_is_preserved_without_missing_unit_warning():
    result = normalize_json_payload(wb_payload([wb_row(unit="")]), WB_URL)
    observation = result["statistical_observations"][0]
    assert observation["unit"] == ""
    assert not any("Unit field is not supplied" in item for item in observation["quality_warnings"])


def test_non_finite_numeric_strings_are_not_accepted_as_observations():
    result = normalize_json_payload(wb_payload([wb_row(value="NaN")]), WB_URL)
    observation = result["statistical_observations"][0]
    assert observation["value"] is None
    assert observation["source_value"] == "NaN"
    assert any("not numeric" in item for item in observation["quality_warnings"])



def test_duplicate_observations_across_pages_are_flagged_without_dropping_rows():
    first = normalize_json_payload(wb_payload([wb_row()]), WB_URL)["statistical_observations"][0]
    second_url = WB_URL + "&page=2"
    second = normalize_json_payload(wb_payload([wb_row()]), second_url)["statistical_observations"][0]
    combined = flag_duplicate_observations([first, second])
    assert len(combined) == 2
    assert any("across collected API pages" in warning for warning in combined[1]["quality_warnings"])
    assert combined[0]["quality_warnings"] == first["quality_warnings"]



def test_world_bank_source_provider_and_update_metadata_are_preserved():
    result = normalize_json_payload(wb_payload(), WB_URL)
    row = result["statistical_observations"][0]
    assert row["source_provider"] == "World Bank"
    assert row["source_database_id"] == "2"
    assert row["source_last_updated"] == "2026-10-15"
    assert row["source_api_page"] == 1
    assert row["source_api_pages"] == 2


def test_generic_json_field_mapping_promotes_only_explicit_complete_observations():
    payload = {
        "results": [{
            "series": {"name": "GDP growth", "code": "GDP_GROWTH"},
            "country": {"name": "Somalia", "iso3": "SOM"},
            "period": "2025",
            "amount": "3.1",
            "unit": "%",
        }]
    }
    result = normalize_json_payload(
        payload,
        "https://example.org/api/gdp",
        field_mapping={
            "indicator": "series.name",
            "indicator_code": "series.code",
            "geography": "country.name",
            "country_iso3_code": "country.iso3",
            "year": "period",
            "value": "amount",
            "unit": "unit",
        },
    )
    assert len(result["statistical_observations"]) == 1
    row = result["statistical_observations"][0]
    assert row["indicator"] == "GDP growth"
    assert row["country"] == "Somalia"
    assert row["country_code"] == "SOM"
    assert row["year"] == 2025
    assert str(row["value"]) == "3.1"
    assert row["unit"] == "%"
    assert row["extraction_method"] == "generic_json_field_mapping"


def test_generic_json_field_mapping_does_not_promote_incomplete_context():
    payload = {"results": [{"metric": "GDP", "period": "2025", "amount": 3.1}]}
    result = normalize_json_payload(
        payload,
        "https://example.org/api",
        field_mapping={"indicator": "metric", "year": "period", "value": "amount"},
    )
    assert result["statistical_observations"] == []
    assert len(result["normalized_records"]) == 1



def test_observation_exports_round_trip_unicode_null_empty_decimal_and_provenance():
    from decimal import Decimal
    from webscout.json_normalizer import observations_to_csv

    observations = [
        {
            "country": "Soomaaliya — الصومال",
            "value": Decimal("1234567890.123456789"),
            "unit": "",
            "source_value": None,
            "source_url": "https://example.org/data?a=1&b=2",
            "evidence": {"title": "Warbixin, تقرير", "note": "line one\\nline two"},
            "evidence_hash": "abc123",
            "record_id": "record-1",
            "extraction_method": "fixture",
            "verified": True,
        },
        {
            "country": "Kenya",
            "value": Decimal("0.000000001"),
            "unit": "%",
            "source_value": "0.000000001",
            "source_url": "https://example.org/kenya",
            "evidence": {"title": "GDP"},
            "evidence_hash": "def456",
            "record_id": "record-2",
            "extraction_method": "fixture",
            "verified": False,
            "additional_field": "preserve-me",
        },
    ]

    json_rows = json.loads(observations_to_json(observations), parse_float=Decimal)
    csv_rows = list(csv.DictReader(io.StringIO(observations_to_csv(observations))))

    assert len(json_rows) == len(csv_rows) == 2
    assert json_rows[0]["country"] == csv_rows[0]["country"] == "Soomaaliya — الصومال"
    assert json_rows[0]["value"] == Decimal("1234567890.123456789")
    assert csv_rows[0]["value"] == "1234567890.123456789"
    assert json_rows[1]["value"] == Decimal("0.000000001")
    assert csv_rows[1]["value"] == "1E-9" or csv_rows[1]["value"] == "0.000000001"
    assert csv_rows[0]["unit"] == ""  # Empty string remains distinct from null.
    assert csv_rows[0]["source_value"] == r"\N"
    assert csv_rows[0]["source_url"] == observations[0]["source_url"]
    assert json.loads(csv_rows[0]["evidence"]) == observations[0]["evidence"]
    assert csv_rows[0]["evidence_hash"] == "abc123"
    assert csv_rows[0]["record_id"] == "record-1"
    assert csv_rows[0]["extraction_method"] == "fixture"
    assert csv_rows[0]["verified"] == "true"
    assert csv_rows[1]["verified"] == "false"
    assert csv_rows[1]["additional_field"] == "preserve-me"


def test_observation_export_handles_csv_delimiters_quotes_and_multiline_text():
    from webscout.json_normalizer import observations_to_csv

    observations = [{
        "country": 'Congo, "Republic"',
        "evidence": {"excerpt": "first line\\nsecond, line"},
        "record_id": "r-1",
    }]
    exported = list(csv.DictReader(io.StringIO(observations_to_csv(observations))))
    assert len(exported) == 1
    assert exported[0]["country"] == 'Congo, "Republic"'
    assert json.loads(exported[0]["evidence"])["excerpt"] == "first line\\nsecond, line"
