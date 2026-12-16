from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .safety import UnsafeURLError, validate_public_url


class BrowserEngineUnavailable(RuntimeError):
    """Raised when Playwright or its Chromium browser cannot be installed."""


def browser_egress_isolation_enabled() -> bool:
    """Require an explicit deployment attestation before launching Chromium.

    URL validation inside the application cannot prevent DNS rebinding or enforce
    connection-time destination policy. This flag must only be enabled after the
    browser worker is covered by verified network-level egress enforcement.
    """
    return os.environ.get("WEBSCOUT_BROWSER_EGRESS_ISOLATED", "").strip().lower() in {
        "1", "true", "yes"
    }


_BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}


def browser_request_block_reason(
    url: str,
    resource_type: str,
    *,
    allowed_hosts: set[str],
    request_count: int,
    max_requests: int,
) -> str | None:
    """Return a reason to block an unsafe, excessive or nonessential request."""
    try:
        safe_url = validate_public_url(url)
    except UnsafeURLError as exc:
        return str(exc)
    host = urlsplit(safe_url).hostname or ""
    if host not in allowed_hosts:
        return "Cross-host browser resource blocked."
    if request_count > max_requests:
        return "Browser request budget exceeded."
    if resource_type in _BLOCKED_RESOURCE_TYPES:
        return f"Browser resource type '{resource_type}' is disabled."
    return None


def _install_chromium(playwright) -> None:
    executable = Path(playwright.chromium.executable_path)
    if executable.is_file():
        return
    try:
        result = subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BrowserEngineUnavailable(
            "Chromium is not installed and its first-run installation failed. "
            "Install it with 'python -m playwright install chromium'."
        ) from exc
    if result.returncode != 0 or not executable.is_file():
        detail = (result.stderr or result.stdout or "No installer details available.")[-1200:]
        raise BrowserEngineUnavailable(f"Could not install Chromium: {detail}")


def render_javascript_page(
    url: str,
    *,
    timeout_seconds: float,
    max_html_bytes: int,
    allowed_hosts: set[str],
    robots_allowed,
    max_requests: int = 100,
    log=None,
) -> dict:
    """Render one public HTML page with strict, bounded browser request routing.

    Redirects are disabled at the request layer. The caller may resolve a public
    redirect with its existing HTTP client first, then pass the final URL here.
    """
    if not browser_egress_isolation_enabled():
        raise BrowserEngineUnavailable(
            "JavaScript rendering is disabled because this deployment has not attested "
            "verified connection-time egress isolation for Chromium. Configure and test "
            "the browser worker's network boundary before setting "
            "WEBSCOUT_BROWSER_EGRESS_ISOLATED=1."
        )

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserEngineUnavailable(
            "JavaScript rendering requires Playwright. Install the optional browser dependency."
        ) from exc

    safe_url = validate_public_url(url)
    initial_host = urlsplit(safe_url).hostname or ""
    if initial_host not in allowed_hosts:
        raise UnsafeURLError("Browser navigation is outside the approved host list.")

    with sync_playwright() as playwright:
        _install_chromium(playwright)
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            context = browser.new_context(
                service_workers="block",
                accept_downloads=False,
                java_script_enabled=True,
            )
            page = context.new_page()
            request_count = 0
            blocked_count = 0
            total_response_bytes = 0
            max_total_response_bytes = max_html_bytes * 2
            timeout_ms = int(max(3.0, min(timeout_seconds, 45.0)) * 1000)

            def handle_route(route):
                nonlocal request_count, blocked_count, total_response_bytes
                request = route.request
                request_count += 1
                request_url = request.url
                try:
                    reason = browser_request_block_reason(
                        request_url,
                        request.resource_type,
                        allowed_hosts=allowed_hosts,
                        request_count=request_count,
                        max_requests=max_requests,
                    )
                    if reason:
                        blocked_count += 1
                        if log:
                            log(f"Browser request blocked: {request_url} ({reason})")
                        route.abort()
                        return
                    safe_request_url = validate_public_url(request_url)
                    if not robots_allowed(safe_request_url):
                        raise UnsafeURLError("robots.txt disallows this browser resource.")
                    # Fetch one hop only so redirects cannot escape URL/robots validation.
                    fetched = route.fetch(timeout=timeout_ms, max_redirects=0)
                    if fetched.status >= 300:
                        blocked_count += 1
                        if log:
                            log(f"Browser redirect or denied response blocked: {request_url} (HTTP {fetched.status})")
                        route.abort()
                        return
                    body = fetched.body()
                    if len(body) > max_html_bytes:
                        raise BrowserEngineUnavailable(
                            f"Browser resource exceeded the {max_html_bytes}-byte per-resource limit."
                        )
                    if total_response_bytes + len(body) > max_total_response_bytes:
                        raise BrowserEngineUnavailable(
                            f"Browser session exceeded the {max_total_response_bytes}-byte total response budget."
                        )
                    total_response_bytes += len(body)
                    route.fulfill(response=fetched)
                except Exception as exc:
                    blocked_count += 1
                    if log:
                        log(f"Browser request blocked: {request_url} ({type(exc).__name__}: {exc})")
                    try:
                        route.abort()
                    except Exception:
                        pass

            context.route("**/*", handle_route)
            page.set_default_navigation_timeout(timeout_ms)
            page.set_default_timeout(timeout_ms)
            response = page.goto(safe_url, wait_until="domcontentloaded", timeout=timeout_ms)
            if response is None:
                raise BrowserEngineUnavailable("The browser did not receive a main-document response.")
            status = response.status
            if status >= 300:
                raise BrowserEngineUnavailable(
                    f"Browser navigation returned HTTP {status}; redirects and denied responses are not followed."
                )
            try:
                page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 5000))
            except Exception:
                # Some public pages keep analytics or polling connections open.
                pass
            final_url = validate_public_url(page.url)
            if urlsplit(final_url).hostname not in allowed_hosts:
                raise UnsafeURLError("The browser ended on a host outside the approved host list.")
            html = page.content()
            encoded = html.encode("utf-8")
            if len(encoded) > max_html_bytes:
                raise BrowserEngineUnavailable(
                    f"Rendered HTML exceeded the {max_html_bytes}-byte output limit."
                )
            if log:
                log(
                    f"JavaScript rendering completed for {final_url}: "
                    f"{request_count} requests, {blocked_count} blocked."
                )
            return {
                "html": html,
                "url": final_url,
                "status_code": status,
                "content_type": response.headers.get("content-type", "text/html"),
                "request_count": request_count,
                "blocked_request_count": blocked_count,
                "response_bytes": total_response_bytes,
            }
        finally:
            browser.close()
