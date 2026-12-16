# Official-use readiness and release gates

**Current disposition: NOT APPROVED for unrestricted public production use.**

WebScout is suitable for controlled internal evaluation with trusted public URLs and human review. The repository does not currently provide evidence that the hosted deployment enforces connection-time network egress restrictions or isolates arbitrary collection jobs. Application-level URL validation is not a substitute for those controls.

This checklist is the release gate. A box is complete only when the named evidence is retained in the repository or deployment record.

## 1. Code and CI

- [ ] Merge the crawl-budget/discovery changes in PR #49 only after review and required checks. Its latest recorded pull-request CI run passed; the PR remains open and unmerged.
- [ ] Review and merge the canonical extraction contract in PR #50 only after a fresh CI run passes on the current head. The historical CI run for the earlier head failed one test (241 passed, 9 skipped); the fallback completeness behavior has since been corrected, but that correction has not yet been verified by a new CI run.
- [ ] Run the full deterministic test suite and compile check on the exact release commit.
- [ ] Run opt-in live public-source and World Bank integration checks; record unavailable or robots-denied sources as skips, not successes.
- [ ] Review dependency versions, vulnerability alerts, and license obligations before distribution.

## 2. Network and browser security — blocking

Before accepting arbitrary user-submitted URLs:

- [ ] Run collection in a dedicated, non-root worker/container with bounded CPU, memory, process count, temporary storage and execution time.
- [ ] Enforce outbound destination restrictions outside the Python process at connection time, for both IPv4 and IPv6.
- [ ] Deny loopback, private, link-local, unique-local, multicast, reserved and cloud metadata/service destinations.
- [ ] Prevent DNS-rebinding and mixed-answer bypasses by validating and pinning the actual destination connection while preserving TLS hostname verification.
- [ ] Re-check every redirect, new connection, browser subresource, WebSocket and proxy tunnel.
- [ ] Prevent direct egress that bypasses the enforcement layer.
- [ ] Keep browser rendering disabled for untrusted submissions until the browser worker is covered by the same enforced boundary.
- [ ] Retain controlled security-test evidence for IPv4/IPv6, DNS rebinding, redirects, browser subresources and egress bypass resistance.

Do not use third-party private networks or metadata services for security tests. Use infrastructure and hostnames controlled by the operator.

## 3. Responsible collection and privacy

- [ ] Keep robots.txt, terms-of-service, rate limits and access restrictions in force.
- [ ] Do not bypass authentication, paywalls, CAPTCHAs, anti-bot controls or other access protections.
- [ ] Publish a clear acceptable-use policy and prohibit collection of confidential, sensitive or regulated data without a lawful basis and approved controls.
- [ ] Define retention, deletion, access logging, incident response and user support procedures.
- [ ] Redact credentials, authorization headers, sensitive query parameters and personal data from logs.

## 4. Extraction quality and research integrity

- [ ] Keep collection, extraction, completeness, automated validation and human review as separate statuses.
- [ ] Treat unknown completeness as unknown; never upgrade it to complete solely because a parser returned without an exception.
- [ ] Preserve source URL, retrieval time, parser/method, original text, evidence locations, warnings and hashes where available.
- [ ] Detect and report navigation/footer boilerplate, duplicate content, empty output and suspiciously short extraction.
- [ ] Validate extracted tables and records against source evidence; OCR and heuristic PDF tables must remain review-required.
- [ ] Test representative HTML, PDF, scanned PDF, image OCR, CSV, XLSX, DOCX, PPTX, JSON, XML, feeds, Markdown, Arabic and other declared languages.
- [ ] Keep fixture tests separate from live-source checks. Do not describe a passing fixture suite as proof of arbitrary-site reliability.
- [ ] Report exact source coverage, formats, limits, language/runtime availability, truncation and blocked-resource counts.

A quality_status=passed result means only that configured automated checks passed. It is not factual verification, full-source coverage, or human approval.

## 5. Operations and release management

- [ ] Pin and review runtime dependencies; use reproducible deployment builds.
- [ ] Configure secrets outside source control and rotate any credentials exposed in logs or commits.
- [ ] Set resource budgets for response bytes, pages, depth, browser requests, timeouts and concurrent jobs.
- [ ] Add structured operational logs, health checks, error monitoring and alerts for resource exhaustion and denied egress.
- [ ] Define backup/recovery, retention, incident handling and rollback procedures appropriate to the deployment.
- [ ] Complete a manual end-to-end acceptance test in the actual hosting environment.
- [ ] Record release version, commit SHA, test results, deployment configuration, approver and rollback reference.

## 6. Evidence from the first Common Crawl extraction test

The supplied test export contained seven valid HTML source records. All seven returned HTTP 200, completed extraction, were marked complete by the then-current parser/quality pipeline, and had no extracted tables. The browser recorded 11–16 blocked requests per page. The result demonstrates a working HTML collection path for this small sample; it does not validate table extraction, OCR, multilingual extraction, broad source coverage or the correctness of the completeness classification. The extraction also included navigation/footer boilerplate, so main-content cleaning and blocked-resource classification remain quality improvements.

## Release decision

Until Section 2 is evidenced in the actual deployment and the current release commit passes CI and the applicable acceptance tests, restrict use to trusted public URLs, controlled operators and human-reviewed outputs. Do not market or describe the hosted service as safe for unrestricted arbitrary-URL crawling or as a universally accurate extraction system.
