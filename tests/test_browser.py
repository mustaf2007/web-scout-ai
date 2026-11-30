import pytest

from webscout.browser import browser_request_block_reason
from webscout.safety import validate_public_url


def test_allows_public_same_host_html_request(monkeypatch):
    monkeypatch.setattr("webscout.browser.validate_public_url", lambda value: validate_public_url(value, resolve_dns=False))
    assert browser_request_block_reason(
        "https://example.org/app.js",
        "script",
        allowed_hosts={"example.org"},
        request_count=1,
        max_requests=100,
    ) is None


@pytest.mark.parametrize(
    ("url", "resource_type", "allowed_hosts", "request_count", "expected"),
    [
        ("http://127.0.0.1/admin", "document", {"127.0.0.1"}, 1, "Private, loopback"),
        ("https://other.example/app.js", "script", {"example.org"}, 1, "Cross-host"),
        ("data:text/html,hello", "document", {"example.org"}, 1, "Only http"),
        ("https://example.org/photo.png", "image", {"example.org"}, 1, "resource type 'image'"),
        ("https://example.org/app.js", "script", {"example.org"}, 101, "request budget"),
    ],
)
def test_blocks_unsafe_or_unbounded_browser_requests(
    url, resource_type, allowed_hosts, request_count, expected, monkeypatch
):
    monkeypatch.setattr("webscout.browser.validate_public_url", lambda value: validate_public_url(value, resolve_dns=False))
    reason = browser_request_block_reason(
        url,
        resource_type,
        allowed_hosts=allowed_hosts,
        request_count=request_count,
        max_requests=100,
    )
    assert reason is not None
    assert expected.lower() in reason.lower()


def test_browser_request_limit_is_inclusive(monkeypatch):
    monkeypatch.setattr("webscout.browser.validate_public_url", lambda value: validate_public_url(value, resolve_dns=False))
    assert browser_request_block_reason(
        "https://example.org/app.js",
        "script",
        allowed_hosts={"example.org"},
        request_count=100,
        max_requests=100,
    ) is None
