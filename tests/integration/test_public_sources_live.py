"""Opt-in integration smoke tests across independent public source formats.

Run with WEBSCOUT_LIVE_SOURCE_TESTS=1 python -m pytest -q tests/integration/test_public_sources_live.py.
These tests exercise the real HTTP client, robots policy, crawler dispatch and
format parsers. They intentionally use pinned public fixtures where possible.
"""
import os

import pytest

from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan


pytestmark = pytest.mark.skipif(
    os.getenv("WEBSCOUT_LIVE_SOURCE_TESTS") != "1",
    reason="Set WEBSCOUT_LIVE_SOURCE_TESTS=1 to run public-source integration tests",
)

DATASET_COMMIT = "0c447c47b757ad74edecab31f0d72f849d2e67c2"
APP_COMMIT = "8a67fe9ea351d7b66177d2d254869e4bee41b585"

PUBLIC_SOURCES = [
    pytest.param(
        "https://example.com/",
        "html",
        "text/html",
        "text",
        id="html-w3c-specification",
    ),
    pytest.param(
        "https://www.w3.org/2001/XMLSchema.xsd",
        "xml",
        "application/xml",
        "text",
        id="xml-w3c-schema",
    ),
    pytest.param(
        f"https://raw.githubusercontent.com/plotly/datasets/{DATASET_COMMIT}/iris.csv",
        "csv",
        None,
        "tables",
        id="csv-pinned-github-dataset",
    ),
    pytest.param(
        f"https://raw.githubusercontent.com/mustaf2007/web-scout-ai/{APP_COMMIT}/tests/fixtures/somalia_gdp_world_bank.json",
        "json",
        None,
        "json_data",
        id="json-pinned-project-fixture",
    ),
    pytest.param(
        "https://api.open-meteo.com/v1/forecast?latitude=52.52&longitude=13.41&current=temperature_2m",
        "json",
        "application/json",
        "json_data",
        id="json-open-meteo-public-api",
    ),
    pytest.param(
        "https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf",
        "pdf",
        "application/pdf",
        "page_count",
        id="pdf-w3c-sample",
    ),
]


def _collect(url: str):
    crawler = Crawler(
        CrawlConfig(
            max_pages=1,
            max_depth=0,
            delay_seconds=0.5,
            timeout_seconds=30.0,
            discovery_mode="seed_only",
            obey_robots=True,
            same_host_only=True,
        )
    )
    records = crawler.run(
        [url],
        ExtractionPlan(fields=["title", "description", "headings", "text", "tables"]),
    )
    return records, crawler.logs


@pytest.mark.parametrize("url,expected_type,expected_content_type,expected_field", PUBLIC_SOURCES)
def test_public_source_is_collected_and_has_completeness_metadata(
    url, expected_type, expected_content_type, expected_field
):
    records, logs = _collect(url)

    if not records and any(
        "Robots.txt disallowed" in item or "Could not verify robots.txt" in item
        for item in logs
    ):
        pytest.skip("Source access could not be established under robots policy: " + " | ".join(logs))
    if not records and any("HTTP 403" in item or "HTTP 429" in item for item in logs):
        pytest.skip("The public provider denied or rate-limited this request: " + " | ".join(logs))

    assert len(records) == 1, "\\n".join(logs)
    record = records[0]
    assert record["document_type"] == expected_type
    assert record["source_url"] == url
    assert record["status_code"] == 200
    assert record["provenance"]["source_url"] == url
    assert record["completeness_status"] in {"complete", "partial"}
    assert isinstance(record["is_truncated"], bool)
    assert isinstance(record["extraction_warnings"], list)
    if expected_content_type:
        assert record["content_type"].startswith(expected_content_type)
    assert expected_field in record
    if expected_type == "csv":
        assert record["tables"] and len(record["tables"][0]) > 1
        assert "sepal" in " ".join(str(cell) for row in record["tables"][0][:2] for cell in row).lower()
    elif expected_type == "html":
        assert "example domain" in record["text"].lower()
    elif expected_type == "xml":
        assert "schema" in record["text"].lower()
    elif expected_type == "json":
        assert record["json_data"] is not None
        if "api.open-meteo.com" in url:
            assert "current" in record["json_data"]
            assert "temperature_2m" in record["json_data"]["current"]
    elif expected_type == "pdf":
        assert record["page_count"] >= 1
    else:
        assert record.get("text") or record.get("tables")
    assert any(f"Collected {url}" in item for item in logs)
