# ADR: Isolated collection worker and enforced egress

**Status:** Proposed reference architecture — not implemented or deployed  
**Date:** 2026-12-03  
**Decision owner:** WebScout AI maintainers

## Context

WebScout currently executes `Crawler.run()` inside the Streamlit application process. The crawler's HTTP client and optional Playwright/Chromium renderer make outbound connections after application-level URL validation. DNS preflight checks do not pin the destination used by the eventual connection, so they cannot independently prevent DNS rebinding or SSRF.

The hosted Streamlit deployment has not been audited for connection-time egress enforcement. A Dockerfile or Compose file alone would not prove that direct outbound traffic is blocked.

## Decision

Separate user interaction from collection execution:

- **Web UI:** Streamlit validates user inputs, creates bounded collection jobs, displays status/results and never fetches user-supplied source URLs itself.
- **Job API / broker:** Accepts a strict, versioned job schema; authenticates the UI; applies job size, concurrency and rate limits; stores job state.
- **Collection worker:** Runs the existing crawler in a dedicated, non-root, resource-limited container with no host, cloud metadata, orchestration or unrelated application credentials.
- **Egress enforcement point:** A controlled outbound proxy or network policy validates the actual destination IP at connection time. The worker has no direct internet route and can reach only the enforcement point. The proxy/firewall has no inbound exposure to the public internet.
- **Result store:** Stores bounded result payloads and provenance. The UI retrieves results by opaque job ID; the worker does not call back to arbitrary URLs.

Both HTTPX and Chromium must use the same enforcement point. The worker must not be able to bypass it using direct sockets, alternate DNS, IPv6, UDP/QUIC, WebSockets, proxy overrides or another network interface.

## Job contract requirements

The job schema must be explicit and versioned. It may contain:
- 1–10 validated starting HTTP(S) URLs;
- a bounded research goal and allowed extraction fields;
- bounded page count, depth, response-byte limit, timeout and delay;
- allowlisted feature flags for document OCR and browser rendering;
- a correlation ID and idempotency key.

It must not contain executable code, arbitrary Python objects, shell commands, user-selected proxy settings, environment variables, secrets, or unrestricted crawler configuration. Enforce schema and limits on the worker too; do not trust the UI's validation.

## Network policy requirements

The enforcement point must:
- validate the resolved destination IP at connection time and pin that address for the connection while preserving hostname-based TLS SNI/certificate verification;
- reject prohibited IPv4 and IPv6 destinations, including loopback, private, link-local, unique-local, multicast, unspecified, reserved, benchmark, carrier-grade NAT and cloud metadata/service ranges;
- re-check every new connection and redirect; do not authorize a redirect based on the first public hop;
- apply the same policy to browser subresources, iframes, scripts, fetch/XHR, WebSockets and proxy tunnels;
- deny direct worker egress and outbound DNS bypass;
- log denied destination classes without logging credentials, authorization headers or sensitive query values.

A URL-domain allowlist by itself is insufficient. A proxy that validates only a hostname and independently resolves it without validating/pinning the resulting destination IP is insufficient.

## Browser mode

JavaScript rendering remains disabled by default for untrusted jobs. It can be enabled only after the browser runs inside the isolated worker and browser traffic is proven to use the same enforced egress path as HTTP traffic. Keep service workers blocked, downloads disabled, resource budgets bounded and browser permissions minimal.

## Acceptance tests before enabling arbitrary public submissions

Run tests in an isolated, controlled environment (never against third-party private or metadata services):
1. Public IPv4 and IPv6 test endpoints are reachable.
2. Loopback, private, link-local, unique-local, multicast, reserved, CGNAT and metadata test destinations are blocked.
3. A controlled hostname changing from a public address to a prohibited address is blocked at connection time.
4. Every redirect hop is checked and prohibited redirects fail closed.
5. Browser subresources, iframes, fetch/XHR, WebSockets and service-worker paths cannot reach prohibited destinations.
6. Worker direct egress and direct DNS are denied; only the enforced proxy path works.
7. Proxy failure causes collection to fail closed rather than falling back to direct networking.
8. Resource limits, concurrency limits, job expiration and cancellation are tested.
9. Security logs redact secrets and sensitive URL query parameters.

Retain the deployed network-policy configuration and automated test evidence as release artifacts.

## Deployment decision

Use a private container platform that supports enforceable workload network policies or a hardened outbound proxy plus host/cloud firewall rules. The specific provider must be selected before writing a production deployment manifest because network-policy capabilities and firewall semantics differ by provider.

The current Streamlit Community Cloud app may remain the UI for controlled, human-reviewed use only if it does not itself fetch arbitrary submitted URLs. It must not be treated as the secure worker environment.

## Migration sequence

1. Extract a stable collection-job schema and result schema from the current Streamlit flow.
2. Wrap the existing crawler in a worker entry point; preserve extraction behavior and provenance.
3. Add an authenticated job API/broker, job status lifecycle, bounded result storage, cancellation and expiry.
4. Add the isolated worker container and enforce proxy/network policy in the chosen hosting environment.
5. Configure HTTPX and Playwright to use the mandatory proxy; fail startup if the proxy is missing or unreachable. No direct-egress fallback.
6. Add integration tests for all acceptance criteria and run them against the deployed network boundary.
7. Change Streamlit to submit jobs and render results; remove direct crawler execution from the public UI process.
8. Enable untrusted public submissions only after all acceptance evidence is reviewed.

## Explicit non-goals

- Do not bypass robots.txt, authentication, paywalls, CAPTCHAs, anti-bot protections or rate limits.
- Do not claim SSRF protection from URL parsing or unit tests alone.
- Do not mark the hosted deployment production-secure until connection-time enforcement and bypass-resistance are demonstrated.
