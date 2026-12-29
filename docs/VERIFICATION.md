# Verification · 29 December 2026

Independent local lab. Windows, Python 3.11.0, PostgreSQL 17.12, n8n 2.45.7, Chrome and Node 24.22.1. See Actions for the separate Ubuntu Compose result.

- 11 pytest cases passed. Eight parallel duplicate intake requests produced a single ticket. Six simultaneous attempts to deliver one draft produced one receipt. Failed delivery rolled back. A separate reviewer was required for sensitive content. Tests also covered rule fallback, source drift, SLA and privacy.
- n8n imported into a disposable local profile. Only credentials, IDs and the internal API hostname were adapted. The webhook returned 403 for a wrong header, 201 for a synthetic email ticket and 201 for the identical replay with the same ID.
- Browser checks at 1440 and 390 CSS pixels covered sign-in, tab navigation and a ticket, source review, approval and mock delivery. The MP4 is a silent capture of those interactions, excluding login.
- Compose configuration validated locally. The desktop Docker engine was offline. CI starts a separate Compose stack, waits for API health and removes the runner volumes.
- Security review covered API boundaries, validation, DB parameter binding, output encoding, credential exclusions and private test state. The direct pinned package releases had no listed advisories in the PyPI version metadata checked on the test date. This check excludes unpinned transitive dependencies and container layers.
- Known limitations include a test-client deprecation warning on the local Starlette/httpx combination. No live connector, human customer data, paid service, production availability test or production deployment.
