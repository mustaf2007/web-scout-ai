# WebScout AI — Deployment Network Security Hardening

**Status:** Deployment requirements and verification checklist; not an implemented firewall or certification.

WebScout performs application-level URL validation before HTTP requests and browser resource requests. That validation rejects non-public IP addresses and checks DNS answers at preflight time. It cannot guarantee that the HTTP client or Chromium connects to the same public address that was checked. DNS can change between validation and connection (DNS rebinding), and an application process cannot reliably enforce network boundaries by URL parsing alone.

## Required deployment boundary before accepting arbitrary untrusted URLs

### 1. Isolate collection execution
- Run HTTP collection and browser rendering in a dedicated worker/container or equivalent isolated runtime.
- Do not mount host credentials, cloud instance credentials, Docker sockets, orchestration credentials, SSH keys, or unrelated application secrets into the worker.
- Run as a non-root user with a read-only root filesystem where practical, bounded temporary storage, CPU/memory/process limits, and a strict execution timeout.
- Keep browser rendering disabled for untrusted submissions until the browser worker has the same enforced egress boundary as the HTTP worker.

### 2. Enforce destination policy at connection time
Apply egress policy outside the Python process, at a firewall, network policy, hardened outbound proxy, or equivalent control that sees the actual destination IP for every connection.
- Permit only required outbound DNS resolution through controlled resolvers and HTTP/HTTPS to public destinations.
- Deny loopback, private, link-local, carrier-grade NAT, multicast, unspecified, reserved, benchmark, IPv4-mapped IPv6 private destinations, IPv6 unique-local/link-local, and cloud metadata/service ranges.
- Apply the policy to IPv4 and IPv6. Do not assume blocking IPv4 alone is sufficient.
- Resolve and validate all A/AAAA answers at connection time; reject the connection if any selected address is prohibited. Prefer pinning the validated address for that connection while preserving the original hostname for TLS SNI and certificate verification.
- Re-apply the policy for every new connection, redirect, browser subresource, WebSocket, and proxy tunnel. A public first hop must not authorize a private redirect destination.
- Prevent direct network egress that bypasses the enforcement proxy or network policy.

A proxy that merely checks the URL hostname and then independently resolves it without pinning/checking the resulting destination IP does not close the DNS-rebinding gap.

### 3. Preserve application-level safeguards
Keep the existing controls in place as defense in depth:
- public URL preflight validation;
- robots.txt checks and fail-closed behavior when policy cannot be verified;
- bounded redirects, page count, depth, request count, response bytes, timeouts and delays;
- same-host restrictions where selected;
- browser request allowlists and blocked resource types;
- explicit diagnostics for denied, rate-limited, oversized and inaccessible resources.

Do not weaken robots rules, retry with evasion techniques, or follow opaque API cursors or undocumented pagination parameters.

### 4. Required security acceptance tests
Before enabling arbitrary user-supplied URLs in a public deployment, verify the deployed network boundary—not just unit tests—with controlled test infrastructure:
1. Public IPv4 and IPv6 destinations remain reachable.
2. Loopback, RFC1918, link-local, unique-local, multicast, reserved and metadata-service destinations are blocked.
3. A hostname that changes from a public answer to a private answer between requests is blocked at connection time.
4. Redirect chains to prohibited destinations are blocked at every hop.
5. Browser subresources, iframes, scripts, fetch/XHR, WebSockets and service-worker paths cannot reach prohibited destinations.
6. Alternate IP encodings, IPv4-mapped IPv6 and mixed public/private DNS answer sets are rejected.
7. Direct egress cannot bypass the proxy/firewall.
8. Logs record the blocked destination class without exposing credentials, authorization headers or sensitive query values.

Use a controlled test domain and isolated test network. Do not probe third-party metadata services or private networks.

### Deployment verification record

| Control | Evidence to retain |
|---|---|
| Worker isolation | Container/runtime configuration and non-root identity |
| Egress enforcement | Firewall/network-policy/proxy configuration |
| DNS pinning / destination validation | Proxy or network-layer implementation and test results |
| Redirect enforcement | Automated tests showing each hop is checked |
| Browser isolation | Browser worker policy and subresource tests |
| IPv4 and IPv6 | Separate positive and negative test results |
| Metadata endpoint denial | Controlled test result showing denial |
| Bypass resistance | Evidence that direct outbound connections are denied |
| Operational monitoring | Alerting for denied egress and anomalous request volume |

## Current WebScout status

The repository's URL validator and browser routing provide useful application-level safeguards. They do **not** implement or prove connection-time egress enforcement, DNS pinning, or deployment isolation. The hosted Streamlit environment has not been audited for these controls. Until deployment evidence is recorded, treat arbitrary untrusted URL collection as a security limitation and keep the product restricted to controlled, human-reviewed use.

This document is a deployment checklist, not a claim that these controls are already configured.

## Browser fail-closed application guard

The application now requires an explicit `WEBSCOUT_BROWSER_EGRESS_ISOLATED=1` deployment setting before JavaScript rendering can be enabled. The setting is an operator attestation, not an enforcement mechanism: do not set it unless the actual browser worker is isolated and its outbound IPv4/IPv6 destinations are restricted at connection time, including redirects and subresources. The default is disabled. This guard does not solve DNS rebinding for the ordinary HTTP crawler; connection-time egress enforcement remains a release blocker for arbitrary untrusted URLs.
