"""Opt-in live World Bank API integration tests.

Run with WEBSCOUT_LIVE_API_TESTS=1 python -m pytest -q tests/integration.
These tests exercise the real crawler, robots policy, automatic pagination,
normalization and export serialization against public endpoints.
"""
import csv
import io
import json
import os
from decimal import Decimal

import pytest

from webscout.crawler import Crawler
from webscout.json_normalizer import normalize_json_payload, observations_to_csv, observations_to_json
from webscout.models import CrawlConfig, ExtractionPlan


pytestmark = pytest.mark.skipif(
    os.getenv("WEBSCOUT_LIVE_API_TESTS") != "1",
    reason="Set WEBSCOUT_LIVE_API_TESTS=1 to run live public API tests",
)

ENDPOINTS = [
    "https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.MKTP.KD.ZG?format=json",
    "https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.MKTP.CD?format=json",
    "https://api.worldbank.org/v2/country/SOM/indicator/NY.GDP.PCAP.CD?format=json",
]


@pytest.mark.parametrize("url", ENDPOINTS)
def test_live_world_bank_endpoint_crawls_all_pages_normalizes_and_exports(url):
    crawler = Crawler(
        CrawlConfig(
            max_pages=50,
            max_depth=0,
            delay_seconds=1.0,
            timeout_seconds=30.0,
            discovery_mode="seed_only",
            obey_robots=True,
            same_host_only=True,
        )
    )
    records = crawler.run([url], ExtractionPlan())
    json_records = [record for record in records if record.get("document_type") == "json"]
    if not json_records and any("Robots.txt disallowed" in item or "Could not verify robots.txt" in item for item in crawler.logs):
        pytest.skip("Robots policy did not permit or could not verify access to this endpoint. Crawler logs: " + " | ".join(crawler.logs))
    assert json_records, "\n".join(crawler.logs)

    normalized_pages = [
        normalize_json_payload(
            record.get("_json_raw_text") or record["json_data"],
            record["source_url"],
            retrieval_metadata=record.get("provenance", {}),
        )
        for record in json_records
    ]
    assert all(result["normalization_method"] == "world_bank_api" for result in normalized_pages)
    expected_pages = max(int(result["pagination"]["pages"]) for result in normalized_pages)
    collected_pages = {
        int(result["pagination"]["page"])
        for result in normalized_pages
        if result["pagination"].get("page") is not None
    }
    assert collected_pages == set(range(1, expected_pages + 1))

    observations = [
        observation
        for result in normalized_pages
        for observation in result["statistical_observations"]
    ]
    assert observations
    assert all(row["indicator_code"] for row in observations)
    assert all(row["country_code"] == "SOM" for row in observations)
    assert all(row["source_url"] for row in observations)
    assert all(row["source_evidence"] is not None for row in observations)
    assert all(row["source_value"] is None or row["value"] is not None for row in observations)

    # Verify both export formats against the exact source values and full provenance.
    encoded_json = observations_to_json(observations)
    decoded = json.loads(encoded_json, parse_float=Decimal)
    csv_text = observations_to_csv(observations)
    exported = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(decoded) == len(exported) == len(observations)
    assert list(decoded[0]) == list(exported[0])
    for json_row, csv_row in zip(decoded, exported):
        expected_value = r"\\N" if json_row["value"] is None else str(json_row["value"])
        assert csv_row["value"] == expected_value
        assert csv_row["source_url"] == json_row["source_url"]
        assert csv_row["evidence_hash"] == json_row["evidence_hash"]
        assert csv_row["record_id"] == json_row["record_id"]
        assert csv_row["extraction_method"] == json_row["extraction_method"]
        assert csv_row["unit"] == (r"\\N" if json_row["unit"] is None else json_row["unit"])
        assert csv_row["observation_status"] == (
            r"\\N" if json_row["observation_status"] is None else json_row["observation_status"]
        )
        if json_row["source_value"] is not None:
            assert json_row["value"] == json_row["source_value"]
        assert json.loads(csv_row["source_evidence"], parse_float=Decimal) == json_row["source_evidence"]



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
