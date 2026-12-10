# Local build verification

Version 0.2.0, verified 2026-11-02T10:49:10.522485+00:00. The app is available at http://localhost:8010 while the local launcher remains running. Use the signup page to create the first account; no demo credentials are seeded.

| Check | Observed result |
|---|---|
| Automated tests | 413 unique passed cases; zero failures or skips across the full suite and additional launcher recovery run |
| Lint | Ruff passed |
| Dependency advisories | No known vulnerabilities in the inspected installed distributions; see output/dependency-audit.json |
| Source secrets | Gitleaks default-rule scan passed with generated/private runtime directories excluded; no fingerprint suppressions |
| Traceability | All 198 checklist items, 23 roadmap sections/appendices and 25 acceptance gates mapped |
| Browsers | Chromium, Firefox and Windows WebKit; 60 workspace/theme/viewport observations |
| Launch | Health, database readiness, signup and API schema returned HTTP 200 |
| Persistence | Clean restart and immediate-stop WAL recovery preserved committed fixture data |
| Package | Wheel built and compared byte-for-byte with all 71 application source/resources |

The source archive includes application code, migrations, deployment configuration, documentation and tests. It excludes private .local keys/database files, .env, environments, caches and generated output. The wheel is an application package; use the repository's migration/configuration instructions for deployment.

## UI readability update - 2026-11-02

The local interface now has a workspace sidebar, an account menu, plain-language setup and workflow guidance, distinct action buttons, larger controls, and expandable advanced details. Audit summaries stack on phones; wide audit tables have named keyboard-scrollable regions. The requested white and purple palette stays light regardless of the system theme. Native HTML controls preserve the existing script-free content security policy and require no new dependency.

The update passed 89 existing security, crawl, readiness, Studio, workspace, integration and operations cases, template compilation and Ruff. Browser checks covered five workspace areas in Chromium, Firefox and Windows WebKit at desktop/mobile sizes in light/dark modes (60 observations), with a final Chromium recheck after shared layout changes. A new browser test passed website setup, keyboard-operated account and optional-field disclosures, native permission validation, and persisted form values in all three engines. That test's local TestClient bridge follows validated HTTP 303 responses; it does not test browser redirect transport. An additional populated-audit fixture covered five screens, desktop light/mobile dark, with default and expanded details (20 checks). Screenshots were visually reviewed and table/card wrapping was corrected.

UI evidence is under `output/browser/`; the populated audit report is `audit-ui-checks.json`. The running localhost:8010 app was checked to serve the updated templates and stylesheet. The full-build and package results above describe the earlier verification run; this update used focused regression and browser checks.

## Remaining acceptance

The coverage register has **165 implemented_local**, **20 human_review**, **11 live_gate** and **2 partial** items. This is implementation traceability, not approval of all criteria. The partial items are AI-009 (domain-approved representative model evaluation examples) and SEC-009 (actual container/image and hosted-pipeline validation). Real account connections, consenting client pilots, domain/security/product/operations sign-offs, screen-reader/native-control/real-device acceptance and production setup remain explicitly tracked. Windows WebKit's initial link-tab limitation is recorded in its browser report.

The source specifications and the item-by-item [coverage register](requirements.json) remain authoritative. Production release validation deliberately rejects missing owner evidence. No real customer message, CMS change, payment, model spend or deployment was made by these fixture tests.

Machine-readable evidence is in ../output/verification.json. The full-suite JUnit report and additional launcher report are listed there with hashes; the unique count deduplicates their shared SMTP regression. Browser screenshots, performance measurements and scan artifacts remain under output/.
