# WebScout AI — Autonomous Web Data Collection Agent

WebScout AI collects publicly accessible HTML pages and linked PDF documents into traceable records. It supports deterministic extraction without AI credentials and optional Hugging Face-assisted extraction planning.

## Current capabilities

- Public HTTP(S) crawling with same-host discovery, explicit page/depth limits and robots.txt checks. If robots.txt cannot be retrieved due to a server/network failure, the crawler pauses that host rather than assuming permission. A missing robots.txt (404/410) is treated as no published robots rules.
- HTML extraction: title, description, headings, text, links, metadata, canonical URLs and HTML tables.
- PDF text extraction and table extraction using pdfplumber when the document is publicly accessible and text/table content is extractable.\n- Public sitemap discovery from Sitemap directives in robots.txt, with bounded sitemap-index traversal.\n- RSS 2.0 and Atom feed discovery from advertised alternate links, with entry-level title, URL, date and summary extraction.\n- Structured JSON endpoint collection when a public API URL is supplied or discovered as a same-host link; the original JSON payload is preserved without assuming a schema. 
- Conservative statistical observation extraction from HTML/PDF tables, retaining indicator label, year (when a year column is identifiable), numeric value, unit (when detectable), source URL, PDF page number and original row evidence.
- CSV/JSON exports for all collected records and separate statistical-observation exports.
- Optional CSS selectors and optional Hugging Face plan generation.
- Explicit handling for HTTP 401/403/406/429; no access-control evasion. After a page-level 403, WebScout may still consult a sitemap explicitly advertised in the host's public robots.txt and collect other URLs that are independently public and robots-permitted. It never retries or bypasses the denied URL.
- SSRF protections, response-size limits, request timeouts and per-page delay.

## Architecture

```text
Streamlit UI
  -> optional natural-language extraction planner
  -> bounded same-host crawler + robots policy + URL safety checks
  -> HTML parser / PDF text-and-table parser
  -> deterministic statistical observation normalizer
  -> source-traceable records + CSV/JSON exports
```

Public API usage: supply a documented, publicly accessible JSON endpoint as a starting URL (for example, an endpoint returning `application/json`). WebScout preserves the response payload as received; it does not infer undocumented API schemas or bypass API keys, authentication or rate limits.\n\n## Run locally

Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Optional AI planning: set `HF_TOKEN` and optionally `HF_MODEL` in the environment or Streamlit secrets. Without a token, the application uses deterministic extraction; statistical table parsing still runs.

## Deploy to Streamlit Community Cloud

Set the app entry point to `streamlit_app.py`. Streamlit Community Cloud installs dependencies from `requirements.txt`. It should redeploy after changes are merged/pushed to the connected branch. Verify the deployment in Streamlit Cloud before relying on new features.

## PDF limitations

- A PDF is processed only when the host returns it successfully and its size is within the configured limit.
- HTTP 401/403/406/429 responses are reported, not bypassed. A 403 is not retried through browser impersonation or other evasion techniques.\n- Public sitemap/feed discovery only follows URLs that pass URL-safety and robots checks; same-host restrictions remain in force.\n- JSON API support means collecting a documented public JSON endpoint supplied by the user; WebScout does not discover private API endpoints or reverse-engineer protected services.
- Text extraction does not perform OCR. Scanned/image-only PDFs may have no extractable text.
- PDF table extraction is heuristic and may not preserve complex merged cells, multi-level headers, charts or footnotes.
- Statistical observations are candidate records, not verified official statistics. Check each row's evidence, source URL, page number, year and unit before analysis or publication.
- A table without clear year columns may produce observations with a null year. The parser does not infer missing years or geographies.

## Safety and responsible use

- Only crawl public pages and documents you are authorized to access.
- Respect site terms, robots.txt directives and rate limits.
- Do not bypass authentication, paywalls, CAPTCHAs, bot protections or access controls.
- Do not submit confidential, personal or regulated information.
- Private/local addresses are blocked to reduce SSRF risk. Deployment-level network egress restrictions and a security review are still recommended.

## Tests

```bash
pytest -q
```

Tests use mocked HTTP responses and parser fixtures; they do not establish successful access to every external website or PDF.

## Known limitations

This is a research-oriented foundation, not a production-certified autonomous agent. It does not yet include OCR, JavaScript-rendered browser crawling, search-engine discovery, automatic API schema discovery, persistent job queues, user accounts, multi-tenancy, scheduling or a database-backed history.
