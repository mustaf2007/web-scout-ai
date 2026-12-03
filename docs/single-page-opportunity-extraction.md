# Standalone opportunity-page extraction

WebScout supports two distinct HTML record shapes:

- **Repeated-item extraction** discovers multiple cards, table rows or JSON-LD objects on listing pages. Its minimum repeated-item threshold remains at least two.
- **Standalone-page extraction** creates at most one candidate from an individual detail page. It does not depend on the repeated-item threshold and is intended for vacancy, recruitment and consultancy detail pages.

The standalone extractor is deterministic. It requires substantive page text, an opportunity-related signal and at least two independent metadata signals (or explicit publication and deadline evidence with an opportunity marker). It reads explicit labels such as publication date, deadline, location, category and employment type. It does not invent missing values.

Each candidate retains its original source URL, source title, evidence text, field-level evidence, extraction method, completeness status, quality status and source warnings. A source-level `needs_review` status is preserved on the candidate; it does not suppress record creation.

Opportunity type is assigned only when the page contains clear textual evidence for employment or consultancy. Ambiguous cases are retained as `uncertain` for review. A TOR page is not automatically treated as a staff vacancy.

## Regression coverage

`tests/test_opportunities.py` covers one-page Mercy Corps and IRC opportunities, a SIDRA consultancy TOR, publication-date/deadline separation, source warnings, field evidence and rejection of a generic homepage.

These tests establish deterministic extraction behaviour for the supplied fixture content. They do not establish historical coverage of the QaranJobs site or guarantee extraction from every external job board.

Universal records are available as CSV, TSV and JSON downloads. CSV and TSV use the shared lossless delimited serializer, including JSON encoding for nested evidence fields and correct quoting for multiline descriptions.
