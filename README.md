# WebScout AI — Universal Public-Web Extraction

WebScout AI is a research-oriented public-web collection and document-extraction platform. It discovers permitted public resources, routes responses to format-specific extraction engines, and preserves source provenance for every collected record.

It is designed to maximize coverage of publicly accessible resources—not to bypass authentication, paywalls, CAPTCHAs, anti-bot controls, robots restrictions or other access protections. No crawler can guarantee access to every website.

## Universal platform direction

WebScout is designed as a **domain-agnostic extraction platform**. Its core responsibility is to preserve and extract source content across supported formats; optional domain-specific interpretation must remain a separate layer. The current architecture, verified capabilities, known gaps, canonical result principles and phased implementation acceptance criteria are documented in the [Universal Extraction Platform Roadmap](docs/universal-extraction-platform-roadmap.md). The operational release gates and current deployment restrictions are tracked in the [Official-use Readiness Checklist](docs/official-use-readiness.md). The roadmap distinguishes implemented capabilities from planned work and does not claim universal access or perfect extraction.

## Visual design and themes

The Streamlit workspace includes a responsive visual system with four selectable palettes: **Light**, **Dark**, **Ocean Blue** and **Emerald**. Choose a palette from **Appearance → Color theme** in the sidebar. The selection is retained during the active Streamlit session and styles the workspace shell, navigation, forms, metrics, tabs, alerts, expanders and data views. Light is the default theme. The interface uses a consistent spacing, typography, border, contrast and accent-color system, with a compact layout for smaller screens.


## Current capabilities

### Discovery and collection
- Public HTTP(S) crawling with bounded page/depth limits, same-host policy, timeouts, streaming response-byte limits and per-page delays.
- Optional Playwright/Chromium rendering for JavaScript-dependent HTML pages. It is opt-in; static HTTP extraction remains the default.
- robots.txt policy checks. The host is paused whenever the robots policy cannot be verified, including 401/403/429, other ambiguous 4xx/5xx responses, redirects, and server/network failures. Only an explicitly missing robots.txt resource (404/410) is treated as having no published rules.
- Public sitemap discovery from Sitemap directives in robots.txt, including bounded sitemap-index traversal. RSS/Atom feeds mistakenly listed as sitemap resources are recognized and their entry links are treated as feed discovery candidates.
- Three discovery scopes: **Starting URLs only**, **Relevant pages only** (default; lexical URL-path matching against research keywords), and **All same-host pages**. Relevant mode is a URL-keyword heuristic, not semantic ranking; pages with generic URLs may be omitted.
- RSS 2.0 and Atom feed discovery from advertised alternate links.
- Collection of user-supplied or publicly linked JSON endpoints without assuming undocumented schemas.
- Explicit HTTP 401/403/406/429 diagnostics. No access-control evasion or retry with evasion techniques.

### Extraction engines
- HTML: titles, descriptions, headings, text, links, metadata, canonical URLs and tables. Optional browser mode extracts the rendered DOM when scripts populate the page.
- PDF: text, tables, page-level provenance and candidate statistical observations when text is extractable. Optional Tesseract OCR can recover text from image-only pages and infer review-only table candidates from OCR word positions.
- Raster images: PNG, JPEG and TIFF metadata. Optional Tesseract OCR for image text, including multi-frame TIFFs with bounded frame counts.
- CSV: delimited rows and columns.
- Excel XLSX: worksheet names and cell values.
- Word DOCX: paragraphs and tables.
- PowerPoint PPTX: slide text and tables.
- JSON: preserves the returned public JSON structure.
- RSS/Atom: feed title and entry-level title, URL, date and summary.
- XML: generic XML text and structural metadata.
- Plain text: bounded UTF-8/legacy-decoded paragraphs with paragraph-level source positions.
- Markdown: `.md` / `.markdown` and Markdown MIME responses, with heading context, paragraph/list/table blocks and source line ranges; fenced code examples are excluded from narrative candidates.

### Research and data outputs
- Conservative statistical observation extraction from HTML/PDF tables, retaining indicator, year when identifiable, value, detectable unit, source URL, page number where applicable and original row evidence.
- Relevance scoring against the user's research goal. URL discovery uses a separate lexical keyword heuristic to prioritize matching same-host pages.
- CSV and JSON exports for collected records and statistical observations.
- A deterministic evidence-status brief with explicit word-count validation (100-word executive summary, 25 words per key finding, 30-word source description and 200-word total narrative limit). This is not AI-generated interpretation or a substitute for substantive analysis.
- A session-only observation review workspace with reviewer decisions, notes and editable corrected indicator/year/value/unit/geography fields. Original extracted fields remain read-only beside corrected fields; exports retain both versions. Manual approval is exported separately and does not overwrite machine-generated quality status, warnings or source evidence.
- Optional CSS selectors and optional Hugging Face-assisted extraction planning. Deterministic extraction works without AI credentials.

## Architecture

```text
Streamlit UI
  -> bounded public-resource crawler
  -> URL safety + robots policy + access diagnostics
  -> optional Playwright renderer (HTML only; opt-in)
  -> optional scanned-PDF and raster-image OCR (opt-in, bounded)
  -> extraction router
       -> HTML / PDF / TXT / Markdown / CSV / XLSX / DOCX / PPTX
       -> JSON / RSS / Atom / XML
  -> format-specific parsers
  -> provenance + relevance metadata
  -> research records + CSV/JSON exports
```

## Run locally

Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Optional AI planning: set `HF_TOKEN` and optionally `HF_MODEL` in the environment or Streamlit secrets. Without a token, the application uses deterministic planning and extraction.

## Deploy to Streamlit Community Cloud

Set the app entry point to `streamlit_app.py`. Streamlit Community Cloud installs Python dependencies from `requirements.txt` and Linux packages listed in `packages.txt`. The first browser-mode run may download Chromium. The OCR runtime installs Tesseract through packages.txt; verify the deployment after updates before relying on browser extraction or OCR.

## Optional JavaScript rendering

- Enable **Render JavaScript pages (experimental)** in the sidebar for pages whose content is populated by client-side scripts.
- The browser engine is used only for HTML responses; other document formats continue through the existing HTTP extraction engines.
- Chromium is installed on first use if it is not already present. This first run can take several minutes and requires outbound access to the Playwright browser download host.
- Browser requests are limited to approved public hosts, checked against robots.txt, and bounded by request count, timeout, per-resource bytes and total response bytes. Images, media and fonts are blocked. Redirects are blocked in browser mode rather than followed to an unchecked destination.
- Same-host restrictions can prevent pages that depend on third-party CDNs from rendering completely. A page may still render partially if it depends on blocked resources.
- Browser URL validation is an application-level safeguard, not a substitute for deployment-level network egress controls. Use an egress firewall or isolated browser worker for higher-assurance SSRF protection. See [Deployment Network Security Hardening](docs/deployment-network-security-hardening.md) for the connection-time egress, DNS-rebinding and browser-isolation requirements. These controls are deployment requirements, not controls configured by this repository.

## Optional scanned-PDF OCR

- Enable **OCR scanned PDF pages (experimental)** in the sidebar. OCR is off by default.
- WebScout first attempts normal PDF text extraction and OCRs only pages without a text layer.
- OCR is limited to five scanned pages per PDF, 150 DPI, a maximum of 20 million rendered pixels per page and a 30-second Tesseract timeout per page.
- WebScout detects recognition languages installed in the current Tesseract runtime and offers only those languages in the sidebar. English (`eng`) is selected by default when available. Select Arabic (`ara`) for Arabic documents, or select both `eng` and `ara` for mixed-language pages. Other languages appear automatically when their trained-data packages are installed. Orientation-only `osd` data is not offered as a recognition language.
- OCR text is labelled by page and extraction method. OCR warnings and processed page numbers are preserved in the record.
- Optional **Recover table candidates from scanned PDFs (experimental)** uses Tesseract word positions and spacing to infer rows and columns. Candidates preserve page/source provenance, OCR confidence and explicit review warnings. They are not promoted to statistical observations automatically.
- OCR table reconstruction is heuristic: it does not preserve borders, merged cells, multi-level headers or complex layouts reliably. Verify every cell against the original PDF before analysis or publication.

## Optional raster-image OCR

- Direct public PNG, JPEG and TIFF URLs are supported as image documents. Image OCR is opt-in through **OCR public PNG, JPEG and TIFF images (experimental)**.
- Image OCR shares the runtime-detected Tesseract language selector with PDF OCR. Select `ara` for Arabic or both `eng` and `ara` for mixed English-Arabic text.
- Single-frame PNG/JPEG images and multi-frame TIFF images are supported. TIFF processing is limited to the first five frames.
- OCR is limited to 20 million pixels per frame and a 30-second Tesseract timeout per frame. The crawler's response-size limit also applies.
- Image dimensions, format, frame count, source URL, extraction method, processed frames and OCR warnings are retained. OCR output remains review-required.
- SVG, animated GIF, WebP, BMP and other image formats are not supported by this image OCR engine.

## Known limitations

- Browser rendering is experimental and does not guarantee compatibility with every JavaScript framework or site.
- OCR output can contain recognition errors and is not a substitute for human verification.
- Legacy XLS files, ODT/ODS/ODP, SVG and other unsupported raster formats, audio and video are not yet supported by the current extraction engines.
- API support is limited to public JSON endpoints supplied by the user or found through permitted same-host discovery; automatic OpenAPI schema discovery is not implemented. Generic JSON APIs are paginated only when their response exposes an explicit same-origin `next` URL; opaque cursor tokens and provider-specific page-number parameters require a future explicit adapter.
- Search-engine discovery, scheduled jobs, persistent job queues, database-backed history, user accounts and multi-tenancy are not yet implemented.
- PDF and statistical-table extraction are heuristic. Candidate observations are not verified official statistics; check source evidence, year, unit and context before analysis or publication.
- Response bodies are read incrementally and stopped when the configured byte limit is exceeded; robots.txt uses a separate 256 KB cap. This bounds response-body buffering in the HTTP crawler.


### Universal quality gates

Every collected source record passes a shared quality gate after extraction. The gate checks source provenance, reconciles truncation and completeness metadata, normalizes warning values, and flags known content-protection/access-denial text for review. Each source record receives a separate `quality_status` (`passed` or `needs_review`) and machine-readable `quality_checks`; this status is not human approval and does not establish factual correctness or full source coverage. See [Universal Quality Gates](docs/universal-quality-gates.md).

The shared `webscout.research_quality` helpers also provide transparent date-aware URL prioritisation, configurable relevant/excluded/uncertain classification, auditable deduplication and year-based collection coverage summaries. They are designed for cross-domain research and source types; domain-specific rules are configuration, not hard-coded assumptions. Regression fixtures cover multiple formats and APIs, with QaranJobs as one example rather than the sole test case.

### Extraction completeness and truncation reporting

Format-specific results expose a common completeness contract where the parser can identify its configured limits:

- `extraction_status`: `completed` or `completed_with_warnings` (normalization can also report `invalid` or `limited`).
- `completeness_status`: `complete`, `partial` or `failed`.
- `is_truncated`: whether a known parser or normalization cap omitted output.
- `extraction_warnings`: source-specific explanations of limits or extraction warnings.

The contract is implemented for HTML, PDF, raster-image OCR, RSS/Atom, plain text, Markdown, CSV, XLSX, DOCX, PPTX, XML and JSON normalization. The results workspace summarizes partial sources and warnings. A `complete` status means no configured limit or warning was detected by the parser; it does not prove that the source website exposed every record, that undiscovered pages do not exist, or that blocked content was accessible. Human review remains necessary, especially for scanned OCR, heuristic table extraction and dynamic websites.

### Generic JSON API field mapping and explicit next-link pagination

The JSON API results workflow accepts an optional JSON mapping from supported output fields to dotted paths in each source object. This mapping is explicit and user-configured; incomplete records are retained as generic JSON evidence and are not promoted to statistical observations. For example:

```json
{
  "indicator": "series.name",
  "geography": "country.name",
  "year": "period",
  "value": "amount",
  "unit": "unit"
}
```

For generic JSON APIs, the crawler follows a pagination URL only when the response exposes an explicit `next` URL in recognized pagination metadata. The next URL must resolve to the same origin as the source endpoint and passes the normal public-URL validation. The configured maximum-pages limit still applies. Opaque cursors and guessed `page=N` parameters are deliberately not followed automatically.

### Nested JSON API normalization

The JSON APIs workspace preserves the original JSON payload and adds a separate normalization layer. Generic nested arrays of objects are flattened into evidence-backed raw JSON records; they are not automatically treated as statistics. A documented field mapping can expose selected dotted paths.

The first statistical API adapter recognizes the World Bank Indicators API v2 response envelope (pagination metadata plus an observation array). It maps country identifiers and ISO3 codes, country and indicator names/codes, year, exact numeric value, unit, observation status and decimal metadata. The original value is preserved with decimal-safe parsing and serialization; the source `decimal` field is metadata and is never used to round the value. Null values remain null, blank source fields remain blank, duplicate country-indicator-year rows are retained and flagged, and each observation keeps its source URL, evidence text/hash, extraction method and record identifier. Pagination follows subsequent pages only for recognized World Bank country/indicator endpoints, within the global page budget and existing URL/robots safety checks.

Generic APIs remain generic unless a documented dotted-path field mapping explicitly supplies indicator, geography, year and value context. Such mapped rows can then be classified as statistical observations; arbitrary JSON arrays are not automatically promoted. CSV and JSON observation exports contain the same records and fields. CSV uses `\\N` for null values while preserving empty strings as blank cells.

The normalizer applies a 10 MB JSON payload limit and a 20,000-record default normalization cap. Limits produce visible warnings rather than silently implying complete extraction. Normalized records and statistical observations can be exported separately as CSV or JSON. Existing JSON extraction and other document-format engines remain compatible.

Opt-in live integration tests for the three Somalia World Bank indicators are available with:

    WEBSCOUT_LIVE_API_TESTS=1 python -m pytest -q tests/integration

Routine CI uses deterministic fixtures and skips live network tests. A dedicated GitHub Actions workflow runs these live checks on updates to the feature branch and can be manually dispatched after merge. To run locally, set `WEBSCOUT_LIVE_API_TESTS=1` and run `python -m pytest -q tests/integration`. A passing fixture suite does not certify current external API availability or the correctness of every public API schema.

## Safety and responsible use

- Crawl only public resources you are authorized to access.
- Respect site terms, robots.txt directives and rate limits.
- Do not bypass authentication, paywalls, CAPTCHAs, bot protections or access controls.
- Do not submit confidential, personal or regulated information.
- Private/local addresses are blocked during URL preflight validation. This does not fully eliminate DNS rebinding because the HTTP client and Chromium perform their own connection-time DNS resolution. The hosted Streamlit deployment does not provide a verified network-level egress firewall in this repository. Use trusted public URLs only, keep browser rendering disabled for untrusted targets, and deploy behind public-destination egress controls before accepting arbitrary user-supplied URLs.

## Tests

```bash
python -m compileall -q streamlit_app.py webscout
python -m pytest -q
```

Tests use mocked HTTP responses and parser fixtures; they do not establish successful access to every external website or document.


## Research quality workflow

1. Choose **Starting URLs only** for a single-page test, **Relevant pages only** for bounded keyword-prioritized discovery, or **All same-host pages** when broad collection is intentional.
2. Inspect the original row, year-header mapping, unit context, source URL and quality warnings for every statistical observation.
3. Use the **Review decision** and **Reviewer note** fields to record session-only decisions. These decisions are not persisted to a database and do not change the extractor's original quality classification.
4. Export all candidates for audit, reviewed observations for review records, or manually approved observations as a separate dataset. Approval does not remove source warnings.
5. Generate the deterministic evidence-status brief. It reports collection and quality counts only; it does not infer GDP performance, produce policy recommendations or execute arbitrary narrative instructions from the research objective.

Word counts are validated programmatically against the configured narrative limits. Numerical observation tables are separate from the narrative brief and are not included in its word count. The application does not silently truncate text to force compliance.


## Universal repeated-record extraction

The `webscout.records.extract_repeated_records` engine converts repeated HTML structures (article cards, catalogue entries, event listings, research outputs or vacancy cards) into generic records. It is not tied to one industry. It detects repeated sibling structures and preserves source URL, evidence excerpt, evidence hash and a stable record identifier.

Example:

```python
from webscout.records import extract_repeated_records

records = extract_repeated_records(
    html,
    "https://example.org/catalog",
    schema={"closing_date": ["deadline", "apply by"]},
)
```

This deterministic extractor is intentionally conservative. It does not claim to understand every page layout, execute JavaScript, or infer missing values. It is integrated into the Streamlit universal-record workflow for collected HTML pages. The CI suite uses controlled fixtures and mocked browser responses; it does not certify extraction against every live external website.


## Universal record workflow

The Streamlit workspace includes a **Universal record schema** panel. Define custom output fields as one line per field using `field_name: visible label, alternate label`. For example:

```text
closing_date: deadline, apply by
sector: sector, industry
annual_value: GDP, gross domestic product
```

After collection, the **Universal records** tab displays generic repeated HTML card/list items with source URL, evidence text, evidence hash and record ID. Export as CSV or JSON. This workflow is separate from statistical time-series observation extraction.

Current scope: this UI integration extracts repeated structures from HTML pages only, using a repeated sibling tag/class signature. It does not yet extract arbitrary records from PDF, Office, CSV, XML or JSON internals, and does not support every page layout. When JavaScript rendering is enabled, the rendered HTML is also used for link/feed discovery. Verify all extracted fields against source evidence.


### Additional HTML record formats

The universal record workflow also recognizes two additional structured HTML patterns:

- **HTML data tables:** header rows are mapped to user-defined schema aliases, and each data row becomes a record.
- **JSON-LD arrays:** repeated objects in JSON-LD scripts, including objects inside `@graph`, become records.

Each output retains source URL, evidence text/hash, a stable record identifier and an extraction-method label (`html_table` or `json_ld`). These deterministic parsers are bounded and conservative. They do not infer missing values, and nested JSON-LD relationships beyond shallow scalar fields are not fully normalized. Review the evidence before using results.


### PDF text-layer table records

The Universal records workflow can convert tables already extracted from PDF text layers into generic records. PDF page and table indices are retained alongside the document title, source URL and evidence hash. User-defined schema aliases are applied to table headers. This is separate from OCR-derived table candidates: OCR candidates remain review-only and are not automatically promoted to verified records. Complex merged cells, multi-row headers and irregular layouts may require manual review.


### CSV, Excel and Office table records

The Universal records workflow maps explicit tabular rows from CSV files, Excel worksheets, Word tables and PowerPoint slide tables to the user-defined schema. Workbook sheet names and presentation slide numbers are retained where available, together with source URL, evidence excerpt/hash and record identifier. This increment does not infer records from free-form paragraphs, charts or slide prose; those require separate semantic extraction and review. Irregular or merged tables should be checked against the original document.


### JSON and XML repeated records

The Universal records workflow also extracts repeated object arrays from public JSON/API responses and repeated sibling elements from XML documents. User-defined schema aliases are mapped to extracted fields, while source URLs, evidence excerpts/hashes, stable record identifiers and extraction-method labels are retained. JSON/XML inputs are bounded to 2 MB and at most 2,000 examined objects/elements per document. XML DTD/entity declarations are rejected. Single standalone JSON/XML objects are not automatically treated as repeated datasets; only repeated structures are promoted.


### Narrative document records (PDF, Word, PowerPoint, TXT and Markdown)

The Universal records workflow can also identify **explicitly labelled field/value pairs** in PDF text-layer pages, Word paragraphs, PowerPoint slide text, plain-text paragraphs and Markdown blocks. Markdown candidates retain their heading context and source line range in the final record. User-defined schema aliases are supported. Adjacent labelled text blocks are grouped into a candidate, with page, paragraph or slide location, source URL, evidence excerpt/hash and stable record ID retained.

This is deterministic extraction, not unrestricted semantic understanding: WebScout does not infer values that are not explicitly labelled, and ordinary unlabelled prose is not promoted to a record. Candidates are marked `review_required`; confidence is a conservative review hint, not a calibrated probability. Scanned-PDF OCR narrative is not automatically promoted in this release.


### Markdown narrative documents
Public `.md` and `.markdown` files, and responses served with Markdown MIME types, are parsed into evidence-backed narrative blocks. Heading context and source line ranges are retained; list items and table rows remain separate blocks. Fenced code examples are excluded from narrative extraction to reduce false-positive records. Extracted candidates still require explicit labelled values and human review; this is not unrestricted semantic interpretation.


## Live integration checks

Network-dependent tests are opt-in and run separately from the deterministic unit suite:

```bash
WEBSCOUT_LIVE_API_TESTS=1 python -m pytest -q -rs tests/integration/test_world_bank_live.py
WEBSCOUT_LIVE_SOURCE_TESTS=1 python -m pytest -q -rs tests/integration/test_public_sources_live.py
```

The public-source smoke suite exercises the real crawler and parser against a small pinned/known set of public HTML, XML, CSV, JSON and PDF resources. The World Bank suite exercises the Somalia Indicators API, automatic page collection, normalization and CSV/JSON export integrity.

Live integration results are snapshots of the tested endpoints and CI environment. A passing run does not certify arbitrary websites or guarantee that a provider will remain available. Tests honor robots.txt and may skip a source when permission cannot be established or the provider denies/rate-limits access. Do not disable robots checks to force a test to pass.
