import pytest

from webscout.safety import UnsafeURLError, validate_public_url


def test_accepts_public_url_without_dns():
    assert validate_public_url("https://example.com/path#section", resolve_dns=False) == "https://example.com/path"


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com",
        "http://localhost",
        "http://127.0.0.1",
        "http://192.168.1.1",
        "http://user:pass@example.com",
        "http://example.com:99999",
    ],
)
def test_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeURLError):
        validate_public_url(url, resolve_dns=False)


def test_rejects_hostname_with_no_dns_answers(monkeypatch):
    import webscout.safety as safety

    monkeypatch.setattr(safety.socket, "getaddrinfo", lambda *args, **kwargs: [])
    with pytest.raises(UnsafeURLError, match="did not resolve to a public IP"):
        validate_public_url("https://empty-dns.example")


def test_rejects_hostname_with_mixed_public_and_private_dns_answers(monkeypatch):
    import webscout.safety as safety

    public_answer = (2, 1, 6, "", ("8.8.8.8", 443))
    private_answer = (2, 1, 6, "", ("10.0.0.8", 443))
    monkeypatch.setattr(
        safety.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [public_answer, private_answer],
    )
    with pytest.raises(UnsafeURLError, match="non-public IP"):
        validate_public_url("https://mixed-dns.example")
