from __future__ import annotations


def classify_http_response(status_code: int) -> tuple[str, str]:
    """Return a stable access category and safe next-step guidance."""
    if 200 <= status_code < 300:
        return "accessible", "The server returned a successful response."
    if status_code in (401, 403):
        return "access_restricted", "The server requires authorization or refused access. Use an authorized route, documented public API, or another permitted source; do not bypass access controls."
    if status_code == 406:
        return "not_acceptable", "The server could not provide an acceptable representation. Check its documented formats or use an official download/API; do not imitate browsers to evade restrictions."
    if status_code == 429:
        return "rate_limited", "The server is rate limiting requests. Stop and respect Retry-After or the site's published access policy."
    if status_code == 404:
        return "not_found", "The requested resource was not found. Check a public sitemap or links from an accessible page."
    if 500 <= status_code < 600:
        return "server_error", "The remote server reported an error. Record it and try again later only within the site's rate limits."
    if 300 <= status_code < 400:
        return "redirect", "The server supplied a redirect. Validate its destination and remain within the configured host policy."
    return "http_error", "The server returned an unsuccessful HTTP response. Review the status and site access policy."
