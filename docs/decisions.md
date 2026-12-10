# Decisions and change history

## 0.2.0 local build — 2026-11-02

Scope direction: complete and verify locally first; live setup later, per the user's instruction. No account connection, customer write, outbound message, purchase or live release was performed as part of verification.

| Decision | Rationale / evidence | Owner and status |
|---|---|---|
| Extend existing Python/PostgreSQL app | Preserve working crawler/auth/RLS; add scoped modules and frozen additive migration | Engineering implementation; review pending |
| One proven WordPress write contract first | Roadmap launch gate asks for one CMS end-to-end; unsupported infrastructure/provider mutations stay disabled | Engineering implemented and fixture-tested; live staging gate pending |
| Evidence imports for AI answer visibility | Product surfaces have distinct access/terms; authorized exact observations can be measured without implying unsupported API coverage | Integration implementation; permitted live method review pending |
| Models have no external tools | Permissions, validation, spending and publication are enforced in code outside prompts | Engineering implementation; domain/provider eval pending |
| Independent approval bound to current content/scope | Prevent approval reuse after payload/policy/source/remote changes; retain recoverable snapshots | Execution regression fixtures |
| No automatic success when data is missing | Failures/absence remain explicit across crawl resolution, metrics, models and delivery | Core and provider regression fixtures |
| Local operational proof before production claims | PostgreSQL isolation, restore and browser/concurrency tests are reproducible; human/staging gates remain explicit | QA artifacts plus coverage ledger |

Changes include knowledge/research/editorial/schema/location modules; provider/OAuth/measurement/reporting modules; approval/WordPress/schema recovery; consent leads/CRM/outreach controls; subscription metering/reconciliation; managed delivery/progress/notifications; optional rendered comparisons; incident/support/acceptance records; packaging, CI and runbooks.

Corrected existing edge cases: evidence disappearance on a failed or robots-blocked crawl no longer resolves findings; MFA re-enrollment cannot disable an enabled factor; schedule edits cancel superseded queued jobs; duplicate membership is checked before seat quota; audit verification does not accidentally flush attempted tampering; tenant quota decisions are serialized.

All production acceptance fields remain unsigned until their real owners review evidence. Source/prompt/rule changes must retain version, rationale, responsible actor and effective time in their registries/audit history. Future changes append here and update relevant requirement evidence; do not rewrite past acceptance records to imply prior approval.
