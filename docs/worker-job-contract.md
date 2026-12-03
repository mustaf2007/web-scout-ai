# Worker job contract

The versioned worker contracts are implemented in `webscout.worker_contract.CollectionJob` and `webscout.worker_contract.CollectionResult`.
It is a strict, versioned Pydantic schema intended for a future authenticated queue or
job API. It is not a queue, API, worker process, or network security boundary.

## Contract guarantees

- Versioned envelope with a UUID job identifier and timezone-aware submission time.
- One to ten normalized HTTP(S) start URLs.
- Bounded page, depth, delay, timeout and response-byte limits.
- Robots enforcement and same-host-only collection are mandatory.
- Extraction fields, selectors and goal terms are bounded and validated.
- Unknown fields are rejected; browser rendering and OCR are explicitly disabled.\n- Worker results require a matching job UUID, timezone-aware completion time, bounded records/logs, and a source URL on every record.\n- Result status is explicit (`succeeded`, `partial`, or `failed`); failed results cannot silently carry collected records. Serialized results are capped at 25 MB.

URL validation in this schema is syntax/literal-IP preflight only. It deliberately
does not perform DNS resolution because validation-time DNS is not sufficient to
secure the eventual connection. The isolated worker must send every outbound
connection through the deployment's mandatory egress enforcement point, which
must validate and pin the actual destination IP. Redirects and browser resources
must be subject to the same enforcement. Do not treat a successfully parsed job
as authorization to fetch it.

## Validation

Run:

```bash
python -m pytest -q tests/test_worker_contract.py
python -m compileall -q webscout
```

The contract remains unwired from Streamlit until the authenticated job transport,
worker isolation and connection-time egress controls are implemented and tested.
