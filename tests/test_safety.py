import pytest
from webscout.safety import validate_public_url, UnsafeURLError


def test_accepts_public_url_without_dns():
    assert validate_public_url("https://example.com/path#section", resolve_dns=False) == "https://example.com/path"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com", "http://localhost", "http://127.0.0.1", "http://192.168.1.1", "http://user:pass@example.com", "http://example.com:99999"])
def test_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeURLError):
        validate_public_url(url, resolve_dns=False)
