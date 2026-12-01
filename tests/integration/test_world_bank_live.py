"""Opt-in live World Bank API smoke tests.

Run with WEBSCOUT_LIVE_API_TESTS=1 python -m pytest -q tests/integration.
These tests use public endpoints and are intentionally excluded from routine CI.
"""
import os
import time

import httpx
import pytest

from webscout.json_normalizer import normalize_json_payload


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
def test_live_world_bank_indicator_endpoint_normalizes(url):
    time.sleep(1)
    response = httpx.get(url, timeout=30, follow_redirects=False, headers={"User-Agent": "WebScoutAI/1.0 (public research)"})
    response.raise_for_status()
    payload = response.json()
    result = normalize_json_payload(payload, url, retrieval_metadata={
        "http_status": response.status_code,
        "content_type": response.headers.get("content-type"),
        "etag": response.headers.get("etag"),
        "last_modified": response.headers.get("last-modified"),
    })
    assert result["normalization_method"] == "world_bank_api"
    assert result["source_url"] == url
    assert result["metadata"].get("page") is not None
    assert result["pagination"].get("pages") is not None
    assert result["statistical_observations"] or result["metadata"].get("total") == 0
    for row in result["statistical_observations"]:
        assert row["indicator_code"]
        assert row["country_code"] == "SOM"
        assert row["year"] is None or 1900 <= row["year"] <= 2100
        assert row["source_url"] == url
        assert row["source_evidence"] is not None
