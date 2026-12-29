# BLACKWALL SupportOps

An agent opens a queue, sees which responses are late and reviews the article behind each draft. Sensitive replies require a separate reviewer key. The only delivery destination is a local database table.

The design addresses two established service-desk needs, [response deadlines](https://support.zendesk.com/hc/en-us/articles/5600997516058-About-SLA-policies-and-how-they-work) and [knowledge-based draft replies](https://support.zendesk.com/hc/en-us/articles/8037936748570-Turning-on-suggested-first-replies). It has no connection to Zendesk.

**Independent portfolio demo · synthetic data only.** No client deployment, customer records, paid AI key or external delivery.

![SupportOps running with synthetic data](docs/dashboard.png)

[Watch the recorded walkthrough](docs/demo.mp4) · [Mobile view](docs/mobile.png) · [Performance](docs/secondary.png) · [Review gate](docs/review.png)

## Run locally

Install Docker with Compose v2 and Python 3.11 or newer. From the repository root run the setup once. It generates distinct secrets in a local ignored file and refuses to overwrite it.

```sh
python scripts/setup.py
docker compose up --build --wait
```

Open [localhost:8170](http://localhost:8170) and enter OPS_KEY from your local .env. The dashboard holds the key in memory until reload. Select a sensitive ticket. Only a reviewer with the separate APPROVAL_KEY can approve it. Then click the mock delivery button. The Performance tab reports observed counts and time to first reply.

Stop with `docker compose down`. The database persists in a project-specific volume. Never commit .env, configured workflows or volumes. The two projects use different ports and volumes. Offline functionality requires previously downloaded images and dependencies.

## Optional n8n intake

1. Run `docker compose --profile automation up -d --wait`. Open [local n8n](http://localhost:8171) and set up the local owner. Do not publish this instance to the internet.
2. Import [intake.json](n8n/intake.json). On **Authenticated intake** create Header Auth with header X-Webhook-Key and value WEBHOOK_KEY. On **Process event** use a different Header Auth with X-Ops-Key and OPS_KEY. Store both in the n8n credential manager.
3. Publish only in your isolated demo. Send the JSON below to POST /webhook/supportops-v1 on the n8n port with X-Webhook-Key. For an API-only run use POST /events on port 8170 with X-Ops-Key. Include Content-Type application/json and a content length. Use a new event_id for each distinct request, preserving it across retries.

```json
{"event_id":"sample-help-01","customer":"AC-1234","channel":"email","message":"My refund has not arrived"}
```

The dashboard calls FastAPI directly. The webhook is an alternate entry point. The n8n HTTP node retries transport exceptions up to three attempts and forwards application status codes, including 409 and 503. Retry a 503 with the original ID. A different payload under the same ID is rejected. Saved execution data is disabled in the export. Keep manual debug sessions synthetic.

## How it works

![Main path and alternate outcomes](docs/visual-architecture/workflow-dark.png)

[Light workflow](docs/visual-architecture/workflow-light.png) · [Architecture](docs/visual-architecture/architecture.png) · [Source map](docs/visual-architecture/SOURCES.md) · [Square portfolio image](docs/visual-architecture/linkedin.png)

- POST /events accepts the email simulator or webhook channel with a synthetic AC-0000 style account code. Free text is used transiently for local classification. The database stores a category summary, a keyed deduplication fingerprint and the cited draft, never the original message. No customer text is sent to a model. The same normalized message for the same demo account within 30 minutes is treated as one request across channels. Replays with the original event ID have no time limit.
- [Knowledge](knowledge.json) is a fictional, versioned policy set. Each draft stores its article, revision and source text. The default classifier is deterministic. A replaceable local model simulator can fail or return an invalid category. The fallback uses local rules. Sensitive categories always override the model. Add MODEL_MODE=mock or MODEL_MODE=offline under api.environment to exercise the simulator or the rule fallback. Add MAIL_MODE=offline there to simulate a delivery outage. Recreate the API container after configuration changes. Unknown questions go to human review.
- GET /board calculates first-response deadlines continuously in UTC. The open dashboard refreshes periodically. There is no external paging service. POST /approve requires X-Approval-Key in addition to the workspace key. POST /send targets a local mock mailbox. Both take event_id, ticket_id and revision. Row locks and a unique mailbox key protect against duplicate sends. Review binds the current draft. Reply delivery closes this demo ticket.

## Verify

Use an isolated PostgreSQL 17 database with a name ending in _test and a role allowed to create tables. The tests truncate their own fixture tables. Export DATABASE_URL, OPS_KEY and APPROVAL_KEY in the test shell. Use independent, randomly generated keys of at least 32 characters. The test process does not read .env automatically.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
node --check web/app.js
docker compose --profile automation config --quiet
```

[Verification evidence](docs/VERIFICATION.md) · [GitHub Actions](https://github.com/JK-OmarAI/blackwall-supportops/actions)

## Deployment boundary

Single workspace, synthetic demonstration. The Compose API uses the isolated database owner to bootstrap the schema. Restrict the runtime role, move migrations to an administrator, add per-user identity and roles, rate limits, TLS, retention, backups and monitoring before handling real data. Local n8n cookies use HTTP on loopback only. Do not expose the sandbox, reuse its keys, or point adapters at customers. Keep the event fingerprint key stable for the lifetime of the test dataset.

The bundled Space Grotesk and JetBrains Mono files include their OFL notices in web/fonts.
