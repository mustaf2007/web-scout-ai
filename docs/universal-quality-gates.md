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