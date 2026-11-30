import pytest
from pydantic import ValidationError
from webscout.models import CrawlConfig, ExtractionPlan


def test_crawl_limits_are_bounded():
    with pytest.raises(ValidationError):
        CrawlConfig(max_pages=500)
    with pytest.raises(ValidationError):
        CrawlConfig(delay_seconds=0.1)


def test_plan_filters_unknown_fields():
    plan = ExtractionPlan(fields=["title", "execute_python", "text"])
    assert plan.fields == ["title", "text"]


def test_discovery_scope_is_validated():
    assert CrawlConfig().discovery_mode == "relevant"
    assert CrawlConfig(discovery_mode="seed_only").discovery_mode == "seed_only"
    with pytest.raises(ValidationError):
        CrawlConfig(discovery_mode="unrestricted")
