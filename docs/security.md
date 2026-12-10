# Security and data handling

## Trust boundaries

Browser/API input → authorization and validation → tenant-scoped services → non-superuser PostgreSQL with forced row-level security → bounded job workers → SSRF-safe provider transport. Models produce structured proposals only; they have no filesystem, shell, credential or publishing tools. Source documents and crawled pages are untrusted data.

| Threat | Implemented control | Verification / operational limit |
|---|---|---|
| Tenant leakage | Bound tenant context, RLS on tenant evidence/workflow tables, scoped lookups, least-privilege service methods | PostgreSQL cross-tenant and role tests. Control-plane users/memberships/jobs are application-scoped; database roles are not end-user accounts. |
| SSRF/DNS rebinding | Public-address validation, DNS/IP pinning, port restrictions and redirect revalidation | Public/private/IP/metadata/redirect fixtures; deploy egress firewall as another boundary. |
| XSS / unsafe generated HTML | Escaped Jinja, CSP, content and schema validation, no executable model tools | Stored XSS and publication validation tests. Source HTML is shown as evidence, not trusted UI. |
| CSRF/session theft | CSRF on cookie forms, signed/hashed session tokens, expiry/revocation, login throttle, TOTP replay rejection | Secure cookies/HTTPS required in production; owner/admin MFA required there. |
| Credential theft | Independent connection encryption key, redacted diagnostic/export data, limited credentials | Secret manager, key backup and rotation runbook are deployment responsibilities. Local `.local` permissions are the user's OS boundary. |
| Unauthorized external changes | Default read-only, independent approval, digest-bound scope, allowlist, canary, write caps, pauses | WordPress-only validated mutation contract; unsupported changes refuse execution. |
| Duplicate/uncertain side effects | Unique operation keys, bounded retries, snapshots, reconciliation and human-required states | Do not retry an uncertain external write/send as though it failed safely. |
| Prompt injection / bad inference | Untrusted source boundary, evidence references, schema validation, eval-gated prompts, no tools, abstention | Semantic factuality still requires domain-approved gold data and review. |
| Abuse and cost | Login/lead/request controls, plan limits, page/body/time limits, model reservations and hard budgets | Deployment request-size/rate limits and real load testing remain necessary. |
| Supply chain | `uv.lock`, Ruff security checks, dependency advisory scan, CI scans | Review pinned updates, rerun regressions and scan deployed images. |
| Audit tampering | Append-only database trigger, hash chain, actor/time, tenant access | DBA privileges are outside the app boundary; encrypted immutable off-host log copies require deployment. |
| Support abuse | Owner-issued expiring read-only grant to a support administrator, audit trail | Support cannot grant itself customer access. |

## Data inventory and retention

| Data | Purpose | Default retention / control |
|---|---|---|
| Account/email/password hash/MFA | Authentication and workspace access | Account lifecycle; secrets never exported |
| Public HTML | Reproducible crawl evidence | 30 days, configurable |
| Parsed pages/findings/rules/snapshots | History and verification | Until workspace deletion; customer policy must define longer lifecycle |
| Business facts/content/research | Customer-authorized planning and editorial review | Workspace lifecycle; versions retained |
| Provider metrics/AI observations | Measurement with provenance | Workspace lifecycle and provider-approved terms |
| Encrypted provider credentials | Authorized account access | Revocation/disconnection and workspace deletion |
| Lead records/consent | Requested audit and approved follow-up | Policy-controlled 7–730 days; default 90, suppression applies |
| Login/security events | Abuse investigation | 180 days |
| Audit records | Attribution and change integrity | Workspace lifecycle; deletion removes tenant chain |
| Database backups | Disaster recovery | Proposed 30 days; deployment must configure and prove expiry |

This is an engineering inventory, not a finalized legal privacy notice. Before live collection, the operator must complete controller/contact, purposes, lawful bases, user rights, residency, subprocessors, cross-border terms, retention and complaint contact for its actual jurisdictions. No jurisdiction-specific compliance certification is claimed.

## Provider/subprocessor register

Local mode stores database/files on this machine. No hosted region has been selected. Optional Google APIs, WordPress/CRM endpoints, SMTP service, Stripe, OpenAI and local Ollama are enabled only by explicit configuration. For each enabled provider record legal entity, purpose, data categories, region, retention/training settings, contractual terms, consent, review date and owner. Model training/retention must be verified for the selected account rather than assumed from a generic provider name. Tenant model opt-outs are enforced.

Security patches: triage critical findings immediately, pause affected writes if needed, update the lock, run all relevant tests and record a reviewed release. Do not hide a vulnerability by suppressing its advisory without an explicit, time-limited risk decision.

Local verification on 2 November 2026 includes `pip-audit` advisory scanning and Gitleaks 8.30.1 source scanning. The [official Windows release](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1) archive matched SHA-256 `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e` before execution. Gitleaks uses default rules plus `.gitleaks.toml` to exclude generated environments, build/test output and private local configuration. Redaction tests construct deliberately invalid PEM markers around literal `private material`; no real keys or fingerprint suppressions are present. Redacted results are saved in `output/secrets-scan.json`. No Git history exists in this workspace, so this is a source-directory scan. CI additionally runs Trivy image and repository scans; Docker/image scanning has not run on this local machine.
