from __future__ import annotations
import time
from collections import deque
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import httpx
from .extract import extract_page, discover_links
from .models import CrawlConfig, ExtractionPlan
from .safety import validate_public_url, UnsafeURLError

USER_AGENT = "WebScoutAI/0.1 (+https://github.com/)"


class CrawlError(RuntimeError):
    pass


class Crawler:
    def __init__(self, config: CrawlConfig, *, client=None, sleep=time.sleep):
        self.config = config
        self._client = client
        self._sleep = sleep
        self._robots_cache: dict[str, RobotFileParser] = {}
        self.logs: list[str] = []

    def _robots_allowed(self, url: str) -> bool:
        if not self.config.obey_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots_cache:
            parser = RobotFileParser()
            parser.set_url(f"{origin}/robots.txt")
            try:
                # Fetch robots separately with short timeout; unavailable robots is treated as allow.
                response = self._client.get(parser.url, timeout=min(self.config.timeout_seconds, 8.0), follow_redirects=False)
                if response.status_code == 200:
                    parser.parse(response.text.splitlines())
                else:
                    parser.parse(["User-agent: *", "Allow: /"])
            except Exception:
                parser.parse(["User-agent: *", "Allow: /"])
            self._robots_cache[origin] = parser
        return self._robots_cache[origin].can_fetch(USER_AGENT, url)

    def run(self, start_urls: list[str], plan: ExtractionPlan) -> list[dict]:
        owned_client = self._client is None
        client = self._client or httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=self.config.timeout_seconds,
            follow_redirects=False,
        )
        self._client = client
        queue = deque()
        for raw in start_urls:
            try:
                safe = validate_public_url(raw)
                queue.append((safe, 0))
            except UnsafeURLError as exc:
                self.logs.append(f"Blocked start URL {raw!r}: {exc}")
        visited, records = set(), []
        host_allowlist = {urlsplit(u).hostname for u, _ in queue}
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
                    response = client.get(url, timeout=self.config.timeout_seconds, follow_redirects=False)
                    if response.is_redirect:
                        target = str(response.headers.get("location", ""))
                        if not target:
                            self.logs.append(f"Redirect without Location: {url}")
                            continue
                        from urllib.parse import urljoin
                        safe_target = validate_public_url(urljoin(url, target))
                        if self.config.same_host_only and urlsplit(safe_target).hostname not in host_allowlist:
                            self.logs.append(f"Blocked cross-domain redirect: {safe_target}")
                            continue
                        response = client.get(safe_target, timeout=self.config.timeout_seconds, follow_redirects=False)
                        url = safe_target
                    if response.status_code == 403:
                        self.logs.append(
                            f"Access denied (HTTP 403): {url}. The target website refused "
                            "WebScout's request. This is a site-side restriction; WebScout "
                            "will not attempt to bypass it. Try an official public API, "
                            "a publicly accessible page, or another source."
                        )
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").lower()
                    if "html" not in content_type:
                        self.logs.append(f"Skipped non-HTML response: {url}")
                        continue
                    if len(response.content) > self.config.max_response_bytes:
                        self.logs.append(f"Skipped oversized response: {url}")
                        continue
                    html = response.text
                    record = extract_page(html, url, plan.fields, plan.css_selectors)
                    record["status_code"] = response.status_code
                    record["collected_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    records.append(record)
                    self.logs.append(f"Collected {url}")
                    if depth < self.config.max_depth and len(visited) + len(queue) < self.config.max_pages:
                        for link in discover_links(html, url):
                            try:
                                safe_link = validate_public_url(link)
                            except UnsafeURLError:
                                continue
                            if safe_link not in visited:
                                queue.append((safe_link, depth + 1))
                except Exception as exc:
                    self.logs.append(f"Failed {url}: {type(exc).__name__}: {exc}")
                self._sleep(self.config.delay_seconds)
        finally:
            if owned_client:
                client.close()
            self._client = None if owned_client else client
        return records
