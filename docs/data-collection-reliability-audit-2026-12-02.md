# WebScout AI — Baseline Data Collection Reliability Audit

**Audit date:** 2026-12-02  
**Repository:** `mustaf2007/web-scout-ai`  
**Audited ref:** `fix/world-bank-observation-pipeline`  
**Audited commit:** `d975eec32ad2a167225d231aed6ee3173e1c5b02`  
**Pull request:** #39 (open; not merged)  
**Audit branch:** `audit/data-collection-reliability`  
**Scope:** Source-code and test-suite review plus the completed GitHub Actions checks on the audited commit. This is a baseline audit, not a certification of all public websites.

## 1. Executive summary

WebScout AI has a substantial deterministic extraction pipeline and automated fixture coverage for multiple document families. The latest CI run passed **177 tests with 3 skipped**, and the live World Bank integration workflow passed **3 tests**. The live tests cover the three Somalia World Bank indicator endpoints configured by the integration suite; the Somalia GDP regression fixture independently checks 66 annual observations from 1960–2025.

These results demonstrate that selected code paths work. They do **not** demonstrate that the hosted Streamlit application reliably extracts content from arbitrary live websites, PDFs, spreadsheets, or third-party APIs. Most non-World-Bank format tests use generated fixtures and mocked HTTP responses.

**Baseline verdict: PARTIALLY VERIFIED.** The app is suitable for controlled, source-by-source research collection with human review. It should not yet be represented as universally reliable or production-certified for arbitrary public-web extraction.

## 2. Verified architecture

The repository implements this broad pipeline:

`Streamlit UI → bounded crawler → URL/robots checks → optional browser/OCR → format router → format-specific parser → evidence/relevance metadata → generic records/statistical observations → session display and exports`

Key implementation areas:
- `webscout/crawler.py`: bounded HTTP retrieval, robots policy, sitemap/feed discovery, same-host crawling, optional browser rendering, and response routing.
- `webscout/safety.py`: public HTTP(S) URL validation and DNS preflight checks.
- `webscout/discovery.py`: RSS/Atom, sitemap and raw JSON parsing.
- `webscout/engines.py`: MIME/extension/signature-based document routing.
- `webscout/extract.py`: HTML text, headings, links, metadata, tables and narrative segments.
- `webscout/documents.py`: PDF and raster-image extraction, optional OCR.
- `webscout/json_normalizer.py`: nested JSON normalization, World Bank adapter, statistical observation mapping and observation exports.
- `webscout/records.py`: repeated HTML, table, JSON, XML and explicitly labelled narrative record extraction.
- `webscout/statistics.py`: heuristic year/value extraction from tables.
- `streamlit_app.py`: collection workflow, session-state results, review workspace and downloads.

## 3. Source-type compatibility matrix

The statuses below distinguish code-path support from live external-source verification.

| Source type | Baseline status | Evidence and limitation |
|---|---|---|
| HTML | Partially verified | Parser and crawler fixtures exist. HTML text is bounded; table extraction is limited to the first 20 tables and page text is capped. No representative live-site extraction audit has been completed. |
| PDF with text layer | Partially verified | PDF parser tests use mocked PDF objects/fixtures. Page/table provenance is implemented. No real public PDF corpus was validated in this audit. |
| Scanned PDF / OCR | Experimental, partially verified | OCR is opt-in and bounded; tests mock OCR dependencies. OCR accuracy against real multilingual scanned reports is not established. |
| PNG/JPEG/TIFF | Partially verified | Image metadata and OCR fixtures exist. OCR is opt-in and bounded. No live image-source accuracy evaluation was completed. |
| JSON | Partially verified | Generic JSON preservation and normalization tests exist. Live API verification is limited to World Bank Indicators API cases. |
| World Bank Indicators API v2 | Verified for tested cases | Live integration workflow passed 3 tests. GDP regression fixture checks 66 annual observations, source evidence, identity and precision. This does not certify other API providers. |
| Generic paginated JSON APIs | Partial / not demonstrated end-to-end | Generic pagination metadata can be normalized, but crawler pagination is specifically implemented for recognized World Bank country/indicator endpoints. A generic next-link/cursor collector is not established. |
| XML | Partially verified | XML routing and repeated-element extraction are covered by fixtures. No live XML portal was audited. |
| CSV | Partially verified | CSV parser and record mapping are fixture-tested. Parser caps are applied; large-file completeness and real-world dialect edge cases were not live-verified. |
| XLSX | Partially verified | XLSX parser fixtures exist. Legacy XLS is documented as unsupported. Large workbook completeness and formula/cache semantics need source-level verification. |
| DOCX/PPTX | Partially verified | Format parser fixtures exist. Real public reports and complex layouts were not evaluated. |
| RSS/Atom | Partially verified | Feed parser and discovery paths are fixture-tested. No live feed collection was evaluated. |
| TXT/Markdown | Partially verified | Parser fixtures and line/paragraph provenance are present. No live source corpus was evaluated. |
| HTML pagination / large websites | Not sufficiently verified | Sitemap and link discovery are implemented with page/depth/host limits. No live multi-page site completeness benchmark was run. |
| Statistical tables in HTML/PDF | Heuristic / review required | Year/value extraction is implemented, but the README correctly identifies it as heuristic; candidates are not verified official statistics. |
| Search-engine discovery | Unsupported | README says search-engine discovery is not implemented. |

## 4. Automated verification completed

### GitHub Actions on audited commit

Commit: `d975eec32ad2a167225d231aed6ee3173e1c5b02`

- Standard test workflow: **success** — `177 passed, 3 skipped`.
  Run: https://github.com/mustaf2007/web-scout-ai/actions/runs/46860492233
- Live World Bank integration workflow: **success** — `3 passed`.
  Run: https://github.com/mustaf2007/web-scout-ai/actions/runs/46860485980

The standard workflow also completed dependency installation, Chromium installation, Tesseract installation, and compile checks successfully.

### Somalia GDP regression

Fixture-backed regression coverage asserts:
- 66 records;
- annual years 1960–2025;
- exact source values compared against the retained TSV source export;
- source URL, evidence hash and record ID consistency;
- decimal precision and null handling;
- export consistency and duplicate handling in the associated regression suite.

This fixture is a strong regression test, but a fixture is not a substitute for repeated live comparisons with the source API.

### Format routing tests

The crawler format-routing test exercises 12 format families using generated or fake responses. The PDF branch in that routing test substitutes a fake PDF extractor. Separate PDF tests also use mocked PDF parser objects. These are valuable deterministic tests, but they are not end-to-end validation against live websites and real-world documents.

## 5. Confirmed limitations and risks

### Finding A — External-source coverage is narrow
**Severity: Medium — verification gap**

Only World Bank API live integration was observed passing. FAOSTAT, FAO publications, African Development Bank, UN portals, Somalia national statistics sources, academic publishers and live public PDF reports were not tested through the actual WebScout crawler in this audit.

**Impact:** The app's behavior on those domains, formats, redirects, response headers, rate limits and page structures remains unknown.

**Recommended action:** Add a controlled live-source evaluation suite with a small set of stable, permitted URLs, explicit expected outputs and separate network-dependent CI. Do not equate HTTP 200 with successful extraction.

### Finding B — Generic API pagination is not a general collector
**Severity: Medium — functional limitation**

The crawler queues subsequent pages for the recognized World Bank country/indicator API pattern. Generic JSON normalization can inspect common pagination metadata, but the crawler does not establish a general adapter for arbitrary next URLs, cursor tokens or provider-specific pagination contracts.

**Impact:** Generic API datasets may be incomplete even when their payload contains pagination metadata.

**Recommended action:** Add opt-in, explicitly configured pagination adapters (next URL, page parameter, cursor path, stop condition), each with safety validation, maximum-page budgets, duplicate detection and visible completeness status. Do not guess undocumented API pagination schemas.

### Finding C — Generic JSON field mapping is not wired into the current Streamlit normalization call
**Severity: Medium — UI/backend capability gap**

The normalization library accepts a documented `field_mapping`, but the current `streamlit_app.py` call to `normalize_json_payload` supplies the payload, source URL and retrieval metadata without a user-provided field mapping.

**Impact:** The library exposes a mapping capability, but the inspected UI flow does not currently let a user map a generic API's indicator, geography, year and value fields into statistical observations through that call.

**Recommended action:** Add an explicit JSON API mapping panel with dotted-path validation, preview, provenance retention and a rule that incomplete mappings remain generic records. Add UI-level tests.

### Finding D — Parser truncation limits need visible completeness reporting
**Severity: Medium — data completeness risk**

The code contains deliberate limits, including:
- crawler page/depth and response-byte limits;
- HTML text and table limits;
- CSV row/column limits;
- XLSX sheet/row/column limits;
- document table/slide/paragraph limits;
- repeated-record and JSON normalization limits.

The JSON normalizer has explicit warnings for its payload and record caps. Other format parsers also apply hard caps; the audit did not establish that every cap is surfaced consistently in the record, UI and export metadata.

**Impact:** A user may mistake a bounded extraction for a complete source dataset if the relevant limit is not visible at the point of use.

**Recommended action:** Standardize `truncated`, `limit_name`, `limit_value`, `items_seen`, `items_extracted` and `completeness_status` metadata across every parser and display it beside counts and exports. Add boundary tests for each parser.

### Finding E — DNS rebinding / network egress protection remains a known security risk
**Severity: High before accepting arbitrary untrusted URLs**

The URL validator performs DNS preflight validation, but the HTTP client and Chromium resolve hostnames again at connection time. The README and UI explicitly acknowledge that this does not eliminate DNS rebinding and that the hosted deployment does not provide verified network-level egress isolation.

**Impact:** Application-level preflight alone is not a complete SSRF defense for arbitrary user-supplied URLs.

**Recommended action:** Before allowing untrusted users to submit arbitrary URLs, use network-level egress controls or an isolated fetch/browser worker that blocks private, loopback, link-local, reserved and metadata-service destinations at connection time, including after redirects and DNS changes. Keep browser rendering disabled for untrusted targets until that boundary is enforced. Do not weaken current safeguards.

### Finding F — Session-only collection history
**Severity: Low / product limitation**

The README states that persistent job queues, database-backed history, accounts and multi-tenancy are not implemented. The inspected UI stores collection results in Streamlit session state.

**Impact:** Results and review decisions are not a durable, shared collection history.

**Recommended action:** If durable research projects are required, design persistence and job management separately, with explicit retention, access control and provenance requirements.

### Finding G — Browser rendering and OCR remain experimental
**Severity: Medium — quality limitation**

Both are opt-in. Browser rendering can be incomplete when pages depend on third-party CDNs or blocked resources. OCR is bounded and can contain recognition errors. OCR-derived table candidates remain review-only.

**Recommended action:** Evaluate representative JavaScript-heavy websites and real scanned multilingual reports, report per-page extraction status and retain human verification for OCR/table candidates.

## 6. What works based on current evidence

- The application routes the tested set of 12 document families through format-specific code paths.
- The standard CI suite passes on the audited commit.
- The three live World Bank integration tests pass.
- The Somalia GDP fixture regression validates 66 observations and preserves source values/evidence identifiers.
- The World Bank adapter retains decimal-safe numeric values, null distinctions and observation provenance.
- The application includes source evidence, extraction-method labels and provenance fields in multiple record paths.
- robots.txt is enforced in the UI and the crawler fails closed when the robots policy cannot be verified, except when the robots resource explicitly returns 404/410.
- The application documents unsupported formats and important limitations rather than claiming universal compatibility.

## 7. Not verified in this audit

- Live extraction accuracy for non-World-Bank websites, APIs and documents.
- Live HTML pagination completeness across a representative multi-page site.
- Generic API cursor/next-link pagination.
- Real-world table fidelity for complex PDFs, scanned reports and spreadsheets.
- Full UI interaction testing in the hosted Streamlit deployment.
- Hosted deployment runtime behavior after the audited commit.
- Network-level SSRF/DNS-rebinding protection.
- Performance under concurrent users or large-scale collection.
- Durable persistence, job recovery and multi-user isolation.

## 8. Prioritized next steps

1. **P0 security boundary:** establish and test network-level egress protection before accepting arbitrary untrusted URLs.
2. **P1 completeness reporting:** make every parser/crawler cap visible in result metadata, UI and exports.
3. **P1 generic API mapping:** connect user-defined dotted-path mappings to the Streamlit JSON API workflow.
4. **P1 generic pagination:** implement explicit provider/config-driven pagination with strict page budgets and provenance.
5. **P2 live-source matrix:** evaluate a representative set of public HTML, PDF, CSV/XLSX, XML and API sources (including FAO, AfDB, UN and national statistics portals where access is permitted).
6. **P2 hosted UI verification:** test collection, result review, filtering and downloads against the deployed app, without deploying this branch.
7. **P3 persistence:** consider durable project history and background jobs only if product requirements call for them.

## 9. Final assessment

**Status: PARTIALLY VERIFIED — suitable for controlled, human-reviewed collection on tested paths; not yet certified for reliable collection across arbitrary public sources.**

Do not advertise universal source coverage or complete extraction. The most valuable engineering work now is not a broad rewrite: close the egress security gap, expose truncation/completeness metadata, connect generic API mappings in the UI, and add evidence-backed live-source tests beyond World Bank.

No production code was changed during this baseline audit. No merge or deployment was performed.


---

## 8. Follow-up verification addendum — 2026-12-02

This addendum supersedes baseline statements above where the implementation or evidence has since changed. The original audit remains a record of the earlier audited ref and its findings.

### Updated implementation findings

- **Generic JSON mapping:** the Streamlit Advanced settings now expose validated field mapping and pass it to JSON normalization. Incomplete mappings remain generic evidence rather than being promoted to statistical observations.
- **Generic JSON pagination:** the crawler now follows an explicit absolute or origin-relative `next` URL only when it remains on the same origin and passes public-URL validation. Opaque cursor values and guessed page-number parameters are not followed. Provider-specific pagination adapters remain future work.
- **Completeness reporting:** common extraction status, completeness status, truncation flag and warning metadata are now applied across the supported parsers and JSON normalization. UI summaries surface partial/warning sources. A complete status means no known parser limit or warning was detected; it is not proof of source-level completeness.
- **CSV MIME fallback:** live verification identified that a CSV URL served as `text/plain` was routed as plain text. Routing now gives a `.csv` extension precedence over generic `text/plain`, with a unit regression test.

### Updated verification evidence

Latest verified feature branch head at time of addendum: `be34d4e7d387904268c2b445a8a27ac02b60eb32`.

- Standard CI: **204 passed, 8 skipped**. The opt-in live suites are run separately.
  https://github.com/mustaf2007/web-scout-ai/actions/runs/46871267397
- Independent public-source live smoke tests: **5 passed** across HTML, XML, CSV, JSON and PDF.
  https://github.com/mustaf2007/web-scout-ai/actions/runs/46871256959
- World Bank live API integration: **3 passed**.
  https://github.com/mustaf2007/web-scout-ai/actions/runs/46871257149

The public-source suite respects robots.txt. The W3C PNG specification URL used during initial test development was disallowed by its robots policy and was replaced with a permitted HTML sample; no robots restriction was bypassed.

### Risks that remain open

1. **DNS rebinding / SSRF:** application-level DNS preflight cannot pin the address used by HTTP and Chromium at connection time. Deployment-level egress controls or a hardened isolated fetch/browser worker are still required before accepting arbitrary untrusted URLs.
2. **Breadth of live validation:** five controlled public resources and three World Bank live integration cases are a limited sample. They do not validate every provider, website, API, file dialect, dynamic page or document layout.
3. **OCR and complex layouts:** multilingual OCR accuracy and complex table reconstruction have not been certified against a representative real-world corpus.
4. **Hosted deployment:** the hosted Streamlit app has not been verified end-to-end as part of this follow-up.

**Updated verdict: PARTIALLY VERIFIED.** The tested extraction paths have stronger automated and live-source evidence, but unrestricted public-web collection and production security are not certified.

### Verification refresh — 2026-12-02 (latest feature branch head)

This refresh supersedes the earlier five-source/older-run figures above.

- Generic JSON API field mapping is wired into the Streamlit Advanced settings, with validation before normalization.
- Generic JSON pagination follows only explicit same-origin absolute or origin-relative next URLs; opaque cursors and guessed page parameters remain unsupported.
- Completeness and truncation metadata are surfaced across the instrumented parser families and in the results workspace. A complete flag is parser-level evidence only, not proof that a remote source exposed all records.
- CSV extension routing now handles a .csv resource served as generic text/plain.
- The crawler advertises JSON and GitHub vendor JSON media types in its HTTP Accept header after a live GitHub REST API test exposed an HTTP 415 interoperability issue.

Latest verified feature branch head: fc8949aabea00d7be87cb2513b1b006ac2d423f7.

- Standard CI: **204 passed, 9 skipped** — https://github.com/mustaf2007/web-scout-ai/actions/runs/46872319058
- Public-source live suite: **6 passed** (HTML, XML, CSV, JSON fixture, JSON REST API and PDF) — https://github.com/mustaf2007/web-scout-ai/actions/runs/46872313902
- World Bank live suite: **3 passed** — https://github.com/mustaf2007/web-scout-ai/actions/runs/46872313960

The standard-suite skips are opt-in network integration tests. In the World Bank workflow, the six public-source tests are skipped because that workflow enables only the World Bank suite. The independent public-source workflow passed all six cases. These are bounded smoke tests, not a representative survey of the public web.

### Security follow-up

The current safety module, HTTP crawler and browser renderer perform application-level URL/DNS/robots checks. They do not pin DNS answers to the actual connection or enforce a network egress boundary. This cannot be closed reliably by URL parsing alone. A deployment checklist was added at docs/deployment-network-security-hardening.md; it specifies the isolation, connection-time destination controls and acceptance tests required before accepting arbitrary untrusted URLs. No firewall, proxy, hosted deployment or infrastructure control was configured or certified by this repository change.

**Current verdict remains PARTIALLY VERIFIED.** Do not describe WebScout as universally reliable, production-certified, or safe for unrestricted untrusted URLs. No merge or deployment was performed.
---

## Post-merge release verification — 2026-12-02

### Main branch integration

- PR #40 was marked ready and squash-merged into `main` as commit `cbbafd0d4c51c8090e23f06ca0cf566c1884ffb6`.
- PR #40 contains the complete history of PR #39; comparison showed PR #39's head was an ancestor of the collection-reliability branch. PR #39 was closed as superseded, not separately merged.
- Issue #35 (streaming HTTP response-size limits) was closed as completed because the implementation and regression tests are included in the merged code.
- Issue #36 (deployment-level egress isolation for DNS rebinding / SSRF) remains open. Application preflight checks do not replace connection-time network enforcement.

### Main-branch CI

- Main push workflow: **204 passed, 9 skipped** — https://github.com/mustaf2007/web-scout-ai/actions/runs/46874242813
- The 9 skips are opt-in live network integration tests; the separate live suites passed on the PR head immediately before merge: **6 public-source tests** and **3 World Bank tests**.
- Compile step and standard test suite passed on the merged main commit.

### Operational release status

Source code is now on `main`. This repository does not contain proof that the hosted Streamlit Community Cloud deployment has completed a new build or that its deployed URL has been smoke-tested after the merge. If the existing Streamlit app is configured to track `main`, it should pick up the merge through its normal deployment process; verify the app's deployment status and perform a manual smoke test before treating the hosted release as confirmed.

Recommended first-run smoke test: open the app, run a small collection against a permitted public HTML page, a public CSV, and the Somalia World Bank GDP API; inspect source status and provenance; compare statistical observation CSV/JSON row counts; then test one supported document upload and confirm the export opens correctly. Keep JavaScript rendering and OCR off until their respective runtimes are confirmed available.

**Release verdict: MAIN BRANCH INTEGRATED; HOSTED DEPLOYMENT NOT YET VERIFIED.** The merged code passed standard CI and bounded live integration suites. It is suitable to begin controlled, human-reviewed use on supported public sources, but it is not certified as error-free, universally compatible, or safe for unrestricted untrusted URLs. Do not close issue #36 until deployment egress controls and acceptance tests are evidenced.