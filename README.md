# WebScout AI — Autonomous Web Data Collection Agent

WebScout AI is a standalone, local-first web data collection workspace. It turns a list of public URLs into structured records, follows same-domain links within explicit limits, extracts page text/tables/metadata, validates output, and exports CSV/JSON. An optional Hugging Face model can turn a natural-language request into a constrained extraction plan. The model never writes or executes Python and cannot override crawler safety controls.

## Product scope

- Public-page crawling with same-host link discovery and strict page/depth limits.
- HTML extraction: title, description, canonical URL, headings, text, links and HTML tables.
- Optional CSS selectors for custom fields.
- Robots.txt checks, per-host delay, timeouts and response-size checks.
- SSRF protections: only HTTP(S), reject credentials, localhost, private/reserved IPs and unsafe DNS resolutions; revalidate redirects.
- Optional Hugging Face inference for a JSON extraction plan; deterministic extraction works without any AI credentials.
- CSV and JSON downloads, crawl logs and source URLs for provenance.

## Architecture

```text
Streamlit UI
   │ URL(s) + crawl policy + optional natural-language goal
   ▼
Plan service ── optional Hugging Face InferenceClient (JSON plan only)
   │ validated plan; no arbitrary code
   ▼
Crawl orchestrator
   ├── URL/SSRF guard + robots policy
   ├── HTTPX fetcher + same-host link discovery
   └── BeautifulSoup parser + optional CSS selectors
   ▼
Structured records + validation + provenance
   ▼
CSV / JSON exports
```

## Run locally

Python 3.11+ is recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Optional AI planning:

1. Create a Hugging Face access token with inference permissions.
2. Set `HF_TOKEN` in your environment or Streamlit secrets.
3. Optionally set `HF_MODEL` (default: `Qwen/Qwen2.5-7B-Instruct`).

The AI feature is optional. Without a token, the application uses the user's URLs and deterministic extraction defaults.

## Deploy to Streamlit Community Cloud

1. Push this repository to GitHub.
2. Create a Streamlit Community Cloud app pointing to `streamlit_app.py`.
3. Add `HF_TOKEN` and optionally `HF_MODEL` under app Secrets if AI planning is desired.
4. Keep secrets out of Git. The crawler runs from Streamlit's hosting environment, so respect target sites' terms, robots rules and rate limits. Streamlit's ephemeral filesystem means crawl results should be downloaded or stored in an explicitly configured database/object store for persistence.

## Safety and responsible use

- Only crawl public pages you are authorized to access.
- Respect each site's terms, robots.txt directives and rate limits.
- Do not use this tool to bypass authentication, paywalls, CAPTCHAs, bot protections or access controls.
- Do not submit personal, confidential or regulated information for extraction.
- The app deliberately blocks private-network and local addresses to reduce SSRF risk. Network egress restrictions at the deployment layer are still recommended.
- The current implementation does not support authenticated sessions, proxy rotation, CAPTCHA solving, browser fingerprint evasion, or large-scale distributed crawling.

## Tests

```bash
pytest -q
```

The test suite uses mocked HTTP responses and does not crawl external websites.

## Current release status

This is an initial working foundation, not a production-certified crawler. The current release requires user-supplied starting URLs and extracts static HTML; it does not yet provide search-engine discovery, JavaScript-rendered browser crawling, or autonomous multi-step navigation. Before handling sensitive or high-volume workloads, add a persistent job queue, tenant authentication, quotas, centralized audit logging, egress firewall rules, monitoring, and a security review.
