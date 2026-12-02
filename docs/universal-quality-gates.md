# Universal quality gates

## Purpose

WebScout handles heterogeneous public sources. A successful HTTP response is not proof of a successful extraction, and a parser completion flag is not human validation. This shared quality layer gives every collected source record a consistent, conservative quality assessment.

## Contract

```text
quality_status: passed | needs_review
completeness_status: complete | partial | failed | unknown
quality_checks: [{check, status}]
extraction_warnings: [human-readable warning]
```

The quality gate preserves extracted fields, checks source provenance, reconciles truncation and completeness flags, normalizes malformed warning containers, and flags known content-protection text.

Quality status is separate from human approval. A passed status means only that these automated checks found no issue. It does not establish factual correctness, source completeness, vacancy relevance, or human approval.

## Collection summary

The collection summary counts source records by quality status, completeness status and document type. These are source-record counts, not counts of repeated items, statistical observations or validated research data. Do not use the summary to infer coverage of undiscovered URLs.

## Engineering rule

Every discovered defect should produce a correction at the responsible shared component, a regression test reproducing the failure, and an update to this contract when a reusable quality rule is introduced.

Deployment-level controls—especially connection-time egress restrictions and DNS-rebinding protection—remain separate requirements and are not solved by application-level checks.

## Export integrity

CSV and TSV exports use the standard library CSV writer with explicit quoting,
UTF-8 content preservation and deterministic first-seen column ordering. Embedded
newlines, quotes, tabs, delimiters and Unicode text are retained as field content,
not interpreted as new rows or columns. Nested mappings and sequences are encoded
as deterministic JSON within a cell. Regression tests parse both formats back and
compare multiline OCR text and other challenging values.

Delimited exports preserve source text. They do not silently rewrite values for
spreadsheet formula safety; users should treat untrusted exported content as data
and review it before executing formulas in spreadsheet software.

## Cross-source research quality helpers

The companion `webscout.research_quality` module provides deterministic, reusable
helpers for different research domains and source types:

- **Date-aware URL prioritisation:** recognizes year, year/month and full-date URL
  path patterns. It ranks URLs overlapping the requested date window first,
  retains unknown-date URLs for later review, and places explicit out-of-window
  URLs last. URL path dates are treated as period evidence, not verified
  publication dates.
- **Research-record classification:** applies caller-supplied inclusion and
  exclusion terms and returns `relevant`, `excluded` or `uncertain`, together
  with the matched terms and reason. No-match records remain uncertain rather
  than being silently discarded.
- **Deduplication:** uses canonical source URLs first, then a complete
  title/employer/publication-date identity. Ambiguous records are retained and
  duplicates are returned in an audit list.
- **Coverage reporting:** reports collected records by requested publication
  year, classification and quality status, while explicitly distinguishing
  observed records from undiscovered source coverage.

These are reusable building blocks, not automatic claims that every workflow
already invokes every helper. Integrations must preserve each helper's evidence
and review status. Domain-specific rules (for example, vacancy versus
scholarship classification) should be supplied as configuration rather than
hard-coded as universal assumptions.

## Regression strategy across source types

Regression coverage must not depend on one website. Keep representative
fixtures and tests for:

- HTML pages with complete content, shell-only content, protected content and
  truncated bodies;
- sitemap year/month/day paths, unknown dates and out-of-window candidates;
- RSS/Atom feeds, including capped and malformed feeds;
- JSON APIs, pagination metadata and schema variations;
- PDFs and OCR outputs, including multiline text and uncertain extraction;
- CSV/TSV/XLSX and document exports, including embedded delimiters, quotes,
  Unicode and newlines;
- repeated records with URL duplicates, complete identity duplicates and
  insufficient identity evidence.

QaranJobs is one domain-specific historical-vacancy regression case. It must
sit alongside other source and format fixtures, including the World Bank API
regression, rather than becoming a dependency of the general quality framework.

## Application integration: research records

The Universal Records results view now runs the shared research analysis helper
on collected repeated records:

- Researchers may optionally configure inclusion and exclusion terms in the
  workspace. Terms are split on commas or new lines.
- Each record receives a transparent classification label and matched-term
  evidence. With no configured terms, records are labelled
  `not_classified`, not incorrectly treated as irrelevant.
- Duplicate candidates are reported with original input indices and the
  matching method. They remain in the visible dataset and exports; the UI does
  not silently remove them.
- Coverage shows known publication dates, unknown dates and collected records
  by requested year when the research objective contains an explicit year
  range. Observed years outside the requested window are retained separately,
  so out-of-scope pages are visible rather than silently omitted. A source-page
  coverage panel is also available even when no repeated records were extracted.

The coverage panel is scoped to extracted Universal Records. It does not
represent every source page, every discovered URL, or full archive completeness.
Domain-specific terms must be selected for the research question. The
QaranJobs fixture demonstrates one historical-vacancy use case and includes
out-of-window, scholarship, career-advice and undated homepage examples.



### Date evidence semantics

Coverage keeps publication metadata separate from date-shaped URL paths.
Only explicitly publication-labelled fields (for example, `publication_date`
or `published_date`) count as publication-date metadata. Ambiguous fields such
as `date` or `deadline` are not silently treated as publication dates.
Year/month/day path segments are shown separately as **unverified URL date
evidence**. This is useful for archive prioritisation and triage, but does not
prove when the content was published. The UI displays both measures and
unknown-date counts.
