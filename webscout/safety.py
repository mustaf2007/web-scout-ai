from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit


class UnsafeURLError(ValueError):
    """Raised when a URL is not safe to fetch."""


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate and normalize a public HTTP(S) URL, rejecting SSRF targets."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURLError("A URL is required.")
    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        raise UnsafeURLError("Only http:// and https:// URLs are supported.")
    if not parsed.hostname:
        raise UnsafeURLError("The URL must include a hostname.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs containing credentials are not allowed.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise UnsafeURLError("The URL contains an invalid port.") from exc
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
        raise UnsafeURLError("Local hostnames are not allowed.")

    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global:
            raise UnsafeURLError("Private, loopback, link-local and reserved IP addresses are not allowed.")
    elif resolve_dns:
        try:
            answers = socket.getaddrinfo(
                host,
                port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise UnsafeURLError(f"Could not resolve hostname: {host}") from exc
        if not answers:
            raise UnsafeURLError(f"Hostname did not resolve to a public IP address: {host}")
        for answer in answers:
            address = ipaddress.ip_address(answer[4][0])
            if not address.is_global:
                raise UnsafeURLError("The hostname resolves to a non-public IP address.")

    # Remove fragments; preserve query because it can be part of a public page URL.
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path or "/", parsed.query, ""))
