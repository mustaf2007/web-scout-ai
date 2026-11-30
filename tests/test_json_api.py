import json

from webscout.discovery import parse_json_document


def test_json_api_response_is_preserved_without_schema_inference():
    payload = {"results": [{"indicator": "GDP growth", "year": 2025, "value": 3.1}], "count": 1}
    record = parse_json_document(json.dumps(payload), "https://example.org/api/data.json")
    assert record["document_type"] == "json"
    assert record["source_url"] == "https://example.org/api/data.json"
    assert record["json_data"] == payload
    assert record["item_count"] == 1


def test_json_array_response_is_preserved():
    payload = [{"id": 1}, {"id": 2}]
    record = parse_json_document(json.dumps(payload), "https://example.org/api.json")
    assert record["json_data"] == payload
    assert record["item_count"] == 2
