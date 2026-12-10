# Artificia Search Visibility Engine

A multi-tenant SEO/AEO workspace for evidence-backed audits, planning, content, measurement and governed delivery. Live accounts, staging pilots, domain approvals and production sign-off are separate from this local build. Each specification criterion is tracked in [the coverage register](docs/requirements.json).

## Run locally

Python 3.11+ and `uv` are required. From this directory:

```powershell
uv sync --locked --extra dev --extra reports --extra render
.venv/Scripts/python.exe scripts/run_local.py
```

Open **http://localhost:8000**, choose **Sign up**, create a workspace and add an authorized website. The launcher starts local PostgreSQL, applies migrations and starts the app and worker. Data survives restarts in `.local/`; Ctrl+C stops services. Keep `.local/keys.json` private. The launcher disables outgoing email, billing and model spending. It is for local development, not internet exposure.

If port 8000 is already in use, run `.venv/Scripts/python.exe scripts/run_local.py --port 8010` and open **http://localhost:8010**. Password-reset delivery is disabled in this isolated launcher; reset tokens are never exposed in logs. The normal deployment path in the runbook supports configured SMTP.

Optional JavaScript comparison requires Chromium:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browsers"
.venv/Scripts/python.exe -m playwright install chromium
$env:SVE_RENDER_ENABLED="true"
.venv/Scripts/python.exe scripts/run_local.py
```

Select rendering under **Delivery → Progress → Website crawl settings**. Raw HTML remains audit evidence; rendered comparison records changed metadata, text, links and schema. Third-party resources, non-GET requests, WebSockets and unsafe destinations are blocked. This is a bounded comparison, not a full device test.

## Workspaces

| Area | Workflow |
|---|---|
| Portfolio | Onboarding, ownership verification, scheduling, crawls, findings, history, filters, exports |
| Studio | Approved facts, keyword/intent research, content revisions/review, schema, locations, authority, model policies/evaluations |
| Measurements | Connections, metrics, baselines, AI benchmark evidence, citation review, alerts, PDF/CSV reports and schedules |
| Delivery | Proposals, preview/approval/canary, WordPress verification/rollback, leads, tasks/notes, progress, usage and operations |
| Settings/account | Roles, pause controls, MFA, sessions, export and deletion, language (en/es/fr/ar, RTL), browser alerts |
| All features | API keys, billing (invoices, refund requests, partner codes), social timeline embed, file tools, analytics health/backfill, public directory, free-audit lead page |
| Public | `/tools`, `/pricing`, `/directory`, `/free-audit/<workspace>`, shared reports |

Navigation is organised around decisions: the masthead switches websites; Overview lists what needs attention and fixes waiting for verification; Audits pairs a searchable findings list with an evidence panel and a "Verify fix" re-audit; AI visibility shows the trend by collection round, the cited-domain ledger and the source answers behind each citation.

Catalog coverage: [docs/service-catalog-coverage.md](docs/service-catalog-coverage.md), generated from `docs/catalog-coverage.json` by `scripts/build_catalog_coverage.py` and validated by `scripts/check_requirements.py`.

Optional settings for features that wait for external setup: `SVE_VAPID_PRIVATE_KEY` (browser push, PEM P-256), `SVE_VAPID_SUBJECT`, `SVE_TESSERACT_PATH` (OCR), `SVE_BILLING_REFUNDS_ENABLED` (submit approved refunds to Stripe; off by default).

Read adapters cover Search Console, GA4, Google Business Profile, PageSpeed and WordPress. The write adapter supports WordPress posts/pages and validated page JSON-LD. AI visibility accepts authorized evidence; it does not scrape consumer answer interfaces. Research from the `ai-citation-*` Claude skills in `.claude/skills/` loads with `python -m sve.cli import-research research_data.json --email <you>` (see `--help`). Other CMS/configuration write actions stay disabled until their adapter and rollback contract are validated. Missing external data remains missing.

## Verify

```powershell
.venv/Scripts/ruff.exe check sve tests migrations scripts
.venv/Scripts/python.exe -m pytest --junitxml=output/test-results.xml
.venv/Scripts/python.exe scripts/check_requirements.py
.venv/Scripts/pip-audit.exe --local --skip-editable
```

For the full local browser matrix, first install the test engines into the workspace:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/browsers"
.venv/Scripts/python.exe -m playwright install chromium firefox webkit
```

Tests use disposable real PostgreSQL with a non-superuser role and forced row-level security. Provider traffic is mocked; tests do not send messages, charge cards or modify real sites. Browser tests use installed Chromium, Firefox and WebKit and save screenshots under `output/`. A restore drill dumps/restores a disposable database and verifies tenant isolation and audit integrity.

## Engineering and acceptance

- [Local verification and remaining acceptance](docs/verification.md)
- [Runbooks](docs/runbooks.md): setup, deployment, rollback, recovery and incidents
- [Security and data handling](docs/security.md)
- [Requirements and release process](docs/coverage.md)
- [Architecture and API contracts](docs/architecture.md)
- [Intelligence and model controls](docs/intelligence.md)
- [Integrations and measurement](docs/integrations.md)
- [Publishing, leads and commercial workflows](docs/execution.md)
- [Domain input and handover](docs/domain-input.md)
- [Decisions and changes](docs/decisions.md)

API contracts: `/api/docs` and `/api/openapi.json`. Docker Compose provides a deployment path; it has not been deployed to a live environment for this local build.
