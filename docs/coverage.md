# Source-to-implementation coverage

This register accounts for both supplied specifications. Local implementation, automated test evidence, human acceptance and live deployment are separate states. A passing traceability check means the inventory is complete and its references resolve; it does not mean every feature is semantically correct, every real integration has been exercised, or production is approved.

## Preserved source inventory

| Source | Inventory | Integrity and traceability |
|---|---|---|
| `Artificia_AEO_SEO_GEO_Implementation_QA_Checklist.pdf` | Exactly 198 IDs across 20 groups, retained in `requirements.json` | Original title, acceptance text, priority, gate, owner and page remain intact. The PDF and original extracted fields have SHA-256 checks. |
| `Artificia_AEO_SEO_GEO_Automation_System_Architecture_and_Roadmap.pdf` | All 17 numbered sections and Appendices A–F in `release-gates.json` | Each section retains its source text, original PDF page links, text hash, related checklist IDs, implementation and tests. Front matter and definitions are also retained. |
| Roadmap acceptance table | AT-01 through AT-15 in `release-gates.json` | Exact scenario/pass-condition text is linked to checklist requirements and regression tests. |
| Checklist production release table | REL-01 through REL-10 in `release-gates.json` | Exact pass conditions remain pending named release evidence. No local test silently marks a gate accepted. |

The original PDFs remain authoritative if text extraction loses typographic characters. The roadmap's target dates, candidate technologies, model names, reference products and example payload are preserved source context. They are not claims that the project has deployed those vendors, completed a pilot, held a meeting or produced those example business results.

## Manifests and statuses

The central register merges four owned manifests:

- `core-coverage.json`: governance, platform, crawler/SEO, core AEO, security, QA, operations and documentation.
- `intelligence-coverage.json`: knowledge/research/content, schema preparation, local records and AI execution controls.
- `integrations-coverage.json`: permitted provider adapters, source measurements, visibility observations and reports.
- `execution-coverage.json`: execution/rollback, lead controls, commercial lifecycle and managed delivery.

Each requirement is its own local work-item identifier. References point to real files and, where relevant, Python functions/classes/constants and actual pytest test functions. No external issue/PR number, review or production sign-off is invented. `release_stage` labels the intended MVP/Phase 2/later product boundary; it is not an approval or a statement that a later feature is enabled.

| Status | Meaning |
|---|---|
| `implemented_local` | The supported local code path exists and has named verification coverage. Its remaining account, domain or deployment acceptance is stated explicitly. |
| `partial` | A meaningful portion is implemented, with a stated functional, coverage or semantic limit. This is not a declaration that the complete source criterion is met. |
| `human_review` | An actual named domain, product, legal, security or operational decision is required. Documents/templates and review gates are present; the human action has not been fabricated. |
| `live_gate` | Real account, staging, deployment, restore, alert-routing or pilot evidence is required before the corresponding release capability can be accepted. |

There are no `unverified` or unmapped rows after a successful refresh. Partial and external/human requirements remain visible in the register and must be considered when choosing a release scope.

## Run the checker

The checker uses the Python standard library; it does not require a database, provider credential, PDF parser or network access.

```powershell
.venv/Scripts/python.exe scripts/check_requirements.py --refresh --output output/traceability.json
.venv/Scripts/python.exe scripts/check_requirements.py
```

`--refresh` validates the four manifests and source inventories before updating `docs/requirements.json` and the matching packaged resource `sve/data/requirements.json`. It preserves original source fields and adds the current mappings, phase labels and manifest hashes. Default mode rejects stale registry mappings or package copies, duplicate or missing IDs, unknown statuses, missing files, nonexistent Python symbols, invalid test-function references, altered source hashes and incomplete roadmap/appendix/AT/REL inventories.

Changes to the original source criteria must be an explicit, reviewed re-extraction from the supplied PDF. Editing an acceptance sentence or owner in the central register is detected by the preserved source-fields digest. Changing a manifest requires a refresh. Changing referenced implementation/tests/documents changes the emitted `traceability_digest`, invalidating previous release evidence bound to a different build.

The checker does not run tests. Execute the actual suite separately, for example:

```powershell
.venv/Scripts/python.exe -m pytest -p no:cacheprovider --junitxml=output/test-results.xml
.venv/Scripts/python.exe -m ruff check sve tests migrations scripts
```

`output/test-results.xml` records executed results. The PostgreSQL harness applies migrations using a non-superuser role and checks forced RLS. Real browser tests require the render extra and installed Chromium, Firefox and WebKit binaries. `output/browser/checks.json`, `checks-firefox.json`, `checks-webkit.json`, contrast reports and screenshots record 60 workspace/theme/viewport observations. Checks cover labels, authored text/placeholders/control/focus contrast, responsive layout and keyboard focus. Chromium and Firefox exercise sequential forward/reverse Tab; the Windows WebKit build's initial link-tab limitation is recorded separately, with programmatic skip-link and first-field focus checks. Native control internals, screen readers and real devices still need manual acceptance; this is not WCAG certification. `output/performance.json` records the stated local fixture workload and p50/p95 request timings, with explicit exclusions for live-network and production capacity claims.

The joined local journey in `tests/test_end_to_end.py` exercises signup, site authorization/ownership, crawl, a finding and recommendation, independent change approval, a fixture-backed WordPress write, public verification, automatic recrawl and dashboard resolution. `tests/fixtures/vertical_sites.py` adds local-business, ecommerce and 501-page technical fixtures with exact expected findings. These are reproducible engineering examples, not consenting-client pilot evidence or domain-approved model evaluation datasets.

## Production acceptance is a separate command

```powershell
.venv/Scripts/python.exe scripts/check_requirements.py --release --approvals docs/release-approvals.json
```

This command intentionally fails until genuine owner evidence is supplied. The build does not create `release-approvals.json`. Before supplying it, the release owner must review the actual scope, defects, vulnerability findings, provider permissions, domain datasets, staging verification, recovery and consenting pilot evidence. The source's final sign-off and REL pass conditions remain the governing criteria.

The approval file must contain:

- An explicit `decision: approved`, release version, and scope of `read_only_audit`, `approval_gated_execution` or `limited_autonomous_execution`.
- The current `traceability_digest` reported by the local checker and an explicit empty `open_critical_findings` list only after the relevant reviews actually support it.
- Six named reviewer records: product, engineering, domain, QA, security and operations. Each needs `name`, `role`, `decision: approved` and a timezone-aware `approved_at` date.
- One uniquely identified approval for every checklist requirement, roadmap section/appendix and AT/REL gate: 198 + 23 + 25 records. Each needs `id`, `owner`, `owner_role`, `decision: approved`, `approved_at`, a meaningful `rationale`, and nonempty `evidence`.
- Each evidence entry supplies a repository-relative `path` to the real review artifact and its current `sha256`. Approvals cannot refer to a missing file or silently changed evidence.
- A `test_results` object containing the path and SHA-256 of actual JUnit evidence. Empty, wholly skipped, failed or error-containing test results block release even if a record says approved.

A single pending record can be prepared using this structure, but it must not be relabelled approved without the responsible person's decision:

```json
{
  "id": "REL-10",
  "owner": "",
  "owner_role": "product",
  "decision": "pending",
  "approved_at": null,
  "rationale": "Await actual evidence from 3–5 consenting pilot websites.",
  "evidence": []
}
```

The checker verifies structure, references, hashes and machine-readable test failures. It cannot authenticate a person's identity or decide whether a document proves semantic correctness. Owner identity, evidence authenticity, applicable deferrals and deployment authority require independent review and access control. The current gate deliberately requires explicit item approval; it does not automatically approve a deferral because a source item is difficult, a UI exists or a test passes.

## Boundaries that remain visible

The register distinguishes local engineering evidence from business/domain facts, empirical model calibration, real provider quotas/terms/pricing, complete accessibility/device coverage, production secret management/backup encryption, external alert delivery, staffed SLAs and customer pilots. Those inputs belong to named people or configured environments. Finite adapter/vocabulary subsets and deterministic-versus-semantic checks are documented per item.

For actual operating details, use [architecture](architecture.md), [decisions](decisions.md), [domain input pack](domain-input.md), [security](security.md), [runbooks](runbooks.md), [intelligence](intelligence.md), [integrations](integrations.md) and [execution](execution.md). The operations UI also records tenant-scoped acceptance decisions with reviewer role and evidence; such records remain distinct from this repository's release evidence and never arise automatically from a coverage count.

## Crawler access comparison (AEO-010)

The site page links to an explicit, read-only User-Agent comparison. It requires verified ownership, authorization and the site-management role. Opening the result page does not fetch the website. Running it requests only root robots.txt and the homepage, with at most five GETs, bounded bodies and request timeouts, a one-minute site cooldown, shared host admission and per-request spacing. Redirects and linked resources are not followed. Robots denial for either the application token or a selected bot prevents that homepage request; unavailable, redirected or truncated robots evidence fails closed. Unsupported long or invalid crawl delays are reported rather than shortened.

The small allowlist contains Googlebot, OAI-SearchBot and GPTBot, based on [Google's common crawler documentation](https://developers.google.com/crawling/docs/crawlers-fetchers/google-common-crawlers) and [OpenAI's crawler documentation](https://developers.openai.com/api/docs/bots), checked on 2 November 2026. Each diagnostic User-Agent includes `ArtificiaProbe/1.0`; the exact transmitted value is retained. Control-only tokens such as Google-Extended are not simulated as independent HTTP crawlers.

Results retain timestamped HTTP status, noindex/canonical evidence, response hashes and differences from the application baseline in the append-only tenant audit trail. These are simulations from the application's network, not requests from verified provider crawler IPs. CDN, geography, TLS fingerprint and IP rules can produce different real-provider behavior. Access is separate from indexing, inclusion, citation and training use; the diagnostic changes no website or robots policy.
