import csv
import io
import json
from decimal import Decimal
from pathlib import Path

from webscout.json_normalizer import (
    collect_statistical_observations,
    count_unique_extracted_records,
    normalize_json_payload,
    observations_to_csv,
    observations_to_json,
)

WB_URL = (
    "https://api.worldbank.org/v2/country/SOM/indicator/"
    "NY.GDP.MKTP.CD?format=json&per_page=100"
)


def _world_bank_fixture():
    # The fixture wrapper supplies only the requested per_page value; page counts
    # were not included in the original TSV and therefore remain null.
    fixture_path = Path(__file__).parent / "fixtures" / "somalia_gdp_world_bank.json"
    return fixture_path.read_text(encoding="utf-8")


def _source_export_rows():
    export_path = Path(__file__).parent / "fixtures" / "somalia_gdp_world_bank_export.tsv"
    with export_path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source, delimiter="\t"))


def test_somalia_world_bank_regression_has_66_continuous_observations():
    result = normalize_json_payload(_world_bank_fixture(), WB_URL)
    observations = result["statistical_observations"]

    assert result["normalization_method"] == "world_bank_api"
    assert result["raw_record_count"] == 66
    assert len(observations) == 66
    assert {row["quality_status"] for row in observations} == {"needs_review"}
    assert sorted(row["year"] for row in observations) == list(range(1960, 2026))
    assert all(row["source_url"] == WB_URL for row in observations)
    assert all(row["evidence_hash"] and row["record_id"] for row in observations)

    # Compare against the user's original TSV export, not generated sample values.
    source_rows = _source_export_rows()
    assert len(source_rows) == 66
    source_by_year = {int(row["date"]): row for row in source_rows}
    for row in observations:
        source = source_by_year[row["year"]]
        source_evidence = json.loads(source["evidence_text"], parse_float=Decimal)
        assert row["value"] == source_evidence["value"]
        assert row["evidence_hash"] == source["evidence_hash"]
        assert row["record_id"] == source["record_id"]
        assert row["source_url"] == source["source_url"]


def test_world_bank_numeric_values_retain_exact_fractional_precision():
    observations = normalize_json_payload(
        _world_bank_fixture(), WB_URL
    )["statistical_observations"]
    by_year = {row["year"]: row for row in observations}

    assert by_year[2025]["value"] == Decimal("12995200000.2658")
    assert by_year[2017]["value"] == Decimal("7621501710.0012")
    assert by_year[1992]["value"] == Decimal("709297578.5")
    assert by_year[2025]["source_value"] == Decimal("12995200000.2658")
    assert by_year[2025]["decimal"] == 0


def test_world_bank_country_indicator_and_source_fields_are_complete_without_invention():
    row = normalize_json_payload(
        _world_bank_fixture(), WB_URL
    )["statistical_observations"][0]

    assert row["country"] == "Somalia, Fed. Rep."
    assert row["country_id"] == "SO"
    assert row["country_iso3_code"] == "SOM"
    assert row["indicator"] == "GDP (current US$)"
    assert row["indicator_code"] == "NY.GDP.MKTP.CD"
    assert row["unit"] == ""
    assert row["observation_status"] == ""
    assert row["source_organization"] is None
    assert row["source_url"] == WB_URL
    assert "Unit field is blank" in " ".join(row["quality_warnings"])
    assert row["extraction_method"] == "world_bank_api"
    assert row["evidence"] and row["evidence_hash"] and row["record_id"]


def test_null_world_bank_values_are_retained_and_counted_as_incomplete():
    fixture = json.loads(_world_bank_fixture(), parse_float=Decimal)
    fixture[1][0]["value"] = None
    result = normalize_json_payload(json.dumps(fixture, default=str), WB_URL)
    row = result["statistical_observations"][0]

    assert len(result["statistical_observations"]) == 66
    assert row["value"] is None
    assert row["source_value"] is None
    assert result["missing_value_count"] == 1
    assert row["quality_status"] == "incomplete"


def test_world_bank_duplicates_are_retained_and_flagged():
    fixture = json.loads(_world_bank_fixture(), parse_float=Decimal)
    fixture[1].append(dict(fixture[1][0]))
    result = normalize_json_payload(json.dumps(fixture, default=str), WB_URL)

    assert len(result["statistical_observations"]) == 67
    assert any(
        "Duplicate" in warning
        for warning in result["statistical_observations"][-1]["quality_warnings"]
    )


def test_explicit_generic_api_mapping_can_create_statistical_observations():
    payload = {
        "results": [
            {
                "geo": {"name": "Somalia", "id": "SO"},
                "metric": {"name": "GDP growth", "code": "GDP_GROWTH"},
                "period": {"year": 2025},
                "measure": {"value": 3.25, "unit": "%"},
            }
        ]
    }
    result = normalize_json_payload(
        payload,
        "https://data.example.org/api/gdp",
        field_mapping={
            "country": "geo.name",
            "country_id": "geo.id",
            "indicator": "metric.name",
            "indicator_code": "metric.code",
            "year": "period.year",
            "value": "measure.value",
            "unit": "measure.unit",
        },
    )

    assert len(result["statistical_observations"]) == 1
    row = result["statistical_observations"][0]
    assert row["country"] == "Somalia"
    assert row["indicator"] == "GDP growth"
    assert row["year"] == 2025
    assert row["value"] == Decimal("3.25")
    assert row["unit"] == "%"
    assert row["source_provider"] is None


def test_json_and_csv_exports_keep_identical_records_fields_and_precision():
    observations = normalize_json_payload(
        _world_bank_fixture(), WB_URL
    )["statistical_observations"]

    json_rows = json.loads(observations_to_json(observations), parse_float=Decimal)
    csv_rows = list(csv.DictReader(io.StringIO(observations_to_csv(observations))))

    assert len(json_rows) == len(csv_rows) == 66
    assert list(json_rows[0]) == list(csv_rows[0])
    by_year_json = {row["year"]: row for row in json_rows}
    by_year_csv = {int(row["year"]): row for row in csv_rows}
    assert by_year_json[2025]["value"] == Decimal("12995200000.2658")
    assert by_year_csv[2025]["value"] == "12995200000.2658"
    assert by_year_csv[2025]["unit"] == ""
    assert by_year_csv[2025]["observation_status"] == ""
    assert by_year_json[2025]["source_url"] == by_year_csv[2025]["source_url"]


def test_collection_summary_includes_json_observations_once():
    raw_record = {
        "source_url": WB_URL,
        "document_type": "json",
        "json_data": {},
        "statistical_observations": [],
    }
    normalized = normalize_json_payload(_world_bank_fixture(), WB_URL)
    observations = collect_statistical_observations(
        [raw_record],
        [(raw_record, normalized)],
    )

    assert len(observations) == 66
    assert len({row["record_id"] for row in observations}) == 66
    universal_records = [{"record_id": row["record_id"]} for row in _source_export_rows()]
    assert count_unique_extracted_records(universal_records, observations) == 66



def test_csv_export_distinguishes_null_from_blank_source_fields():
    fixture = json.loads(_world_bank_fixture(), parse_float=Decimal)
    fixture[1][0]["value"] = None
    raw_payload = json.dumps(fixture, default=str)
    observations = normalize_json_payload(raw_payload, WB_URL)["statistical_observations"]

    csv_rows = list(csv.DictReader(io.StringIO(observations_to_csv(observations))))
    json_rows = json.loads(observations_to_json(observations))

    assert csv_rows[0]["value"] == r"\N"
    assert csv_rows[0]["unit"] == ""
    assert csv_rows[0]["observation_status"] == ""
    assert json_rows[0]["value"] is None
    assert json_rows[0]["unit"] == ""
    assert json_rows[0]["observation_status"] == ""



def test_generic_mapped_api_duplicate_observations_are_flagged():
    payload = {
        "results": [
            {"country": "Somalia", "indicator": "GDP", "year": 2025, "value": 3.1},
            {"country": "Somalia", "indicator": "GDP", "year": 2025, "value": 3.1},
        ]
    }
    result = normalize_json_payload(
        payload,
        "https://data.example.org/api",
        field_mapping={
            "country": "country",
            "indicator": "indicator",
            "year": "year",
            "value": "value",
        },
    )

    assert len(result["statistical_observations"]) == 2
    assert any(
        "Duplicate country-indicator-year" in warning
        for warning in result["statistical_observations"][1]["quality_warnings"]
    )



def test_total_extracted_record_count_deduplicates_universal_and_observation_views():
    universal = [{"record_id": "row-1"}, {"record_id": "row-2"}]
    observations = [
        {"record_id": "row-1"},
        {"record_id": "row-2"},
        {"record_id": "row-3"},
        {"year": 1990},
    ]

    assert count_unique_extracted_records(universal, observations) == 4
