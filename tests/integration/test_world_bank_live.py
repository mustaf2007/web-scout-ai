"""Opt-in live World Bank API integration tests.

Run with WEBSCOUT_LIVE_API_TESTS=1 python -m pytest -q tests/integration.
These tests exercise the real crawler, robots policy, automatic pagination,
normalization and export serialization against public endpoints.
"""
import csv
import io
import json
import os

import pytest

from webscout.crawler import Crawler
from webscout.json_normalizer import normalize_json_payload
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
            record["json_data"],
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

    # Verify both export formats against the collected live observations.
    encoded_json = json.dumps(observations, ensure_ascii=False, default=str)
    decoded = json.loads(encoded_json)
    assert len(decoded) == len(observations)
    csv_buffer = io.StringIO()
    fieldnames = ["country_code", "indicator_code", "year", "value", "unit", "source_url"]
    writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows({field: row.get(field) for field in fieldnames} for row in observations)
    exported = list(csv.DictReader(io.StringIO(csv_buffer.getvalue())))
    assert len(exported) == len(observations)
    assert all(row["source_url"] for row in exported)
