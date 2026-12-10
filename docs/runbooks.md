# Operating runbooks

Version 0.2.0. Local build first; production steps are documented for later execution. No deployment, pilot or external alert drill is implied by this document.

## Setup and normal operation

The simplest local path is `uv sync --locked --extra dev --extra reports --extra render`, then `.venv/Scripts/python.exe scripts/run_local.py`. It persists a restricted database and random local keys under `.local/`, binds HTTP to loopback and starts a separate worker. First signup creates an owner and workspace. No demo account or published credential is created.

For an existing PostgreSQL installation, copy `.env.example` to `.env`, configure a non-superuser role with `NOBYPASSRLS`, create a database owned by that role, run `alembic upgrade head`, then `uvicorn sve.main:app --host 127.0.0.1 --no-access-log` and `python -m sve.cli worker`. Never run the application as PostgreSQL superuser. `/healthz` checks process health; `/readyz` checks database connectivity; the tenant operations endpoint includes queue ages and worker heartbeat. The local launcher holds the embedded database alive; keep it running while using the app.

## Deployment and migration

1. Select region, legal operator, support owner, HTTPS origin, backup destination and permitted subprocessors. Create staging first. Complete the source/access register and release records.
2. Set unique `POSTGRES_PASSWORD`, `SVE_DB_PASSWORD`, `SVE_SECRET_KEY` and `SVE_CONNECTION_KEY` using a secret manager. Set a stable, separate `SVE_LEAD_HASH_KEY` before enabling lead capture. URI-encode a database password used in a URL, or use a URL-safe generated password. Do not reuse local keys.
3. Set `SVE_ENV=prod`, `SVE_COOKIE_SECURE=true`, an HTTPS `SVE_BASE_URL` and exact registered OAuth redirect. Enroll owner/admin MFA before accessing production workspaces. Configure optional provider variables only for approved integrations.
4. Build the pinned dependency lock and container; scan dependencies/image/secrets. `docker compose up --build` starts PostgreSQL, a one-shot migration, web and worker. Compose exposes HTTP on localhost only; use an HTTPS reverse proxy, request-size limits, trusted proxy settings, network egress restrictions and access logs without query strings. Configure secrets via the deployment platform, not committed files.
5. Back up before migration. Migrations run transactionally; the application must not serve against a partially migrated schema. `0002` adds workflow tables and forces tenant RLS. Never regenerate a migration already deployed. Add a new revision for later changes.
6. Run staging smoke journeys with a restricted application role, approved fixture CMS and non-production accounts. Verify account/session, cross-tenant denial, crawl, approval, post-check, pause and restoration. Record a go/no-go decision with owner and evidence.

The container image and hosted rollout need environment-specific validation; this local build does not claim they have been deployed. Browser rendering requires its optional dependency/browser installation and an isolated egress-restricted worker; it is off in the base image.

## Release rollback

Pause execution and stop new queue claims. Keep a pre-release database archive and previous image. Prefer rolling back application code while preserving additive schema. Do not drop workflow tables to undo an application regression. If data restoration is necessary, restore into a new database, verify counts/audit hashes/RLS/keys, then switch the application URL after explicit incident review. Reconcile external writes separately; restoring a database never undoes a CMS change or a sent message.

For a WordPress change, review the stored snapshot and expected state, request rollback as an owner/admin, and inspect its independent verification. Uncertain writes go to human reconciliation; do not replay them blindly. Delete/redirect/robots/global plugin operations without validated adapters remain unsupported.

## Backup and restore

Target objectives for a later production deployment: RPO 24 hours and RTO 4 hours, subject to measured staging acceptance. Use encrypted daily full backups plus provider-managed point-in-time recovery when available. Store keys separately, restrict access and use a 30-day backup retention policy unless the approved customer policy requires otherwise. These are proposed objectives, not a measured production SLA.

Use an authorized backup role (RLS-aware full database backup requires access to all tenants), secure `PGPASSFILE`, `pg_dump --format=custom --file <archive>` and your encrypted storage service. Never print a password or archive to logs. Restore with `pg_restore --exit-on-error --dbname <new_database> <archive>`. Keep application roles non-superuser after restore; verify forced RLS, foreign keys, row counts and `python -m sve.cli verify-audit <tenant_uuid>` for representative tenants. Restore the correct connection encryption key before testing provider connections.

`tests/test_recovery.py` performs a real local dump/restore, verifies tenant-invisible rows without binding, then confirms the stored domain and audit chain after binding. It runs only against the disposable embedded administrator; an external CI database needs its own authorized restore drill. A production drill must additionally measure recovery time, encrypted storage access and all tenant counts. After restoring an old backup, reapply the deletion/suppression ledger before enabling access or outbound processing.

## Provider outage / stuck work

Inspect connection status, last successful sync, quota metadata and job attempts. Expired credentials need reauthorization; revoked scopes must not be bypassed. Read retries are bounded; partial results retain their limitations. Repeated deliveries or CMS writes require idempotency and reconciliation. For a queue with old running leases, inspect worker heartbeat/process logs; leases recover through the queue state machine. Never convert failed work to succeeded to clear the dashboard. Pause the connector/site/workflow while an owner verifies the cause; resume explicitly.

## Incident response and alert routing

Create a tenant incident with severity, impact, owner and timeline. P0 automatically pauses the workspace. P0 = leakage/unauthorized writes/critical corruption; immediately stop affected processing and assign security/engineering leads. P1 = unavailable core workflow or incorrect evidence; assign engineering and notify service owner. P2 = limited degradation; triage with reproducible steps. Proposed response targets: P0 15 minutes, P1 4 business hours, P2 2 business days; activate only with staffed coverage and customer agreement.

Record request/job IDs, versions, timestamps, scope, reproduction, mitigation, retest and follow-up. Avoid secrets and unnecessary personal data. Delivery alerts, notification opt-ins and service digests are configured separately; SMTP is off by default. Deployment operations must test routing to the on-call owner and backup owner with an explicit drill. An incident resolution records evidence but does not automatically lift a pause. Only an authorized person may resume after validation.

## Retention, deletion and key rotation

Daily maintenance expires raw HTML, expired auth records, security events and configured lead data. Owners can export/deactivate/delete a workspace; SQL cascades remove tenant workflow data. Before deletion, cancel an active external subscription in the billing portal and revoke upstream Google/CMS/CRM grants in their account controls: local deletion does not perform these external actions. Preserve the operator's minimal deletion/suppression journal outside recoverable customer datasets so restored backups can be purged. Backups expire rather than being silently rewritten. Explain that timing in the live privacy notice.

Changing the session secret revokes existing cookies/tokens; plan reauthentication. To rotate the connection key, pause sync/writes, back up, decrypt and re-encrypt every credential with a reviewed offline migration, verify representative connections and only then retire the old key. Simply replacing the key makes stored credentials unreadable. Store encryption/session keys separately from backups. This local version does not provide zero-downtime key-ring rotation.

`SVE_LEAD_HASH_KEY` is a stable, separate 32-byte random secret (64 hex characters recommended) for lead deduplication and suppression. Keep it unchanged during session-key rotation. Production capture rejects a missing key or reuse of the session secret. For an older installation, preserve the old session secret as the lead key while rotating the session secret; previously suppressed/deleted PII is not available for arbitrary rehashing. Back up this key separately and retain it for the suppression policy lifetime.
