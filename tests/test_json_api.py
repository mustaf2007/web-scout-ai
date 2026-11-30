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


from webscout.crawler import Crawler
from webscout.models import CrawlConfig, ExtractionPlan


class JsonResponse:
    status_code = 200
    headers = {"content-type": "application/json"}
    content = json.dumps({"data": [{"indicator": "GDP", "year": 2025, "value": 3.1}]}).encode()
    text = content.decode()
    is_redirect = False

    def raise_for_status(self):
        pass


def test_crawler_collects_public_json_api_response(monkeypatch):
    import webscout.crawler as crawler_module
    monkeypatch.setattr(crawler_module, "validate_public_url", lambda value: value)

    class Client:
        def get(self, url, **kwargs):
            if url.endswith("robots.txt"):
                class Robots:
                    status_code = 404
                    text = ""
                return Robots()
            return JsonResponse()

    crawler = Crawler(CrawlConfig(max_pages=1, max_depth=0), client=Client(), sleep=lambda _: None)
    records = crawler.run(["https://example.org/api/data"], ExtractionPlan())
    assert len(records) == 1
    assert records[0]["document_type"] == "json"
    assert records[0]["json_data"]["data"][0]["indicator"] == "GDP"
