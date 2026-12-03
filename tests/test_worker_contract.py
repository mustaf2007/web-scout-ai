from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from webscout.worker_contract import CollectionJob


def valid_payload():
    return {
        "schema_version": 1,
        "job_id": str(uuid4()),
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "start_urls": ["https://example.org/research"],
        "crawl": {"max_pages": 12, "max_depth": 2},
        "extraction": {"goal": "Find annual GDP observations", "fields": ["title", "text"]},
    }


def test_valid_job_parses_and_normalizes_url():
    job = CollectionJob.model_validate(valid_payload())
    assert job.start_urls == ["https://example.org/research"]
    assert job.crawl.obey_robots is True
    assert job.crawl.same_host_only is True
    assert job.render_javascript is False


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://127.0.0.1/",
    "http://localhost/",
    "https://user:password@example.org/",
])
def test_rejects_unsafe_url_shapes(url):
    payload = valid_payload()
    payload["start_urls"] = [url]
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)


def test_rejects_too_many_start_urls():
    payload = valid_payload()
    payload["start_urls"] = [f"https://example.org/{i}" for i in range(11)]
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)


def test_rejects_duplicate_normalized_urls():
    payload = valid_payload()
    payload["start_urls"] = ["https://example.org/a#one", "https://example.org/a#two"]
    with pytest.raises(ValidationError, match="unique"):
        CollectionJob.model_validate(payload)


def test_rejects_naive_submission_timestamp():
    payload = valid_payload()
    payload["submitted_at"] = "2026-12-03T11:00:00"
    with pytest.raises(ValidationError, match="timezone"):
        CollectionJob.model_validate(payload)


def test_rejects_attempt_to_enable_browser_or_ocr():
    for field in ("render_javascript", "ocr_scanned_pdfs", "ocr_images"):
        payload = valid_payload()
        payload[field] = True
        with pytest.raises(ValidationError):
            CollectionJob.model_validate(payload)


def test_rejects_disabling_robots_or_same_host_policy():
    payload = valid_payload()
    payload["crawl"] = {"obey_robots": False}
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)

    payload = valid_payload()
    payload["crawl"] = {"same_host_only": False}
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)


def test_rejects_unknown_fields():
    payload = valid_payload()
    payload["shell_command"] = "unsafe"
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)


def test_rejects_unbounded_limits():
    payload = valid_payload()
    payload["crawl"] = {"max_pages": 5000}
    with pytest.raises(ValidationError):
        CollectionJob.model_validate(payload)


from webscout.worker_contract import CollectionResult


def valid_result_payload(**overrides):
    payload = {
        "schema_version": 1,
        "job_id": str(uuid4()),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "status": "succeeded",
        "records": [{"source_url": "https://example.org/report", "title": "Annual report"}],
        "logs": ["Collected https://example.org/report (html)"],
    }
    payload.update(overrides)
    return payload


def test_valid_worker_result_parses_and_round_trips_json():
    result = CollectionResult.model_validate(valid_result_payload())
    restored = CollectionResult.model_validate_json(result.model_dump_json())
    assert restored.job_id == result.job_id
    assert restored.records[0]["title"] == "Annual report"
    assert restored.status == "succeeded"


def test_worker_result_requires_timezone_aware_completion_time():
    payload = valid_result_payload(completed_at="2026-12-03T11:00:00")
    with pytest.raises(ValidationError, match="timezone"):
        CollectionResult.model_validate(payload)


@pytest.mark.parametrize("source_url", [
    "file:///etc/passwd",
    "http://127.0.0.1/private",
    "https://user:password@example.org/report",
])
def test_worker_result_rejects_unsafe_record_source_urls(source_url):
    payload = valid_result_payload(records=[{"source_url": source_url}])
    with pytest.raises(ValidationError):
        CollectionResult.model_validate(payload)


def test_worker_result_requires_source_url_on_every_record():
    payload = valid_result_payload(records=[{"title": "Missing provenance"}])
    with pytest.raises(ValidationError, match="source_url"):
        CollectionResult.model_validate(payload)


def test_failed_worker_result_cannot_claim_collected_records():
    payload = valid_result_payload(status="failed")
    with pytest.raises(ValidationError, match="cannot contain"):
        CollectionResult.model_validate(payload)


def test_partial_worker_result_can_preserve_records_after_failure():
    result = CollectionResult.model_validate(valid_result_payload(status="partial"))
    assert result.status == "partial"
    assert len(result.records) == 1


def test_worker_result_bounds_record_and_log_counts():
    payload = valid_result_payload(records=[{"source_url": "https://example.org"}] * 51)
    with pytest.raises(ValidationError):
        CollectionResult.model_validate(payload)

    payload = valid_result_payload(logs=["ok"] * 501)
    with pytest.raises(ValidationError):
        CollectionResult.model_validate(payload)


def test_worker_result_rejects_unknown_fields():
    payload = valid_result_payload(shell_command="unsafe")
    with pytest.raises(ValidationError):
        CollectionResult.model_validate(payload)
