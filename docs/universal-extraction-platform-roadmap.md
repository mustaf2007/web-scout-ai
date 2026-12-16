# Universal extraction platform: architecture audit and delivery plan

**Repository:** `mustaf2007/web-scout-ai`  
**Baseline:** `main` at the time this plan was prepared  
**Purpose:** Establish a domain-agnostic product contract and an evidence-based implementation sequence.

## Product contract

WebScout is a public-web collection and extraction platform. The core pipeline must preserve and expose source content before any optional domain-specific interpretation is applied:

`discover → collect → identify format → extract → structure → validate → export`

The extraction core must not assume that a number is a financial value, that a date is a publication date, or that a repeated object is a statistical observation. Domain-specific interpretation belongs in optional, explicitly selected adapters or user-configured schemas.

“Universal” describes the product's cross-domain design goal. It is not a claim that every website, file type, language, layout or protected resource can be accessed or parsed. Every supported format and capability must have a documented scope, limits and tests.

## Baseline audit

The repository already contains a modular Python package and a Streamlit workflow. The following capabilities are documented in the current README and represented by modules/tests in the repository:

| Area | Existing foundation | Important boundary |
|---|---|---|
| Public-web collection | Bounded HTTP(S), same-host crawling, robots policy, sitemap/feed discovery, response limits | No access-control evasion; no guarantee of complete website coverage |
| Dynamic HTML | Optional Playwright/Chromium rendering | Experimental; third-party dependencies and deployment network controls limit reliability |
| HTML | Text, headings, metadata, links and tables | Layout-specific extraction remains heuristic |
| Documents | PDF, DOCX, PPTX, XLSX, CSV, TXT and Markdown | Legacy XLS and OpenDocument formats are not currently supported |
| Structured formats | JSON, XML, RSS and Atom | Generic API pagination is deliberately conservative; provider-specific contracts may need adapters |
| Images and OCR | PNG, JPEG and TIFF metadata; optional Tesseract OCR; scanned-PDF OCR | OCR and OCR-derived tables are review-required; other image formats are unsupported |
| Generic records | Repeated HTML structures, HTML tables, JSON-LD, PDF text-layer tables, Office/CSV tables, JSON/XML repeated objects and explicitly labelled narrative fields | Not unrestricted semantic extraction; coverage differs by source format |
| Statistical observations | Conservative HTML/PDF table candidates and a World Bank API adapter | Statistical interpretation is optional and must not define the universal extraction schema |
| Quality and provenance | Source URL, evidence, hashes/IDs, completeness/truncation metadata and quality checks | Automated quality status is not factual verification or human approval |
| Export | CSV and JSON for current outputs | Broader export formats and durable project history are future work |

### Priority gaps to address

1. **Cross-format output consistency.** Parsers expose different structures and metadata. A stable source-document and extracted-item contract is needed so downstream workflows do not depend on parser-specific field names.
2. **Generic record extraction coverage.** Repeated-record extraction is available for several structured formats, but narrative/free-form record extraction is limited to explicitly labelled fields and selected document types.
3. **Table reconstruction.** HTML and text-layer PDF tables are supported, while complex multi-page, merged-cell, multi-level-header and OCR-derived tables remain heuristic or review-only.
4. **Format detection and adapter transparency.** Detection should report the evidence used (HTTP content type, extension, file signature), selected parser, fallback path and unsupported/ambiguous result.
5. **Language handling.** Preserve original text and language/script evidence. OCR language availability is runtime-dependent; broad multilingual accuracy has not been established.
6. **Generic API collection.** Explicit same-origin next links are supported in defined cases; opaque cursors and provider-specific pagination require declared adapters rather than guessed behavior.
7. **Live-source evaluation.** Fixture tests establish deterministic parser behavior, not reliability against arbitrary live websites. Maintain a small, permitted, stable cross-domain benchmark separately from routine unit tests.
8. **Security boundary.** DNS preflight is not connection-time egress isolation. Arbitrary untrusted URLs and browser jobs require deployment-level egress controls or an isolated worker before higher-risk multi-user use.
9. **Operational durability.** Persistent jobs, resumability, durable history, retention controls and multi-user access are not currently implemented.

## Target architecture

Keep the existing modular approach and evolve it around shared contracts:

- **Discovery adapters:** sitemap, RSS/Atom, same-host links and explicitly configured public APIs.
- **Collection boundary:** bounded HTTP retrieval, robots policy, URL validation, timeouts, response-size limits and explicit access diagnostics.
- **Format identification:** MIME, extension and file-signature evidence, with ambiguity recorded rather than hidden.
- **Format adapters:** HTML, PDF, image/OCR, CSV, XLSX, DOCX, PPTX, TXT, Markdown, JSON, XML and feeds.
- **Canonical source artifact:** source identity, original bytes or bounded source representation, response metadata, detected format, retrieval timestamp and collection status.
- **Canonical extraction result:** text blocks, tables, links, metadata, images/assets where supported, repeated records, warnings, locations and parser provenance.
- **Optional interpretation adapters:** user schema mapping, domain-specific classification, statistical observations, entity extraction or other enrichment. These must never replace the original extraction evidence.
- **Quality and review:** separate collection, extraction, completeness, validation and human-review states.
- **Exports:** preserve original and normalized values, provenance, warnings and review decisions.

## Canonical result principles

Every extraction adapter should converge on a shared result contract. At minimum, it should carry:

- `source_url`, canonical URL when known, retrieval timestamp and response status;
- `detected_format`, MIME type, detection evidence and selected parser;
- `extraction_status`, `completeness_status`, `is_truncated` and structured warnings;
- extracted text blocks with page/slide/sheet/paragraph/line locations where available;
- tables with headers, rows, source location and original cell values;
- generic records with stable IDs, field values, evidence excerpts and extraction method;
- source/document metadata and links;
- validation checks, confidence rationale and review-required flags.

Do not fabricate location fields for formats that cannot provide them. Use null/unknown and explain the limitation. Preserve source values and original text; any normalization must be additive, rule-labelled and reversible.

## Incremental delivery plan

### Phase 1 — Contracts and observability

- Define typed canonical source, extraction, block, table, record, warning and validation models.
- Add a format capability registry describing supported formats, optional dependencies, limits, extraction methods and known gaps.
- Normalize parser outputs through adapters without removing legacy fields.
- Make collection, extraction, completeness, validation and human review separate statuses.
- Add contract tests for every currently supported parser and export path.

**Acceptance:** the same top-level contract is present for every supported source format; parser-specific data remains available; unsupported and ambiguous formats are explicit; no legacy workflow regresses.

### Phase 2 — Extraction coverage and structure

- Improve HTML content extraction for main content, metadata, links, tables and JSON-LD.
- Improve PDF text-layer table reconstruction and cross-page continuation, with conservative header inference.
- Improve OCR table candidates without automatically promoting uncertain cells.
- Extend generic record extraction across document formats using explicit structure and user-provided schemas.
- Add optional semantic extraction only as a separate, review-required layer with evidence spans.

**Acceptance:** fixtures cover simple and complex structures, multi-page tables, missing/merged headers, multilingual text, ambiguous values and extraction failures. Every candidate retains source evidence and location.

### Phase 3 — Detection, APIs and language coverage

- Add format detection tests for MIME/extension/signature conflicts and malformed files.
- Add explicitly configured pagination strategies (next URL, page parameter or cursor path) with same-origin/public URL checks, page budgets and stop conditions.
- Preserve original language/script and expose OCR language/runtime limitations.
- Add multilingual fixtures and per-language quality reporting where meaningful.

**Acceptance:** no guessed API pagination; no silent format fallback; original text remains intact; configured API adapters have pagination and duplicate regression tests.

### Phase 4 — Live-source benchmark and operations

- Maintain a small allowlisted live benchmark across different domains and formats.
- Keep live checks separate from deterministic unit tests and report skipped/unavailable sources distinctly.
- Add performance/resource tests for large documents and malformed inputs.
- Design isolated workers, connection-time egress enforcement, resumable jobs and persistent storage as separate, reviewable changes.

**Acceptance:** each benchmark result records timestamp, source, expected behavior, actual behavior and failure reason; security limitations are documented and enforced at deployment before accepting untrusted URLs.

## Cross-domain regression matrix

Build representative, redistributable fixtures and tests for:

- economic and financial information;
- agriculture and food systems;
- health and epidemiology;
- climate and environment;
- academic and scientific research;
- business and market information;
- news and public information;
- legal and administrative documents.

Test source formats independently of subject matter:

- HTML pages, HTML tables, JSON-LD and repeated cards;
- text-layer PDF, multi-page PDF tables and scanned PDF;
- PNG, JPEG and TIFF OCR;
- CSV/TSV and XLSX;
- DOCX and PPTX;
- JSON and XML, including nested arrays and explicit pagination;
- RSS/Atom, TXT and Markdown.

A fixture may represent multiple domains, but the suite must not rely on one site or one domain. Tests must include negative cases: inaccessible resources, empty documents, malformed files, unsupported formats, ambiguous encodings, truncated responses, duplicate records, missing fields and parser failures.

## Release and reporting rules

- Do not describe the platform as supporting a format until its adapter and tests exist.
- Distinguish fixture coverage from live-source verification.
- Report exact tested formats, limits, languages and environments.
- Never describe HTTP 200 or `quality_status=passed` as proof that content is complete or factually correct.
- Preserve inaccessible/unsupported/partial outcomes instead of silently dropping them.
- Do not bypass robots.txt, authentication, paywalls, CAPTCHAs or access controls.
- Do not enable browser rendering for untrusted arbitrary targets until connection-time network isolation is in place.

## First implementation slice

The first code-focused change should introduce the canonical extraction contracts and capability registry, then adapt one representative parser from each major family behind the same contract. Add regression tests before migrating the remaining parsers. This creates a stable foundation for improving extraction quality without coupling the platform to any single subject area.


## Implemented foundation in PR #50

The first code slice adds:

- `webscout/contracts.py`: Pydantic canonical source, text-block, table, generic-record and extraction-result models.
- `webscout/capabilities.py`: a registry of the 12 currently implemented format families and their parser identifiers.
- `webscout/engines.py`: every successful format route now attaches an `extraction_result` canonical envelope while retaining the existing legacy top-level fields for backward compatibility.
- `tests/test_universal_contracts.py`: contract tests for HTML, PDF, CSV and DOCX plus registry coverage.

The envelope keeps collection, extraction, completeness, automated validation and human-review states distinct. Original text is retained in the canonical output. Existing parser tables are represented as tables with source-location hints where available. Detection evidence reports the MIME type, URL extension and selected simple signatures; it is explanatory and does not imply certainty.

This is a compatibility foundation, not completion of all roadmap phases. In particular, generic records are not yet automatically populated from every parser's existing record-specific structures; image assets are not downloaded or archived as first-class objects; language identification is not calibrated; advanced table reconstruction and new format adapters remain separate work. The capability registry describes current adapter families and should be extended only alongside implementation and tests.
