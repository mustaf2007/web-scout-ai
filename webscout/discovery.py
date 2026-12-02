from __future__ import annotations

from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup


def discover_feed_urls(html: str, page_url: str) -> list[str]:
    """Find explicitly advertised RSS/Atom feeds on a public HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    host = urlsplit(page_url).hostname
    found: list[str] = []
    seen: set[str] = set()
    for link in soup.find_all("link", href=True):
        rel = link.get("rel", [])
        rel_text = " ".join(rel).lower() if isinstance(rel, list) else str(rel).lower()
        media_type = str(link.get("type", "")).lower()
        if "alternate" not in rel_text or not any(token in media_type for token in ("rss", "atom", "xml")):
            continue
        candidate = urljoin(page_url, link["href"])
        parsed = urlsplit(candidate)
        if parsed.scheme not in {"http", "https"} or parsed.hostname != host:
            continue
        candidate = parsed._replace(fragment="").geturl()
        if candidate not in seen:
            seen.add(candidate)
            found.append(candidate)
    return found[:20]


def parse_feed(content: bytes | str, source_url: str) -> dict:
    """Parse RSS 2.0 or Atom into traceable article entries."""
    root = ElementTree.fromstring(content)
    root_name = root.tag.rsplit("}", 1)[-1].lower()
    entries: list[dict] = []

    def local_text(node, names: tuple[str, ...]) -> str:
        for child in list(node):
            if child.tag.rsplit("}", 1)[-1].lower() in names:
                return " ".join("".join(child.itertext()).split())
        return ""

    if root_name == "rss":
        channel = next((node for node in list(root) if node.tag.rsplit("}", 1)[-1].lower() == "channel"), root)
        feed_title = local_text(channel, ("title",))
        items = [node for node in channel.iter() if node.tag.rsplit("}", 1)[-1].lower() == "item"]
        for item in items[:200]:
            entries.append({
                "title": local_text(item, ("title",)),
                "url": local_text(item, ("link",)),
                "published": local_text(item, ("pubdate", "published", "date")),
                "summary": local_text(item, ("description", "encoded", "summary")),
            })
    elif root_name == "feed":
        feed_title = local_text(root, ("title",))
        items = [node for node in list(root) if node.tag.rsplit("}", 1)[-1].lower() == "entry"]
        for item in items[:200]:
            link = next((child for child in list(item) if child.tag.rsplit("}", 1)[-1].lower() == "link" and child.attrib.get("href")), None)
            entries.append({
                "title": local_text(item, ("title",)),
                "url": urljoin(source_url, link.attrib["href"]) if link is not None else "",
                "published": local_text(item, ("published", "updated")),
                "summary": local_text(item, ("summary", "content")),
            })
    else:
        raise ValueError(f"Unsupported feed format: {root_name}")

    warnings = []
    truncated = len(items) > 200
    if truncated:
        warnings.append("Feed entry output was capped at 200 entries.")
    return {
        "source_url": source_url,
        "document_type": "feed",
        "title": feed_title,
        "feed_entries": entries,
        "entry_count": len(entries),
        "extraction_status": "completed_with_warnings" if warnings else "completed",
        "completeness_status": "partial" if truncated else "complete",
        "is_truncated": truncated,
        "extraction_warnings": warnings,
    }


def parse_sitemap_locations(content: bytes | str, limit: int = 200) -> tuple[list[str], list[str]]:
    """Return page URLs and child sitemap URLs from a sitemap XML document."""
    root = ElementTree.fromstring(content)
    root_name = root.tag.rsplit("}", 1)[-1].lower()
    locations = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1].lower() != "loc" or not node.text:
            continue
        value = node.text.strip()
        if value:
            locations.append(value)
    if root_name.endswith("sitemapindex"):
        return [], locations[:limit]
    if root_name.endswith("urlset"):
        return locations[:limit], []
    raise ValueError(f"Unsupported sitemap format: {root_name}")


def parse_json_document(content: bytes | str, source_url: str) -> dict:
    """Preserve a public JSON/API response without guessing its schema."""
    import json

    raw_text = (
        content.decode("utf-8-sig")
        if isinstance(content, (bytes, bytearray))
        else str(content)
    )
    parsed = json.loads(raw_text)
    if isinstance(parsed, list):
        item_count = len(parsed)
    elif isinstance(parsed, dict):
        item_count = next(
            (len(value) for value in parsed.values() if isinstance(value, list)),
            0,
        )
    else:
        item_count = 0
    return {
        "source_url": source_url,
        "document_type": "json",
        "title": (
            parsed.get("title") or parsed.get("name") or ""
            if isinstance(parsed, dict) else ""
        ),
        "json_data": parsed,
        "_json_raw_text": raw_text,
        "item_count": item_count,
    }
