"""Generic repeated-record extraction for arbitrary public HTML pages."""
from __future__ import annotations
import hashlib
import json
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


def _safe_field_name(value: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip().lower()).strip("_")
    if not name or not name[0].isalpha():
        return ""
    return name[:60]


def _normalised_alias(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _map_structured_fields(values: Mapping[str, object], schema: Mapping[str, Sequence[str]]) -> dict:
    aliases = {key: tuple(value) for key, value in DEFAULT_ALIASES.items()}
    aliases.update({key: tuple(value) for key, value in schema.items()})
    normalised = {_normalised_alias(str(key)): value for key, value in values.items()}
    mapped: dict = {}
    for field, names in aliases.items():
        for alias in names:
            candidate = normalised.get(_normalised_alias(alias))
            if candidate is not None and str(candidate).strip():
                mapped[field] = candidate
                break
    for key, value in values.items():
        field = _safe_field_name(str(key))
        if field and field not in mapped and value is not None and str(value).strip():
            mapped[field] = value
    return mapped


def _attach_provenance(record: dict, source_url: str, evidence: str, method: str) -> dict:
    evidence = _normalise(evidence)[:4000]
    record["source_url"] = source_url
    record["evidence_text"] = evidence
    record["evidence_hash"] = hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    fingerprint = hashlib.sha256(
        (source_url + "|" + str(record.get("url", "")) + "|" +
         str(record.get("title", "")) + "|" + record["evidence_hash"]).encode("utf-8")
    ).hexdigest()
    record["record_id"] = fingerprint[:20]
    record["extraction_method"] = method
    return record


def extract_table_records(
    html: str,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    min_records: int = 2,
    max_records: int = 200,
) -> list[dict]:
    """Convert HTML data tables into records using header-to-field mapping."""
    if min_records < 2:
        raise ValueError("min_records must be at least 2")
    if max_records < 1:
        raise ValueError("max_records must be positive")
    soup = BeautifulSoup(html, "html.parser")
    output: list[dict] = []
    seen: set[str] = set()
    for table_index, table in enumerate(soup.find_all("table")[:50]):
        rows = []
        for row in table.find_all("tr"):
            cells = row.find_all(["th", "td"])
            values = [_normalise(cell.get_text(" ", strip=True)) for cell in cells]
            if values and any(values):
                rows.append(values)
        if len(rows) < min_records + 1:
            continue
        header_index = next((i for i, row in enumerate(rows[:3]) if any(
            cell.name == "th" for cell in table.find_all("tr")[i].find_all(["th", "td"])
        )), 0)
        headers = rows[header_index]
        data_rows = rows[header_index + 1:]
        if len(headers) < 2:
            continue
        for row_index, values in enumerate(data_rows):
            if len(values) < 2 or not any(values):
                continue
            raw = {headers[i]: values[i] for i in range(min(len(headers), len(values))) if headers[i]}
            if not raw:
                continue
            mapped = _map_structured_fields(raw, schema or {})
            for key, value in raw.items():
                field = _safe_field_name(key)
                if field and field not in mapped:
                    mapped[field] = value
            caption = table.find("caption")
            evidence = " | ".join(f"{key}: {value}" for key, value in raw.items())
            mapped["table_title"] = _normalise(caption.get_text(" ", strip=True)) if caption else ""
            record = _attach_provenance(mapped, source_url, evidence, "html_table")
            if record["evidence_hash"] in seen:
                continue
            seen.add(record["evidence_hash"])
            output.append(record)
            if len(output) >= max_records:
                return output
    return output


def _jsonld_objects(value: object, *, depth: int = 0):
    if depth > 8:
        return
    if isinstance(value, list):
        dict_items = [item for item in value if isinstance(item, dict)]
        if len(dict_items) >= 2:
            yield from dict_items
        for item in value:
            yield from _jsonld_objects(item, depth=depth + 1)
    elif isinstance(value, dict):
        for child in value.values():
            yield from _jsonld_objects(child, depth=depth + 1)


def _jsonld_scalar_fields(item: Mapping[str, object]) -> dict[str, object]:
    fields: dict[str, object] = {}
    for key, value in item.items():
        if isinstance(value, (str, int, float, bool)):
            fields[str(key)] = value
        elif isinstance(value, dict):
            for nested_key, nested_value in value.items():
                if isinstance(nested_value, (str, int, float, bool)):
                    fields[f"{key}_{nested_key}"] = nested_value
        elif isinstance(value, list):
            scalar_values = [str(part) for part in value if isinstance(part, (str, int, float))]
            if scalar_values:
                fields[str(key)] = ", ".join(scalar_values[:20])
    return fields


def extract_jsonld_records(
    html: str,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    min_records: int = 2,
    max_records: int = 200,
) -> list[dict]:
    """Extract arrays of JSON-LD objects (including @graph/ItemList) as records."""
    if min_records < 2:
        raise ValueError("min_records must be at least 2")
    if max_records < 1:
        raise ValueError("max_records must be positive")
    soup = BeautifulSoup(html, "html.parser")
    output: list[dict] = []
    seen: set[str] = set()
    examined = 0
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw or len(raw) > 2_000_000:
            continue
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            continue
        for item in _jsonld_objects(payload):
            examined += 1
            if examined > 2000:
                return output
            values = _jsonld_scalar_fields(item)
            if not values:
                continue
            mapped = _map_structured_fields(values, schema or {})
            evidence = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
            record = _attach_provenance(mapped, source_url, evidence, "json_ld")
            if record["evidence_hash"] in seen:
                continue
            seen.add(record["evidence_hash"])
            output.append(record)
            if len(output) >= max_records:
                return output
    return output


def extract_html_records(
    html: str,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    min_records: int = 2,
    max_records: int = 200,
) -> list[dict]:
    """Extract generic HTML records from repeated cards, tables and JSON-LD arrays."""
    extractors = (
        extract_repeated_records,
        extract_table_records,
        extract_jsonld_records,
    )
    output: list[dict] = []
    seen: set[str] = set()
    for extractor in extractors:
        remaining = max_records - len(output)
        if remaining <= 0:
            break
        for record in extractor(
            html, source_url, schema=schema, min_records=min_records, max_records=remaining
        ):
            fingerprint = record.get("evidence_hash") or record.get("record_id")
            if fingerprint not in seen:
                seen.add(fingerprint)
                output.append(record)
    return output



def extract_pdf_table_records(
    tables: Sequence[Mapping[str, object]],
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    document_title: str = "",
    max_records: int = 500,
) -> list[dict]:
    """Convert extracted PDF table rows into auditable generic records.

    The PDF text/table parser remains responsible for reading the file. This
    function maps its already-extracted rows to the same user-defined schema
    used by HTML tables, without pretending OCR candidates are verified data.
    """
    from html import escape as html_escape

    if max_records < 1:
        raise ValueError("max_records must be positive")
    output: list[dict] = []
    for table in tables[:100]:
        rows = table.get("rows", [])
        if not isinstance(rows, (list, tuple)) or len(rows) < 3:
            continue
        safe_rows = []
        for row in rows[:1000]:
            if not isinstance(row, (list, tuple)):
                continue
            safe_rows.append([str(cell or "")[:2000] for cell in row[:100]])
        if len(safe_rows) < 3:
            continue
        markup = "<table>"
        if document_title:
            markup += f"<caption>{html_escape(document_title[:300])}</caption>"
        for row_index, row in enumerate(safe_rows):
            tag = "th" if row_index == 0 else "td"
            markup += "<tr>" + "".join(f"<{tag}>{html_escape(cell)}</{tag}>" for cell in row) + "</tr>"
        markup += "</table>"
        extracted = extract_table_records(
            markup,
            source_url,
            schema=schema,
            min_records=2,
            max_records=max_records - len(output),
        )
        for record in extracted:
            record["source_page"] = int(table.get("page", 0) or 0) or None
            record["source_table_index"] = int(table.get("table_index", 0) or 0)
            record["source_document_title"] = document_title[:300]
            record["extraction_method"] = "pdf_table"
            record["record_id"] = hashlib.sha256(
                (record["record_id"] + "|" + str(record["source_page"]) + "|" +
                 str(record["source_table_index"])).encode("utf-8")
            ).hexdigest()[:20]
            output.append(record)
            if len(output) >= max_records:
                return output
    return output



def extract_office_table_records(
    tables: Sequence[Mapping[str, object]],
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    document_title: str = "",
    document_type: str = "document",
    max_records: int = 500,
) -> list[dict]:
    """Extract schema-mapped records from CSV, spreadsheet and Office tables.

    Each table mapping contains rows and may include sheet_name, slide_number,
    table_index or table_title. Only explicit tabular rows are promoted.
    """
    if document_type not in {"csv", "xlsx", "docx", "pptx"}:
        raise ValueError("Unsupported tabular document type.")
    if max_records < 1:
        raise ValueError("max_records must be positive")
    output: list[dict] = []
    for index, table in enumerate(tables[:100]):
        rows = table.get("rows", [])
        if not isinstance(rows, (list, tuple)):
            continue
        extracted = extract_pdf_table_records(
            [{"rows": rows, "table_index": index}],
            source_url,
            schema=schema,
            document_title=str(table.get("title") or table.get("sheet_name") or document_title),
            max_records=max_records - len(output),
        )
        for record in extracted:
            record.pop("source_page", None)
            record["source_table_index"] = index
            record["source_document_title"] = document_title[:300]
            record["source_sheet"] = str(table.get("sheet_name", ""))[:200]
            record["source_slide"] = int(table.get("slide_number", 0) or 0) or None
            record["extraction_method"] = f"{document_type}_table"
            record["record_id"] = hashlib.sha256(
                (record["record_id"] + "|" + document_type + "|" + str(index) + "|" +
                 record["source_sheet"] + "|" + str(record["source_slide"])).encode("utf-8")
            ).hexdigest()[:20]
            output.append(record)
            if len(output) >= max_records:
                return output
    return output



def _json_record_candidates(value: object, *, depth: int = 0):
    """Yield bounded repeated object arrays from arbitrary JSON payloads."""
    if depth > 10:
        return
    if isinstance(value, list):
        objects = [item for item in value if isinstance(item, dict)]
        if len(objects) >= 2:
            yield from objects
        for item in value:
            yield from _json_record_candidates(item, depth=depth + 1)
    elif isinstance(value, dict):
        for child in value.values():
            yield from _json_record_candidates(child, depth=depth + 1)


def extract_json_records(
    payload: object,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    max_records: int = 500,
) -> list[dict]:
    """Extract repeated object arrays from JSON/API payloads with provenance."""
    if max_records < 1:
        raise ValueError("max_records must be positive")
    if isinstance(payload, str):
        if len(payload.encode("utf-8")) > 2_000_000:
            return []
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            return []
    output: list[dict] = []
    seen: set[str] = set()
    examined = 0
    for item in _json_record_candidates(payload):
        examined += 1
        if examined > 2000:
            break
        values = _jsonld_scalar_fields(item)
        if not values:
            continue
        mapped = _map_structured_fields(values, schema or {})
        evidence = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        record = _attach_provenance(mapped, source_url, evidence, "json_array")
        if record["evidence_hash"] in seen:
            continue
        seen.add(record["evidence_hash"])
        output.append(record)
        if len(output) >= max_records:
            break
    return output


def extract_xml_records(
    xml_text: str,
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    max_records: int = 500,
) -> list[dict]:
    """Extract repeated XML sibling elements as schema-mapped records.

    DTD/entity declarations are rejected; this is a bounded public-document
    parser, not an XML entity resolver.
    """
    import xml.etree.ElementTree as ET

    if max_records < 1:
        raise ValueError("max_records must be positive")
    if not isinstance(xml_text, str) or len(xml_text.encode("utf-8")) > 2_000_000:
        return []
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", xml_text, flags=re.I):
        return []
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, ValueError):
        return []

    output: list[dict] = []
    seen: set[str] = set()
    examined = 0
    parents = [root, *list(root.iter())[:2000]]
    for parent in parents:
        groups: dict[str, list] = defaultdict(list)
        for child in list(parent):
            groups[child.tag].append(child)
        for siblings in groups.values():
            if len(siblings) < 2:
                continue
            for element in siblings:
                examined += 1
                if examined > 2000:
                    return output
                values: dict[str, object] = dict(element.attrib)
                for child in list(element)[:100]:
                    if len(child) == 0 and child.text and child.text.strip():
                        values[str(child.tag).split("}")[-1]] = child.text.strip()[:2000]
                if element.text and element.text.strip() and not values:
                    values["text"] = element.text.strip()[:2000]
                if not values:
                    continue
                values = {str(key).split("}")[-1]: value for key, value in values.items()}
                mapped = _map_structured_fields(values, schema or {})
                evidence = ET.tostring(element, encoding="unicode")[:4000]
                record = _attach_provenance(mapped, source_url, evidence, "xml_repeated_element")
                if record["evidence_hash"] in seen:
                    continue
                seen.add(record["evidence_hash"])
                output.append(record)
                if len(output) >= max_records:
                    return output
    return output


def extract_narrative_records(
    segments: Sequence[Mapping[str, object]],
    source_url: str,
    *,
    schema: Mapping[str, Sequence[str]] | None = None,
    document_type: str = "document",
    max_records: int = 500,
) -> list[dict]:
    """Extract explicitly labelled fields from narrative document segments.

    This deterministic parser does not infer unstated values. Adjacent labelled
    paragraphs/text blocks are grouped into one candidate, and each candidate
    retains its page, paragraph or slide location for human review.
    """
    if max_records < 1:
        raise ValueError("max_records must be positive")
    aliases = {key: tuple(value) for key, value in DEFAULT_ALIASES.items()}
    aliases.update({key: tuple(value) for key, value in (schema or {}).items()})
    alias_map: list[tuple[str, str]] = []
    for field, names in aliases.items():
        for alias in names:
            cleaned = _normalise(str(alias)).strip()
            if cleaned:
                alias_map.append((cleaned, field))
    alias_map.sort(key=lambda item: len(item[0]), reverse=True)

    def parse_segment(segment: Mapping[str, object]) -> tuple[dict, list[str]]:
        raw = str(segment.get("text", "") or "")
        values: dict[str, object] = {}
        matched_lines: list[str] = []
        for raw_line in raw.splitlines()[:100]:
            line = _normalise(raw_line).strip(" •\t")
            if not line:
                continue
            for alias, field in alias_map:
                match = re.match(
                    rf"(?i)^{re.escape(alias)}\s*[:：–—-]\s*(.+)$",
                    line,
                )
                if match:
                    value = match.group(1).strip()[:2000]
                    if value and field not in values:
                        values[field] = value
                        matched_lines.append(line)
                    break
            # User-defined aliases take precedence over built-in aliases.
            for field, names in (schema or {}).items():
                for alias in names:
                    match = re.match(
                        rf"(?i)^{re.escape(_normalise(str(alias)).strip())}\s*[:：–—-]\s*(.+)$",
                        line,
                    )
                    if match:
                        value = match.group(1).strip()[:2000]
                        if value:
                            values[field] = value
                            matched_lines.append(line)
                        break
        return values, matched_lines

    candidates: list[dict] = []
    current_values: dict[str, object] = {}
    current_evidence: list[str] = []
    current_location: dict[str, object] = {}
    current_methods: set[str] = set()

    def flush() -> None:
        nonlocal current_values, current_evidence, current_location, current_methods
        if len(current_values) >= 2 and len(candidates) < max_records:
            record = dict(current_values)
            evidence = "\n".join(current_evidence)
            record = _attach_provenance(record, source_url, evidence, "narrative_labelled_fields")
            for key, value in current_location.items():
                if key in {
                    "source_page", "source_paragraph", "source_slide",
                    "source_section", "source_block", "source_line",
                    "source_line_end",
                } and value is not None:
                    record[key] = value
            record["source_document_type"] = document_type
            record["review_status"] = "review_required"
            record["confidence"] = "medium" if len(current_values) >= 3 else "low"
            candidates.append(record)
        current_values = {}
        current_evidence = []
        current_location = {}
        current_methods = set()

    for segment in segments[:10000]:
        if not isinstance(segment, Mapping):
            continue
        values, matched_lines = parse_segment(segment)
        if not values:
            if current_values:
                flush()
            continue
        if current_values and (
            any(key in current_values for key in values)
            or (
                "source_section" in segment
                and current_location.get("source_section") != segment.get("source_section")
            )
        ):
            flush()
        if not current_values:
            current_location = {
                key: segment[key]
                for key in (
                    "source_page", "source_paragraph", "source_slide",
                    "source_section", "source_block", "source_line",
                    "source_line_end",
                )
                if key in segment
            }
        elif "source_line_end" in segment:
            # A Markdown candidate may span multiple adjacent list/paragraph
            # blocks. Keep the first line as its start and extend its end.
            current_location["source_line_end"] = segment["source_line_end"]
        for key, value in values.items():
            current_values.setdefault(key, value)
        current_evidence.append(str(segment.get("text", ""))[:4000])
        if len(current_evidence) >= 20:
            flush()
    flush()
    return candidates
