from __future__ import annotations

import time
from collections import deque
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from .extract import extract_page, discover_links
from .documents import extract_pdf_document
from .discovery import discover_feed_urls, parse_feed, parse_sitemap_locations
from .engines import extract_response, UnsupportedDocumentType
from .diagnostics import classify_http_response
from .planner import prioritize_discovered_urls, score_record_relevance
from .models import CrawlConfig, ExtractionPlan
from .safety import validate_public_url, UnsafeURLError
from .json_normalizer import normalize_json_payload
from .quality import validate_extraction_record
from .research_quality import extract_requested_year_window, prioritize_urls_by_date

USER_AGENT = "WebScoutAI/0.1 (+https://github.com/)"
MAX_START_URLS = 10


def _next_world_bank_page(record: dict) -> str | None:
    """Build the next page URL only for a recognized World Bank Indicators v2 response."""
    if record.get("document_type") != "json":
        return None
    source_url = str(record.get("source_url") or "")
    parts = urlsplit(source_url)
    if (
        parts.scheme != "https"
        or parts.hostname != "api.worldbank.org"
        or not parts.path.startswith("/v2/country/")
        or "/indicator/" not in parts.path
    ):
        return None
    normalized = normalize_json_payload(record.get("json_data"), source_url)
    if normalized.get("normalization_method") != "world_bank_api":
        return None
    pagination = normalized.get("pagination") or {}
    next_page = pagination.get("next_page")
    if not pagination.get("has_more") or not isinstance(next_page, int) or next_page < 2:
        return None
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key.lower() != "page"]
    query.append(("page", str(next_page)))
    candidate = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
    return validate_public_url(candidate)


def _next_generic_api_url(record: dict) -> str | None:
    """Follow only an explicit same-origin next URL exposed by a generic JSON API."""
    if record.get("document_type") != "json":
        return None
    source_url = str(record.get("source_url") or "")
    normalized = normalize_json_payload(record.get("json_data"), source_url)
    if normalized.get("normalization_method") != "generic_json":
        return None
    next_value = (normalized.get("pagination") or {}).get("next")
    if not isinstance(next_value, str) or not next_value.strip():
        return None
    raw_next = next_value.strip()
    # A cursor token is not a URL. Only follow an explicit absolute HTTP(S)
    # URL or an origin-relative path supplied by the API.
    if not raw_next.startswith("/") and not raw_next.lower().startswith(("http://", "https://")):
        return None
    source_parts = urlsplit(source_url)
    resolved_parts = urlsplit(urljoin(source_url, raw_next))
    if (
        resolved_parts.scheme != source_parts.scheme
        or resolved_parts.hostname != source_parts.hostname
        or resolved_parts.port != source_parts.port
    ):
        raise UnsafeURLError("Generic API pagination next URL must remain on the same origin.")
    return validate_public_url(urljoin(source_url, raw_next))


def _prioritize_sitemap_candidates(urls: list[str], plan: ExtractionPlan, mode: str) -> list[str]:
    """Apply an explicit research-year window before ordinary goal-term ranking."""
    window = extract_requested_year_window(plan.goal)
    if window:
        urls, _diagnostics = prioritize_urls_by_date(
            urls, start_date=window[0], end_date=window[1]
        )
    return prioritize_discovered_urls(urls, plan.goal_terms, mode)



class CrawlError(RuntimeError):
    pass


class Crawler:
    def __init__(self, config: CrawlConfig, *, client=None, sleep=time.sleep):
        self.config = config
        self._client = client
        self._sleep = sleep
        self._robots_cache: dict[str, RobotFileParser] = {}
        self._sitemap_cache: dict[str, list[str]] = {}
        self.logs: list[str] = []

    def _bounded_get(self, url: str, *, timeout: float, max_bytes: int | None = None):
        """Read an HTTP response incrementally and stop at the configured byte budget."""
        limit = max_bytes if max_bytes is not None else self.config.max_response_bytes
        if limit < 1:
            raise ValueError("max_bytes must be positive")
        client = self._client
        stream = getattr(client, "stream", None)
        if callable(stream):
            chunks: list[bytes] = []
            buffered = 0
            received = 0
            oversized = False
            with stream("GET", url, timeout=timeout, follow_redirects=False) as response:
                for chunk in response.iter_bytes():
                    if not chunk:
                        continue
                    received += len(chunk)
                    remaining = limit - buffered
                    if len(chunk) > remaining:
                        if remaining > 0:
                            chunks.append(chunk[:remaining])
                            buffered += remaining
                        oversized = True
                        break
                    chunks.append(chunk)
                    buffered += len(chunk)
                body = b"".join(chunks)
                # iter_bytes() yields decoded content. Remove wire-encoding and
                # transfer headers before constructing the buffered response, or
                # httpx may try to decompress the already-decoded bytes a second time.
                decoded_headers = {
                    key: value for key, value in response.headers.items()
                    if key.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
                }
                result = httpx.Response(
                    status_code=response.status_code,
                    headers=decoded_headers,
                    content=body,
                    request=response.request,
                )
            result.extensions["webscout_oversized"] = oversized
            result.extensions["webscout_bytes_read"] = received
            return result

        # Compatibility path for small deterministic fake clients used in tests.
        # Production httpx.Client always uses the streaming path above.
        response = client.get(url, timeout=timeout, follow_redirects=False)
        content = getattr(response, "content", b"")
        if len(content) <= limit:
            return response
        safe_headers = {
            key: value for key, value in response.headers.items()
            if key.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
        }
        result = httpx.Response(
            status_code=response.status_code,
            headers=safe_headers,
            content=content[:limit],
            request=httpx.Request("GET", url),
        )
        result.extensions["webscout_oversized"] = True
        result.extensions["webscout_bytes_read"] = len(content)
        return result

    @staticmethod
    def _response_oversized(response) -> bool:
        return bool(getattr(response, "extensions", {}).get("webscout_oversized", False))

    def _robots_allowed(self, url: str) -> bool:
        if not self.config.obey_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots_cache:
            parser = RobotFileParser()
            robots_url = f"{origin}/robots.txt"
            parser.set_url(robots_url)
            self._sitemap_cache[origin] = []
            try:
                response = self._bounded_get(
                    robots_url,
                    timeout=min(self.config.timeout_seconds, 8.0),
                    max_bytes=256_000,
                )
                if self._response_oversized(response):
                    parser.parse(["User-agent: *", "Disallow: /"])
                    self.logs.append(f"Robots.txt response exceeded 256000 bytes for {origin}; host paused for safety.")
                elif response.status_code == 200:
                    lines = response.text.splitlines()
                    parser.parse(lines)
                    self._sitemap_cache[origin] = [
                        line.split(":", 1)[1].strip()
                        for line in lines
                        if line.strip().lower().startswith("sitemap:")
                        and ":" in line
                    ][:10]
                elif response.status_code in (401, 403, 429):
                    parser.parse(["User-agent: *", "Disallow: /"])
                    self.logs.append(
                        f"Robots policy unavailable for {origin}: robots.txt returned HTTP {response.status_code}. "
                        "The host is paused because permission could not be verified; this response does not establish "
                        "an explicit Disallow rule, and WebScout will not attempt to bypass the restriction."
                    )
                elif response.status_code in (404, 410):
                    # Only an explicitly missing robots resource is treated as having
                    # no published rules. Other 4xx/5xx responses do not establish
                    # permission, so the host remains paused.
                    parser.parse(["User-agent: *", "Allow: /"])
                else:
                    # Any other unavailable or ambiguous robots response fails closed.
                    parser.parse(["User-agent: *", "Disallow: /"])
                    self.logs.append(
                        f"Could not verify robots.txt for {origin} "
                        f"(HTTP {response.status_code}); requests to this host are paused for safety."
                    )
            except Exception as exc:
                parser.parse(["User-agent: *", "Disallow: /"])
                self.logs.append(
                    f"Could not retrieve robots.txt for {origin} "
                    f"({type(exc).__name__}); requests to this host are paused for safety."
                )
            self._robots_cache[origin] = parser
        return self._robots_cache[origin].can_fetch(USER_AGENT, url)

    def _sitemap_page_urls(self, origin: str, host_allowlist: set[str]) -> list[str]:
        """Discover a bounded set of URLs from sitemap locations advertised in robots.txt."""
        results: list[str] = []
        pending = list(self._sitemap_cache.get(origin, []))
        seen_sitemaps: set[str] = set()
        while pending and len(results) < 200 and len(seen_sitemaps) < 5:
            sitemap_url = pending.pop(0)
            if sitemap_url in seen_sitemaps:
                continue
            seen_sitemaps.add(sitemap_url)
            try:
                safe_sitemap = validate_public_url(sitemap_url)
                if self.config.same_host_only and urlsplit(safe_sitemap).hostname not in host_allowlist:
                    self.logs.append(f"Skipped off-domain sitemap: {safe_sitemap}")
                    continue
                if not self._robots_allowed(safe_sitemap):
                    self.logs.append(f"Robots.txt disallowed sitemap: {safe_sitemap}")
                    continue
                response = self._bounded_get(
                    safe_sitemap,
                    timeout=self.config.timeout_seconds,
                )
                if self._response_oversized(response):
                    self.logs.append(f"Skipped oversized sitemap response: {safe_sitemap}")
                    self._sleep(self.config.delay_seconds)
                    continue
                if response.status_code != 200:
                    category, guidance = classify_http_response(response.status_code)
                    self.logs.append(
                        f"Sitemap discovery {category} (HTTP {response.status_code}): "
                        f"{safe_sitemap}. {guidance}"
                    )
                    self._sleep(self.config.delay_seconds)
                    continue
                if len(response.content) > self.config.max_response_bytes:
                    self.logs.append(f"Skipped oversized sitemap ({len(response.content)} bytes): {safe_sitemap}")
                    self._sleep(self.config.delay_seconds)
                    continue
                try:
                    page_urls, child_sitemaps = parse_sitemap_locations(response.content, limit=200)
                except ValueError:
                    # Some publishers advertise RSS/Atom feeds in a Sitemap: directive.
                    feed_record = parse_feed(response.content, safe_sitemap)
                    page_urls = [entry.get("url", "") for entry in feed_record.get("feed_entries", []) if entry.get("url")]
                    child_sitemaps = []
                    self.logs.append(
                        f"Recognized RSS/Atom feed advertised as a sitemap; using {len(page_urls)} feed entries: {safe_sitemap}"
                    )
                self._sleep(self.config.delay_seconds)
                for candidate in page_urls:
                    try:
                        safe_candidate = validate_public_url(candidate)
                    except UnsafeURLError:
                        continue
                    if self.config.same_host_only and urlsplit(safe_candidate).hostname not in host_allowlist:
                        continue
                    if safe_candidate not in results:
                        results.append(safe_candidate)
                for child in child_sitemaps:
                    if child not in seen_sitemaps and len(pending) < 10:
                        pending.append(child)
            except Exception as exc:
                self.logs.append(
                    f"Sitemap discovery failed for {sitemap_url}: {type(exc).__name__}: {exc}"
                )
        if results:
            self.logs.append(f"Sitemap discovery found {len(results)} candidate public URLs at {origin}.")
        return results

    def run(
        self,
        start_urls: list[str],
        plan: ExtractionPlan,
        *,
        render_javascript: bool = False,
        ocr_scanned_pdfs: bool = False,
        ocr_max_pages: int = 10,
        ocr_language: str = "eng",
        ocr_extract_tables: bool = False,
        ocr_images: bool = False,
        ocr_image_max_pages: int = 5,
    ) -> list[dict]:
        # Enforce the starting-URL cap at the crawler boundary as well as in
        # the Streamlit form, so direct Python/API callers cannot bypass it.
        if any(not isinstance(raw, str) for raw in start_urls):
            raise ValueError("Starting URLs must be strings.")
        normalized_start_urls = [raw.strip() for raw in start_urls if raw.strip()]
        if not normalized_start_urls:
            raise ValueError("Provide at least one starting URL.")
        if len(normalized_start_urls) > MAX_START_URLS:
            raise ValueError(
                f"For this release, provide no more than {MAX_START_URLS} starting URLs per run."
            )

        owned_client = self._client is None
        client = self._client or httpx.Client(
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/json,application/vnd.github+json,application/pdf,text/plain,text/markdown,text/x-markdown,application/markdown,text/csv,application/csv,application/rss+xml,application/atom+xml,application/xml,image/png,image/jpeg,image/tiff",
            },
            timeout=self.config.timeout_seconds,
            follow_redirects=False,
        )
        self._client = client
        queue = deque()
        for raw in normalized_start_urls:
            try:
                safe = validate_public_url(raw)
                queue.append((safe, 0))
            except UnsafeURLError as exc:
                self.logs.append(f"Blocked start URL {raw!r}: {exc}")
        visited, records = set(), []
        host_allowlist = {urlsplit(u).hostname for u, _ in queue}
        discovered_hosts: set[str] = set()
        # Keep part of the configured page budget available for links discovered
        # inside archive pages (especially direct PDFs and spreadsheets).
        sitemap_queue_limit = max(1, self.config.max_pages // 2)
        try:
            while queue and len(visited) < self.config.max_pages:
                url, depth = queue.popleft()
                if url in visited:
                    continue
                visited.add(url)
                if self.config.same_host_only and urlsplit(url).hostname not in host_allowlist:
                    self.logs.append(f"Skipped off-domain URL: {url}")
                    continue
                if not self._robots_allowed(url):
                    self.logs.append(f"Robots.txt disallowed: {url}")
                    continue
                try:
                    response = self._bounded_get(url, timeout=self.config.timeout_seconds)
                    if response.is_redirect:
                        target = str(response.headers.get("location", ""))
                        if not target:
                            self.logs.append(f"Redirect without Location: {url}")
                            continue
                        safe_target = validate_public_url(urljoin(url, target))
                        if self.config.same_host_only and urlsplit(safe_target).hostname not in host_allowlist:
                            self.logs.append(f"Blocked cross-domain redirect: {safe_target}")
                            continue
                        if not self._robots_allowed(safe_target):
                            self.logs.append(f"Redirect destination disallowed by robots.txt: {safe_target}")
                            continue
                        response = self._bounded_get(safe_target, timeout=self.config.timeout_seconds)
                        url = safe_target

                    if response.status_code >= 300:
                        category, guidance = classify_http_response(response.status_code)
                        if response.status_code == 403:
                            prefix = f"Access denied (HTTP 403): {url}"
                        elif response.status_code == 406:
                            prefix = f"HTTP 406 Not Acceptable: {url}"
                        elif response.status_code == 429:
                            prefix = f"HTTP 429 rate limited: {url}"
                        else:
                            prefix = f"{category.replace('_', ' ').title()} (HTTP {response.status_code}): {url}"
                        self.logs.append(
                            f"{prefix}. {guidance} WebScout will not attempt to bypass restrictions "
                            "and will not retry with evasion techniques."
                        )
                        # A denied page may still have an explicitly advertised public
                        # sitemap. Discover only those public URLs; do not retry the denied URL.
                        if response.status_code == 403 and depth < self.config.max_depth and self.config.discovery_mode != "seed_only":
                            host = urlsplit(url).hostname or ""
                            origin = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
                            if host not in discovered_hosts:
                                discovered_hosts.add(host)
                                for sitemap_url in _prioritize_sitemap_candidates(self._sitemap_page_urls(origin, host_allowlist), plan, self.config.discovery_mode):
                                    if (
                                        sitemap_url not in visited
                                        and len(queue) < sitemap_queue_limit
                                        and len(visited) + len(queue) < self.config.max_pages
                                    ):
                                        queue.append((sitemap_url, depth + 1))
                        self._sleep(self.config.delay_seconds)
                        continue
                    response.raise_for_status()
                    if self._response_oversized(response):
                        bytes_read = response.extensions.get("webscout_bytes_read", self.config.max_response_bytes)
                        self.logs.append(
                            f"Skipped oversized response after reading more than {self.config.max_response_bytes} bytes "
                            f"(observed at least {bytes_read} bytes): {url}"
                        )
                        continue
                    content_type = response.headers.get("content-type", "").lower()
                    is_pdf = "application/pdf" in content_type or urlsplit(url).path.lower().endswith(".pdf") or response.content.startswith(b"%PDF-")
                    if len(response.content) > self.config.max_response_bytes:
                        self.logs.append(f"Skipped oversized response ({len(response.content)} bytes): {url}")
                        continue

                    response_body = response.content
                    response_text = getattr(response, "text", None)
                    discovered_html = response_text or response_body.decode("utf-8", errors="replace")
                    collected_status = response.status_code
                    browser_metadata = None
                    is_html_response = (
                        "text/html" in content_type
                        or "application/xhtml+xml" in content_type
                        or response_body.lstrip().lower().startswith((b"<!doctype html", b"<html"))
                    )
                    if render_javascript and is_html_response:
                        from .browser import render_javascript_page

                        browser_metadata = render_javascript_page(
                            url,
                            timeout_seconds=self.config.timeout_seconds,
                            max_html_bytes=self.config.max_response_bytes,
                            allowed_hosts=host_allowlist,
                            robots_allowed=self._robots_allowed,
                            log=self.logs.append,
                        )
                        url = browser_metadata["url"]
                        response_body = browser_metadata["html"].encode("utf-8")
                        response_text = browser_metadata["html"]
                        discovered_html = browser_metadata["html"]
                        content_type = browser_metadata["content_type"]
                        collected_status = browser_metadata["status_code"]

                    try:
                        record = extract_response(
                            response_body,
                            content_type,
                            url,
                            plan,
                            html_extractor=extract_page,
                            pdf_extractor=(
                                lambda body, source: extract_pdf_document(
                                    body,
                                    source,
                                    ocr_scanned=ocr_scanned_pdfs,
                                    ocr_max_pages=ocr_max_pages,
                                    ocr_language=ocr_language,
                                    ocr_extract_tables=ocr_extract_tables,
                                )
                            ),
                            response_text=response_text,
                            image_ocr=ocr_images,
                            image_ocr_language=ocr_language,
                            image_ocr_max_pages=ocr_image_max_pages,
                        )
                    except UnsupportedDocumentType as exc:
                        self.logs.append(f"{exc}: {url}")
                        continue
                    except Exception as exc:
                        self.logs.append(f"Extraction failed for {url}: {type(exc).__name__}: {exc}")
                        continue

                    for warning in record.get("pdf_ocr_warnings", []):
                        self.logs.append(f"PDF OCR warning for {url}: {warning}")
                    for warning in record.get("image_ocr_warnings", []):
                        self.logs.append(f"Image OCR warning for {url}: {warning}")
                    if record.get("image_ocr_pages"):
                        self.logs.append(
                            f"Image OCR extracted text from {len(record['image_ocr_pages'])} frame(s) in {url}."
                        )
                    if record.get("pdf_ocr_page_count", 0):
                        self.logs.append(
                            f"PDF OCR extracted {record['pdf_ocr_page_count']} scanned page(s) from {url}."
                        )

                    relevance_score, matched_terms = score_record_relevance(record, plan.goal_terms)
                    record["relevance_score"] = relevance_score
                    record["matched_goal_terms"] = matched_terms
                    record["status_code"] = collected_status
                    record.setdefault("provenance", {}).update({
                        "http_status": collected_status,
                        "retrieved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "content_type": content_type.split(";", 1)[0].strip().lower() or "unknown",
                        "etag": response.headers.get("etag"),
                        "last_modified": response.headers.get("last-modified"),
                    })
                    if browser_metadata:
                        record["rendering_engine"] = "playwright"
                        record["browser_request_count"] = browser_metadata["request_count"]
                        record["browser_blocked_request_count"] = browser_metadata["blocked_request_count"]
                        record["browser_response_bytes"] = browser_metadata["response_bytes"]
                    record["collected_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    record = validate_extraction_record(record)
                    if record.get("quality_status") == "needs_review":
                        self.logs.append(f"Quality review required for {url}: {len(record.get('extraction_warnings', []))} warning(s).")
                    records.append(record)
                    self.logs.append(f"Collected {url} ({record.get('document_type', 'html')})")

                    if record.get("document_type") == "json":
                        try:
                            next_api_page = _next_world_bank_page(record)
                        except UnsafeURLError as exc:
                            next_api_page = None
                            self.logs.append(f"Blocked unsafe API pagination URL for {url}: {exc}")
                        pagination_label = "World Bank API" if next_api_page else "Generic JSON API"
                        if not next_api_page:
                            try:
                                next_api_page = _next_generic_api_url(record)
                            except UnsafeURLError as exc:
                                next_api_page = None
                                self.logs.append(f"Blocked unsafe generic API pagination URL for {url}: {exc}")
                        if next_api_page:
                            if next_api_page not in visited and all(next_api_page != queued for queued, _ in queue):
                                if len(visited) + len(queue) < self.config.max_pages:
                                    queue.append((next_api_page, depth))
                                    self.logs.append(f"{pagination_label} pagination: queued explicit next URL {next_api_page}")
                                else:
                                    self.logs.append(
                                        f"{pagination_label} pagination is available for {url}, but the collection page limit "
                                        f"({self.config.max_pages}) has been reached. Increase Maximum pages to collect it."
                                    )

                    host = urlsplit(url).hostname or ""
                    origin = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
                    is_html = record.get("document_type") == "html"
                    if depth < self.config.max_depth and host not in discovered_hosts and is_html and self.config.discovery_mode != "seed_only":
                        discovered_hosts.add(host)
                        for sitemap_url in _prioritize_sitemap_candidates(self._sitemap_page_urls(origin, host_allowlist), plan, self.config.discovery_mode):
                            if (
                                sitemap_url not in visited
                                and len(queue) < sitemap_queue_limit
                                and len(visited) + len(queue) < self.config.max_pages
                            ):
                                queue.append((sitemap_url, depth + 1))
                    if depth < self.config.max_depth and len(visited) + len(queue) < self.config.max_pages and is_html and self.config.discovery_mode != "seed_only":
                        html_body = discovered_html
                        feed_urls = discover_feed_urls(html_body, url)
                        candidates = prioritize_discovered_urls(
                            discover_links(html_body, url) + feed_urls,
                            plan.goal_terms,
                            self.config.discovery_mode,
                        )
                        # In relevant mode, a page's own relevant links must be
                        # considered before the remaining sitemap backlog. Sitemap
                        # discovery can queue many archive pages at once; if those
                        # candidates stay ahead in FIFO order, linked PDFs never get
                        # processed before the global page limit is reached.
                        ordered_candidates = (
                            reversed(candidates)
                            if self.config.discovery_mode == "relevant"
                            else iter(candidates)
                        )
                        for link in ordered_candidates:
                            try:
                                safe_link = validate_public_url(link)
                            except UnsafeURLError:
                                continue
                            if safe_link not in visited and all(safe_link != queued for queued, _ in queue):
                                if len(visited) + len(queue) < self.config.max_pages:
                                    if self.config.discovery_mode == "relevant":
                                        queue.appendleft((safe_link, depth + 1))
                                    else:
                                        queue.append((safe_link, depth + 1))
                except Exception as exc:
                    self.logs.append(f"Failed {url}: {type(exc).__name__}: {exc}")
                self._sleep(self.config.delay_seconds)
        finally:
            if owned_client:
                client.close()
            self._client = None if owned_client else client
        return records
