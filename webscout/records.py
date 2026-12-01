"""Generic repeated-record extraction for arbitrary public HTML pages."""
from __future__ import annotations
import hashlib
import re
from collections import defaultdict
from typing import Mapping, Sequence
from urllib.parse import urljoin
from bs4 import BeautifulSoup, Tag

DEFAULT_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("title", "name", "headline", "position", "role", "product", "publication"),
    "url": ("url", "link", "website", "source"),
    "date": ("date", "published", "publication date", "deadline", "updated", "posted"),
    "description": ("description", "summary", "details", "abstract", "excerpt", "content"),
    "organization": ("organization", "company", "employer", "publisher", "institution", "author"),
    "location": ("location", "city", "country", "place", "region"),
    "price": ("price", "cost", "amount", "salary", "fee"),
    "category": ("category", "type", "sector", "topic", "classification"),
}

def _normalise(value: str) -> str:
    return " ".join(value.split())

def _signature(node: Tag) -> tuple[str, tuple[str, ...]]:
    return node.name, tuple(sorted(node.get("class", [])))

def _candidate_groups(soup: BeautifulSoup, min_records: int) -> list[list[Tag]]:
    groups: list[list[Tag]] = []
    seen: set[tuple[int, ...]] = set()
    for parent in soup.find_all(True):
        buckets: dict[tuple[str, tuple[str, ...]], list[Tag]] = defaultdict(list)
        for child in parent.find_all(recursive=False):
            if not isinstance(child, Tag) or child.name in {"script", "style", "noscript", "svg"}:
                continue
            if len(_normalise(child.get_text(" ", strip=True))) < 30:
                continue
            if child.find(["h1", "h2", "h3", "h4", "a"]) is None:
                continue
            buckets[_signature(child)].append(child)
        for siblings in buckets.values():
            if len(siblings) >= min_records:
                identity = tuple(id(node) for node in siblings)
                if identity not in seen:
                    seen.add(identity)
                    groups.append(siblings)
    return sorted(groups, key=lambda group: (len(group), sum(len(n.get_text(" ", strip=True)) for n in group)), reverse=True)

def _field_value(node: Tag, field: str, aliases: Sequence[str], page_url: str) -> str:
    if field == "url":
        for anchor in node.find_all("a", href=True):
            href = str(anchor.get("href", "")).strip()
            if href and not href.startswith(("javascript:", "mailto:", "tel:")):
                return urljoin(page_url, href)

    # Inspect individual visible elements so labels remain detectable even
    # when the DOM separates each label/value pair into its own paragraph.
    for element in node.find_all(["p", "li", "dt", "dd", "span", "div", "td", "th"]):
        value_text = _normalise(element.get_text(" ", strip=True))
        if not value_text:
            continue
        for alias in aliases:
            match = re.match(
                rf"(?i)^{re.escape(alias)}\s*[:：–—-]\s*(.+)$",
                value_text,
            )
            if match:
                return match.group(1).strip()[:2000]

    # Also support semantic labels attached to elements.
    for tag in node.find_all(True):
        for attr in ("aria-label", "data-label", "title"):
            value = tag.get(attr)
            if isinstance(value, str):
                for alias in aliases:
                    if value.strip().lower().startswith(alias.lower()):
                        candidate = _normalise(tag.get_text(" ", strip=True))
                        if candidate and candidate.lower() != value.strip().lower():
                            return candidate[:2000]
    return ""
def _record_from_node(node: Tag, page_url: str, schema: Mapping[str, Sequence[str]]) -> dict:
    headings = node.find_all(["h1", "h2", "h3", "h4"])
    title = _normalise(headings[0].get_text(" ", strip=True)) if headings else ""
    if not title:
        anchor = node.find("a", href=True)
        title = _normalise(anchor.get_text(" ", strip=True)) if anchor else ""
    if not title:
        strong = node.find(["strong", "b"])
        title = _normalise(strong.get_text(" ", strip=True)) if strong else ""
    aliases = {key: tuple(value) for key, value in DEFAULT_ALIASES.items()}
    aliases.update({key: tuple(value) for key, value in schema.items()})
    record: dict = {}
    for field, field_aliases in aliases.items():
        value = _field_value(node, field, field_aliases, page_url)
        if field == "title":
            value = title or value
        if value:
            record[field] = value
    evidence = _normalise(node.get_text(" ", strip=True))[:1200]
    record["source_url"] = page_url
    record["evidence_text"] = evidence
    record["evidence_hash"] = hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    return record

def extract_repeated_records(
    html: str,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    min_records: int = 2,
    max_records: int = 200,
) -> list[dict]:
    """Extract repeated cards/list items into generic records with evidence.

    schema maps output field names to label aliases, e.g.
    {"annual_gdp": ["GDP", "gross domestic product"], "year": ["year"]}.
    """
    if min_records < 2:
        raise ValueError("min_records must be at least 2")
    if max_records < 1:
        raise ValueError("max_records must be positive")
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "noscript", "svg"]):
        node.decompose()
    output: list[dict] = []
    seen: set[str] = set()
    for group in _candidate_groups(soup, min_records):
        for node in group:
            record = _record_from_node(node, source_url, schema or {})
            if not record.get("title") and not record.get("url"):
                continue
            fingerprint = hashlib.sha256(
                (record.get("url", "") + "|" + record.get("title", "") + "|" + record["evidence_hash"]).encode("utf-8")
            ).hexdigest()
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            record["record_id"] = fingerprint[:20]
            record["extraction_method"] = "repeated_html_structure"
            output.append(record)
            if len(output) >= max_records:
                return output
    return output
