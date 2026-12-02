from __future__ import annotations
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlsplit
from .statistics import extract_statistical_observations


def extract_page(html: str, url: str, fields: list[str], css_selectors: dict[str, str] | None = None) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "noscript", "svg"]):
        node.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    description_tag = soup.find("meta", attrs={"name": "description"})
    description = description_tag.get("content", "").strip() if description_tag else ""
    page_headings = [h.get_text(" ", strip=True) for h in soup.find_all(["h1", "h2", "h3"]) if h.get_text(strip=True)]
    result: dict = {"source_url": url, "document_type": "html"}
    extraction_warnings: list[str] = []
    is_truncated = False
    if "title" in fields:
        result["title"] = title
    if "description" in fields:
        result["description"] = description
    if "headings" in fields:
        result["headings"] = page_headings
    if "text" in fields:
        normalized_text = " ".join(soup.get_text(" ", strip=True).split())
        if len(normalized_text) > 30_000:
            is_truncated = True
            extraction_warnings.append("HTML page text was capped at 30,000 characters.")
        result["text"] = normalized_text[:30_000]
    if "links" in fields:
        link_nodes = soup.find_all("a", href=True)
        if len(link_nodes) > 200:
            is_truncated = True
            extraction_warnings.append("HTML link output was capped at 200 links.")
        result["links"] = [urljoin(url, a.get("href")) for a in link_nodes[:200]]
    all_table_nodes = soup.find_all("table")
    if len(all_table_nodes) > 20:
        is_truncated = True
        extraction_warnings.append("HTML table output was capped at 20 tables.")
    table_nodes = all_table_nodes[:20]
    raw_tables = [
        [[cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])] for row in table.find_all("tr")]
        for table in table_nodes
    ]
    table_titles = []
    for table in table_nodes:
        caption = table.find("caption")
        preceding = table.find_previous(["h1", "h2", "h3", "h4"])
        table_titles.append(
            caption.get_text(" ", strip=True) if caption
            else preceding.get_text(" ", strip=True) if preceding else ""
        )
    if "tables" in fields:
        result["tables"] = raw_tables
        result["table_titles"] = table_titles
    result["statistical_observations"] = extract_statistical_observations(
        raw_tables,
        url,
        table_titles=table_titles,
        source_title=title or (page_headings[0] if page_headings else ""),
    )
    # Preserve semantic text blocks separately from the flattened page text.
    # These segments support evidence-backed extraction without losing section context.
    narrative_segments = []
    narrative_segment_truncated = False
    current_section = ""
    seen_blocks = set()
    for element in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "dt", "dd", "blockquote"]):
        block_text = " ".join(element.get_text(" ", strip=True).split())
        if not block_text:
            continue
        if element.name in {"h1", "h2", "h3", "h4"}:
            current_section = block_text[:500]
            continue
        if block_text in seen_blocks:
            continue
        seen_blocks.add(block_text)
        if len(block_text) > 4000:
            narrative_segment_truncated = True
        narrative_segments.append({
            "text": block_text[:4000],
            "source_section": current_section,
            "source_block": len(narrative_segments) + 1,
        })
    if len(narrative_segments) > 10000:
        is_truncated = True
        extraction_warnings.append("HTML narrative segment output was capped at 10,000 segments.")
    if narrative_segment_truncated:
        extraction_warnings.append("One or more HTML narrative segments were capped at 4,000 characters.")
        is_truncated = True
    result["narrative_segments"] = narrative_segments[:10000]
    result["extraction_status"] = "completed_with_warnings" if extraction_warnings else "completed"
    result["completeness_status"] = "partial" if is_truncated else "complete"
    result["is_truncated"] = is_truncated
    result["extraction_warnings"] = extraction_warnings
    if "canonical" in fields:
        canonical = soup.find("link", rel="canonical")
        result["canonical"] = urljoin(url, canonical.get("href")) if canonical and canonical.get("href") else url
    if "meta" in fields:
        result["meta"] = {m.get("name") or m.get("property"): m.get("content", "") for m in soup.find_all("meta") if (m.get("name") or m.get("property")) and m.get("content")}
    for name, selector in (css_selectors or {}).items():
        try:
            result[f"custom_{name}"] = [el.get_text(" ", strip=True)[:2000] for el in soup.select(selector)[:100]]
        except Exception:
            result[f"custom_{name}"] = []
    return result


def discover_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    base_host = urlsplit(base_url).hostname
    found, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        candidate = urljoin(base_url, anchor["href"])
        parsed = urlsplit(candidate)
        if parsed.scheme not in {"http", "https"} or parsed.hostname != base_host:
            continue
        candidate = parsed._replace(fragment="").geturl()
        if candidate not in seen:
            seen.add(candidate)
            found.append(candidate)
    return found
