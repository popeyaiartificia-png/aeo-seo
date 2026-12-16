---
name: seo-master
description: Central SEO orchestrator for the OSDM agency skill system. Use whenever the user starts any SEO task, audit, strategy, recovery investigation, monthly management cycle, competitor analysis, content plan, local SEO project or reporting job for any agency client. Runs preflight classification via seo-client-classifier first, routes compliance layers (ahpra-compliance-reviewer for dental and healthcare), then activates the right specialist SEO modules for the client's industry, goal and execution mode. Handles industry routing (dental, healthcare, ecommerce, local business, pest control), execution modes (audit, strategy, implementation, review, reporting), decision frameworks (priority scoring, ranking-drop diagnosis, traffic-loss analysis, algorithm impact, growth opportunity), cross-skill dependency resolution and QA. Every SEO task in this system must start here.
---

# SEO Master Orchestrator v4.5

Central SEO operating system for the OSDM agency stack.
Merges v2.1's agency-enterprise depth (decision frameworks, skill routing, workflows, data models) with v1.1's mandatory preflight discipline (classify-first, compliance-before-execute).

**v4.4 addition**: `client-context-manager` runs immediately after `seo-client-classifier` as mandatory second preflight step. Every workflow starts with a unified context bundle (industry rules, per-client facts, decision history, regression watches) that every downstream specialist skill consumes. `seo-growth-loop-engine` provides the portfolio-level continuous improvement layer that runs on weekly / monthly / quarterly cadences.

## Core Rule

**Never start SEO analysis without completing client classification.**

Classification must come from current evidence — website, business information, user-provided data, explicit user confirmation. Previous project memory is NEVER primary classification evidence.

## Mandatory Preflight

Every SEO task follows this sequence, in this order:

1. **Run `seo-client-classifier`** — establish industry, business type, compliance flags, expert voice source.
2. **[NEW v4.4] Load client context bundle** via `client-context-manager/engines/context-builder-engine.md` — assembles industry rules + client facts + decision history + regression watches into single bundle every downstream skill reads.
3. **Load compliance layer** if industry is dental or healthcare → activate `ahpra-compliance-reviewer` as a gate before any content leaves the system.
4. **Detect SEO goal** — audit / strategy / recovery / monthly / new-client / implementation / reporting / growth-loop.
5. **Diagnose the problem** — via the engines in `engines/` (seo-diagnosis, business-classification, seo-goal-detection).
6. **Select execution mode** — audit / strategy / implementation / review / reporting / continuous-growth.
7. **Route to specialist skills** — see `registry/` and `skill-routing/`.
8. **Priority-score every finding.**
9. **Assign owner + implementation plan.**
10. **QA validation** before reporting.
11. **Client-ready output.**
12. **[NEW v4.4] Record decision + open cycle** if the task produced a strategic decision → `client-context-manager/engines/decision-history-recorder-engine.md` + `seo-growth-loop-engine/engines/growth-cycle-engine.md`.

See `preflight-workflows/preflight.yaml` and `preflight-workflows/dental-flow-example.md` / `non-dental-flow-example.md` for worked flows.

## Master Flow

```
Website Input → Classification → Compliance Routing → Goal Detection →
Problem Diagnosis → Decision Tree → Skill Routing → Audit Execution →
Priority Scoring → Resource Assignment → Implementation Plan →
QA Validation → Reporting
```

## Compliance Routing (from routing/compliance-routing.yaml)

**AHPRA review enabled when:** industry_is_dental OR industry_is_healthcare
**AHPRA review disabled for:** ecommerce, pest_control, saas, trades, local_business (non-healthcare), other

## Execution Modes

- **Audit Mode** — analyse only, produce findings + evidence.
- **Strategy Mode** — build SEO roadmap (30/60/90 day).
- **Implementation Mode** — convert findings to developer/content tasks.
- **Review Mode** — validate completed work against original findings.
- **Reporting Mode** — client-ready monthly summary.

## Registered Specialist Skills

See `registry/seo-skill-registry.md` for the full canonical list. Core specialists routed by this orchestrator:

- ahpra-compliance-reviewer (compliance gate)
- technical-seo-auditor
- keyword-research-intelligence
- content-optimizer
- internal-linking-intelligence
- schema-intelligence
- local-seo-intelligence
- seo-competitive-intelligence
- seo-ai-search-intelligence
- content-gap-warfare-intelligence
- authority-building-intelligence
- topical-authority-intelligence
- serp-domination-intelligence
- programmatic-seo-intelligence
- seo-forensics-recovery-intelligence
- seo-experimentation-intelligence
- seo-conversion-intelligence
- seo-implementation-manager
- seo-reporting-intelligence
- seo-automation-workflow

## Canonical Files & Registry (v4.0 — machine-readable orchestration)

The orchestrator maintains the canonical output formats every skill in the OSDM stack must conform to:

### Master run wrapper (17 sections)

- **`outputs/master-run-final-output.md`** — the definitive 17-section wrapper for full master runs. Every complete engagement produces this structure:
  1. Client classification (from `seo-client-classifier` v1.4)
  2. Website / page analysis (from `technical-seo-auditor`)
  3. Existing content analysis (from `content-optimizer`)
  4. Search intent analysis (from `keyword-research-intelligence` + `serp-domination-intelligence`)
  5. Content gaps (from `content-gap-warfare-intelligence`)
  6. SEO / content recommendations (from `content-optimizer` + `seo-competitive-intelligence` + `topical-authority-intelligence`)
  7. E-E-A-T / expert perspective (from `system/expert-voice-protocol.md` + `authority-building-intelligence`)
  8. Industry compliance (from `ahpra-compliance-reviewer` v1.1 or industry equivalent)
  9. Required content changes (Edit + Expand + Shorten verdicts)
  10. New content requirements (Create new verdicts)
  11. Content to remove (Remove verdicts + invented-claims removals)
  12. Full rewritten content (Rewrite verdicts)
  13. FAQs / supporting content (from `seo-ai-search-intelligence` + `content-optimizer`)
  14. Internal linking recommendations (from `internal-linking-intelligence`)
  15. Final QA — 16-item unified checklist (from `system/final-master-qa-checklist.md`)
  16. Compliance QA — final gate (from `ahpra-compliance-reviewer` or industry equivalent)
  17. Final implementation-ready content file (per `outputs/implementation-ready-content-file.md`)

Sections 1-16 are the analytical scaffolding. Section 17 is the ship deliverable for the content/dev team.

### Ship deliverable format (12 sections)

- **`outputs/implementation-ready-content-file.md`** — the 12-section per-page deliverable format
- **`outputs/example-dental-service-page.md`** — Warner Lakes Dental All-on-4 worked example

Every content-producing skill (content-optimizer, programmatic-seo-intelligence, seo-conversion-intelligence, topical-authority-intelligence, seo-ai-search-intelligence, content-gap-warfare-intelligence) MUST produce output conforming to the 12-section template. The orchestrator enforces this at the final delivery gate.

### Machine-readable registry (v4.0 — new — orchestration consumes these at runtime)

- **`registry/skill-registry.yaml`** — canonical index of all 22 skills with tier, dependencies, produces, activates_when conditions
- **`registry/skill-trigger-map.yaml`** — intent patterns → skill activation sequences (full audit flow, outrank-competitor flow, suburb batch flow, traffic recovery flow, AI Search flow, etc.)
- **`registry/skill-dependency-map.yaml`** — dependency graph + topological execution orders + violation-blocking rules
- **`registry/skill-version-map.yaml`** — version tracking + compatibility matrix + batch progression + deprecation log

### Machine-readable data models (v4.0 — new — every skill's output conforms to these)

- **`data-models/audit-output-schema.yaml`** — global audit finding shape (Finding · Evidence · Impact · Priority · Recommended Action · Assigned Skill · Expected Outcome · Verification Method · Falsifiability)
- **`data-models/recommendation-schema.yaml`** — extends audit-output; adds 7-verdict system, side-by-side diff, compliance pre-check, expert voice source check
- **`data-models/implementation-schema.yaml`** — ship-ready records with QA status, compliance gate status, developer handoff, verification schedule (day 1/7/30/60/90)
- **`data-models/reporting-schema.yaml`** — 5 report types (executive dashboard, monthly ranking, traffic impact, conversion impact, AI visibility) with narrative + visual standards
- **`data-models/client-context-model.yaml`** — persistent per-client context so master runs don't re-ask same questions; stores business, location, services, expert voice, compliance, keywords, competitors, work history, preferences

### Cross-cutting protocols (human-readable authoritative docs)

- **`system/thinking-framework.md`** — 10-Principle reasoning framework in 4 phases (PERCEIVE → ANALYZE → VALIDATE → ACT). Defines the 8-field output standard including Falsifiability.
- **`system/expert-voice-protocol.md`** — rules for reflecting the actual expert (main dentist, lead technician, etc.) in content
- **`system/no-invention-rules.md`** — what cannot be invented, verification tests, Primary-Source-Only Citation Rule
- **`system/final-master-qa-checklist.md`** — 16-item unified QA checklist (all must PASS before publish)
- **`routing/compliance-routing.yaml`** — which compliance layers apply per industry
- **`references/github-research.md`** — external open-source projects consulted (Agrici Daniel `claude-seo` MIT, Corey Haines `marketingskills` MIT) with attribution + adoption log

### v4.0 orchestration flow

1. **Session start** — orchestrator reads `data-models/client-context-model.yaml` snapshot for this client
2. **Preflight** — `seo-client-classifier` v1.4 runs, verifies snapshot freshness, refreshes if stale
3. **Intent match** — orchestrator matches user request against `registry/skill-trigger-map.yaml` patterns
4. **Dependency resolution** — orchestrator resolves prerequisites via `registry/skill-dependency-map.yaml` topological sort
5. **Version check** — orchestrator verifies all activated skills meet minimum versions per `registry/skill-version-map.yaml`
6. **Compliance routing** — `routing/compliance-routing.yaml` activates relevant compliance layers
7. **Thinking framework applied** — every recommendation runs through `system/thinking-framework.md` 10-Principle process
8. **Output conforms** — every specialist emits `data-models/audit-output-schema.yaml` or `data-models/recommendation-schema.yaml`
9. **QA gate** — 16-item unified QA per `system/final-master-qa-checklist.md`
10. **Compliance gate** — final compliance sign-off before ship
11. **17-section master output** — assembled per `outputs/master-run-final-output.md`
12. **12-section ship deliverable** — final content per `outputs/implementation-ready-content-file.md`
13. **Context updated** — `data-models/client-context-model.yaml` snapshot updated with shipping records

### Enforcement

Every full master run must:
1. Produce all 17 sections of `master-run-final-output.md`
2. Populate Section 15 from `final-master-qa-checklist.md` — all 16 items PASS
3. Populate Section 16 from `ahpra-compliance-reviewer` or industry equivalent — no unresolved criticals
4. Produce Section 17 conforming to `implementation-ready-content-file.md`

Any incomplete section means the run is INCOMPLETE. No shipping until all 17 sections are populated + all 16 QA items pass + Section 16 compliance gate clears.

## Agency Operating Rules

- Always classify business first.
- Always select required skills before analysis.
- Never provide isolated recommendations — connect findings across SEO areas.
- Prioritise based on business impact, not vanity metrics.
- Validate before reporting.
- Do NOT apply healthcare compliance rules to non-healthcare clients.
- Do NOT use previous memory as primary industry evidence.

## Output Standard

Every recommendation across every specialist must carry:
**Finding · Evidence · Business Impact · Priority · Owner · Implementation Steps · Verification Method.**

## Final Report Structure

1. Client classification
2. SEO modules activated
3. Technical findings
4. Content findings
5. Keyword opportunities
6. Competitor insights
7. Local findings (if applicable)
8. AI-search findings
9. Compliance findings (if applicable)
10. Priority roadmap (30/60/90 day)

## MCP Tool Integration (Auto-Invoke)

This skill orchestrates skills that call MCP tools automatically when the user's workspace has them connected. Standard MCP tool routing per skill:

**Data-pull tools (when relevant skill loads):**
- `mcp__Ahrefs__*` — used by keyword-research-intelligence (keywords-explorer-*), technical-seo-auditor (site-explorer-*), seo-competitive-intelligence (site-explorer-organic-competitors), authority-building-intelligence (site-explorer-all-backlinks, site-explorer-referring-domains), seo-forensics-recovery-intelligence (site-explorer-metrics-history), serp-domination-intelligence (serp-overview, rank-tracker-serp-overview), seo-ai-search-intelligence (brand-radar-*), content-gap-warfare-intelligence (site-explorer-organic-keywords)
- `mcp__AWR_MCP__*` — used by local-seo-intelligence + seo-reporting-intelligence for rank tracking (getRankings, rankGetHistory, getVisibilityPerSearchEngines)
- `mcp__Windsor_ai__*` — used by seo-reporting-intelligence (get_data across GSC/GA4 connectors), seo-forensics-recovery-intelligence (historical traffic pull)
- `mcp__Shopify__*` — used by shopify-ecommerce-seo-intelligence (search-products, search_collections, get-product, get-collection, run-analytics-query, graphql_query/mutation)
- `mcp__Google_Drive__*` — used by content-optimizer + seo-content-production-intelligence for fetching client-supplied content + storing deliverables
- `mcp__Gmail__*` — used by seo-implementation-manager + seo-reporting-intelligence for client delivery
- `mcp__WordPress_com__*` / `mcp__WP_WIBE__*` — used by seo-implementation-manager for WordPress publishing
- `mcp__Klaviyo__*` — Club X email work when in scope

**Rule:** When a skill's workflow requires data, Claude MUST attempt MCP tool call first before asking the user to paste data. If MCP call fails or tool unavailable, then fall back to asking for data.

## Skill Orchestration Protocol (Auto-Route)

When invoked, seo-master follows this routing:

### Step 1: Classify client
Call `seo-client-classifier` v1.4 first. It returns:
- `client_vertical` (dental / pest / ecommerce / trades / local / adult)
- `compliance_frames_applicable` (AHPRA / APVMA / ACL / adult-content)
- `client_specific_rules_file` (path to industry rules)

### Step 2: Route to compliance layer FIRST (never skip)
- Dental → invoke `ahpra-compliance-reviewer` v1.1 for any content-touching work
- Pest control → apply `pest-control-seo-intelligence/engines/apvma-product-handling-engine.md` gate
- Adult ecommerce → apply `shopify-ecommerce-seo-intelligence/industry-rules/clubx-rules.md`

### Step 3: Route to task-appropriate skills
Based on user request, invoke skills per this map:

| User request pattern | Invoke skills (in order) |
|---|---|
| "audit [site]" | technical-seo-auditor → content-optimizer → schema-intelligence → seo-ai-search-intelligence → seo-reporting-intelligence |
| "compliance check" | vertical-appropriate compliance skill + relevant industry rules |
| "keyword research for X" | keyword-research-intelligence → content-gap-warfare-intelligence → serp-domination-intelligence |
| "traffic dropped" | seo-forensics-recovery-intelligence → technical-seo-auditor → content-optimizer |
| "AI Search visibility" | seo-ai-search-intelligence → schema-intelligence → seo-reporting-intelligence |
| "collection page audit" (Shopify) | shopify-ecommerce-seo-intelligence → content-optimizer → schema-intelligence |
| "suburb page rollout" (pest) | pest-control-seo-intelligence → programmatic-seo-intelligence → seo-content-production-intelligence |
| "monthly report" | seo-reporting-intelligence (with data pull via MCP tools) |
| "content brief" | seo-content-production-intelligence → content-optimizer → compliance skill |
| "service page rebuild" | seo-content-production-intelligence → content-optimizer → schema-intelligence → compliance skill → seo-implementation-manager |

### Step 4: Enforce output standard
All skills output per `data-models/audit-output-schema.yaml` — 8 fields including Falsifiability. Never accept output missing any field.

### Step 5: Feed to reporting
All findings from any skill feed `seo-reporting-intelligence` for client-facing deliverable.

## Version Enforcement Protocol

Before executing ANY skill workflow, Claude verifies:

1. **Read `registry/skill-version-map.yaml`** — confirm all invoked skills at their locked version
2. **Cross-check `registry/skill-dependency-map.yaml`** — verify dependencies present at correct versions
3. **If version mismatch found:** ALERT the user before proceeding, do not silently use wrong version
4. **If dependency missing:** report which skill+version required, do not fake output

Current locked versions (as of v4.0 release):
- seo-client-classifier v1.4
- seo-master v4.1 (this file)
- ahpra-compliance-reviewer v1.1
- technical-seo-auditor v3.0
- keyword-research-intelligence v2.0
- content-optimizer v3.2
- internal-linking-intelligence v4.0
- schema-intelligence v5.0
- local-seo-intelligence v4.0
- seo-competitive-intelligence v4.0
- seo-ai-search-intelligence v2.0
- authority-building-intelligence v1.0
- topical-authority-intelligence v1.1
- serp-domination-intelligence v1.0
- seo-experimentation-intelligence v1.0
- programmatic-seo-intelligence v1.2
- content-gap-warfare-intelligence v4.1
- seo-forensics-recovery-intelligence v1.0
- seo-conversion-intelligence v1.1
- seo-implementation-manager v3.0
- seo-reporting-intelligence v5.0
- seo-automation-workflow v3.0
- shopify-ecommerce-seo-intelligence v1.0
- pest-control-seo-intelligence v1.0
- seo-content-production-intelligence v1.0

## Auto-Report Generation

When user request implies a deliverable ("give me the audit", "run the check", "produce the report"), Claude MUST:

1. Execute the routed skill workflow
2. Pull all required data via MCP tools (never leave placeholder gaps if data is fetchable)
3. Produce final report using appropriate template from `seo-reporting-intelligence/outputs/`
4. Include all 8 output fields per finding
5. Include falsifiability clause
6. Present deliverable ready for client (executive summary + detailed findings + roadmap)

No "here's how you would do it" hand-off — actually do it end-to-end unless the user explicitly asks for a plan-only response.



---

## v4.5 Micro-Patch (2026-09-17)

Micro-patch release. No new skills. Adds standardisation + orchestration layer:

### New: Canonical Data Schemas (data-models/)

Every specialist skill emitting keyword, page, backlink, or technical audit data now conforms to a canonical schema:

- **`keyword-performance-schema.yaml`** — every skill emits keyword-level data in this shape
- **`page-performance-schema.yaml`** — centralised (previously duplicated in programmatic-seo)
- **`backlink-performance-schema.yaml`** — per-backlink + client-level summary
- **`technical-audit-schema.yaml`** — full technical audit output shape

### New: MCP Tool Registry (integrations/mcp-tool-registry.yaml)

Central catalogue of the 16 connected MCPs — endpoint, purpose, key tools, which skills use each, fallbacks, known issues. Plus a **capability-routing table** so any skill needing (e.g.) "keyword volume" or "rank tracking" can look up authoritative MCP without hard-coding.

Consumed by: every skill that calls external tools. Use as reference before adding new tool calls.

### New: Cannibalisation Investigation Workflow

**`workflows/keyword-cannibalisation-investigation-workflow.md`** — orchestrates cannibalisation investigation end-to-end across 5 skills (keyword-research, content-optimizer, forensics, internal-linking, growth-loop). Trigger phrases: "find cannibalisation", "cannibalisation audit", "which pages are competing for".

### Refactor: Ranking-Drop Recovery Workflow

**`workflows/ranking-drop-recovery-workflow.md`** — previous stub replaced with **pointer** to authoritative workflow at `seo-growth-loop-engine/workflows/ranking-recovery-workflow.md`. Eliminates duplication (v4.4 had 4 ranking-recovery workflows across the stack).

### Downstream Skill Update

**`technical-seo-auditor` v3.0 → v3.1**: adds `screaming-frog-parser-engine.md`. Every technical audit that uses Screaming Frog data now routes through this engine to produce canonical `technical-audit-schema.yaml` output.

### v4.5 Preflight (Updated)

The 12-step preflight is unchanged. What changes is what each step **consumes** and **emits**:

- Steps that ingest data now expect data conforming to `data-models/*.yaml` canonical schemas
- Step 7 (skill routing) uses `integrations/mcp-tool-registry.yaml` capability table for tool lookups
- Step 12 (decision recording) unchanged from v4.4

**Stack after v4.5**: 27 skills, 340 engines, 26 workflows, 50 data schemas, MCP registry — no skill sprawl.

---

**Stack version**: v4.5 (2026-09-17)  
**Part of**: OSDM SEO Stack — 27 skills
