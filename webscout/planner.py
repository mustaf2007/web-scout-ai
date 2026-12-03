from __future__ import annotations

import json
import os
import re
from .models import ExtractionPlan

_STOPWORDS = {
    "collect", "organize", "publicly", "available", "published", "information",
    "focus", "following", "areas", "each", "relevant", "page", "extract",
    "preserve", "original", "figures", "units", "dates", "terminology",
    "missing", "values", "infer", "statistics", "avoid", "duplicate",
    "records", "distinguish", "between", "suitable", "research", "analysis",
    "policy", "reporting", "where", "available", "from", "with", "and",
    "the", "for", "that", "this", "into", "their", "also", "such",
    "data", "dataset", "datasets", "report", "reports", "statistical",
    "national", "somalia", "somali", "nbs", "snbs", "bureau",
}


def extract_goal_terms(goal: str, limit: int = 40) -> list[str]:
    """Create a transparent keyword list for deterministic relevance scoring."""
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9-]{1,}", goal.lower())
    terms = []
    for token in tokens:
        if token in _STOPWORDS or len(token) < 3 or token.isdigit():
            continue
        if token not in terms:
            terms.append(token)
        if len(terms) >= limit:
            break
    return terms


def score_record_relevance(record: dict, terms: list[str]) -> tuple[float, list[str]]:
    """Heuristic keyword overlap score; it is not semantic/AI relevance."""
    if not terms:
        return 0.0, []
    parts = [
        str(record.get("title", "")),
        str(record.get("description", "")),
        " ".join(record.get("headings", []) if isinstance(record.get("headings"), list) else []),
        str(record.get("text", "")),
    ]
    corpus = " ".join(parts).lower()
    matched = [term for term in terms if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", corpus)]
    return round(100 * len(matched) / len(terms), 1), matched


def build_plan(goal: str, model_name: str | None = None) -> tuple[ExtractionPlan, str]:
    """Use optional HF inference; deterministic mode still derives goal keywords."""
    terms = extract_goal_terms(goal)
    token = os.getenv("HF_TOKEN")
    if not token:
        fields = ["title", "description", "headings", "text"]
        goal_lower = goal.lower()
        if any(word in goal_lower for word in ("statistic", "indicator", "dataset", "table", "numeric", "figure", "value")):
            fields.extend(["tables", "links"])
        return ExtractionPlan(goal=goal, fields=fields, goal_terms=terms), (
            f"Deterministic keyword matching ({len(terms)} goal terms; no HF_TOKEN configured)"
        )
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(api_key=token)
        model = model_name or os.getenv("HF_MODEL", "Qwen/Qwen2.5-7B-Instruct")
        prompt = (
            "Return only JSON with keys fields and css_selectors. fields may contain only "
            "title, description, headings, text, links, tables, canonical, meta. "
            "css_selectors must map concise field names to CSS selectors. "
            f"User's extraction goal: {goal[:1500]}"
        )
        response = client.chat_completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500,
            temperature=0.1,
        )
        content = response.choices[0].message.content or ""
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Model did not return a JSON object")
        data = json.loads(content[start:end + 1])
        return ExtractionPlan(
            goal=goal,
            fields=data.get("fields", []),
            css_selectors=data.get("css_selectors", {}),
            goal_terms=terms,
        ), f"Hugging Face model: {model}; deterministic relevance scoring enabled"
    except Exception as exc:
        fields = ["title", "description", "headings", "text", "tables", "links"]
        return ExtractionPlan(goal=goal, fields=fields, goal_terms=terms), (
            f"AI planner unavailable; deterministic keyword matching enabled ({type(exc).__name__})"
        )


def score_url_relevance(url: str, terms: list[str]) -> tuple[float, list[str]]:
    """Score a discovered URL using goal keywords; this is lexical, not semantic."""
    from urllib.parse import urlsplit

    if not terms:
        return 0.0, []
    parsed = urlsplit(url)
    searchable = (parsed.path + " " + parsed.query).replace("-", " ").replace("_", " ").lower()
    matched = [
        term for term in terms
        if re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", searchable)
    ]
    return round(100 * len(matched) / len(terms), 1), matched


_DISCOVERABLE_DOCUMENT_SUFFIXES = (
    ".pdf", ".doc", ".docx", ".odt", ".rtf",
    ".xls", ".xlsx", ".ods", ".csv",
    ".ppt", ".pptx", ".odp",
    ".md", ".markdown", ".txt", ".json", ".xml",
)


def _is_supported_document_url(url: str) -> bool:
    """Recognize direct links to formats WebScout can extract, including opaque filenames."""
    from urllib.parse import urlsplit

    return urlsplit(url).path.casefold().endswith(_DISCOVERABLE_DOCUMENT_SUFFIXES)


def prioritize_discovered_urls(urls: list[str], terms: list[str], mode: str = "relevant") -> list[str]:
    """Rank matching pages first while retaining direct supported-document links.

    A document's storage URL is often an opaque ID (for example, /storage/123/file.pdf)
    and contains none of the research keywords visible in its link text. Filtering
    solely by URL slug silently drops these documents before the extractor can inspect
    their contents. Keep supported document URLs as a bounded second tier in relevant
    mode; the crawler's page limit and same-host/robots checks still apply.
    """
    unique = list(dict.fromkeys(urls))
    if mode == "seed_only":
        return []
    if mode == "broad" or not terms:
        return unique
    ranked = [(score_url_relevance(url, terms), index, url) for index, url in enumerate(unique)]
    relevant = [item for item in ranked if item[0][0] > 0]
    relevant.sort(key=lambda item: (-item[0][0], item[1]))
    document_links = [
        item for item in ranked
        if item[0][0] == 0 and _is_supported_document_url(item[2])
    ]
    return [item[2] for item in relevant + document_links]
