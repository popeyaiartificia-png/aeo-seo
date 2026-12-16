# Skill Version Matrix

Canonical version list for the OSDM SEO stack. Every skill's current shipping version and production status.

## Production Skills (v3.3 stack)

| # | Skill | Version | Frontmatter | Production status | Notes |
|---|---|---|---|---|---|
| 1 | seo-client-classifier | v1.4 | ✅ | Production | Added expert_voice_source capture in v1.4 |
| 2 | seo-master (orchestrator) | v4.0 | ✅ | Production | v4.0 adds machine-readable YAML registry (skill-registry, skill-trigger-map, skill-dependency-map, skill-version-map) + data-models (audit-output, recommendation, implementation, reporting, client-context) enabling runtime orchestration |
| 3 | ahpra-compliance-reviewer | v1.1 | ✅ | Production | Added invented-claims check in v1.1 |
| 4 | technical-seo-auditor | v1.0 | ✅ | Production | Foundation |
| 5 | keyword-research-intelligence | v1.0 | ✅ | Production | Foundation |
| 6 | content-optimizer | v3.2 | ✅ | Production | Batch E expert voice + Batch F canonical output |
| 7 | internal-linking-intelligence | v1.0 | ✅ | Production | Foundation |
| 8 | schema-intelligence | v5.0 | ✅ | Production | v5.0 adds 6 substantive engines: schema-validation (4-layer), entity-schema-graph, rich-result-risk (retirement tracking), local-business-schema (specialised subclasses per vertical), medical-schema (AHPRA overlap discipline), faq-schema-intelligence (post-retirement AI Search parseability). Retains all v4.1 currency updates. |
| 9 | local-seo-intelligence | v4.0 | ✅ | Production | Merged from v3 + v1 |
| 10 | seo-competitive-intelligence | v4.0 | ✅ | Production | Merged from competitor-intelligence + seo-competitive |
| 11 | seo-ai-search-intelligence | v2.0 | ✅ | Production | v2.0 adds 6 substantive engines: chatgpt-search-visibility (Bing indexation + OAI-SearchBot), perplexity-citation (direct-answer + list/table extraction), ai-crawler-accessibility (12-bot strategic matrix), ai-answer-extraction (per-passage scoring), brand-mention-monitoring (6-platform tracking), ai-entity-confidence (5-tier signal hierarchy). Retains v1.2 passage citability + myth rejection. |
| 12 | authority-building-intelligence | v1.0 | ✅ | Production | External authority |
| 13 | topical-authority-intelligence | v1.1 | ✅ | Production | Batch F deliverable standard |
| 14 | serp-domination-intelligence | v1.0 | ✅ | Production | Tactical SERP |
| 15 | seo-experimentation-intelligence | v1.0 | ✅ | Production | Hypothesis testing |
| 16 | programmatic-seo-intelligence | v1.2 | ✅ | Production | Batch E + F applied |
| 17 | content-gap-warfare-intelligence | v4.1 | ✅ | Production | Batch F deliverable standard |
| 18 | seo-forensics-recovery-intelligence | v1.0 | ✅ | Production | Diagnostic |
| 19 | seo-conversion-intelligence | v1.1 | ✅ | Production | Batch F deliverable standard |
| 20 | seo-implementation-manager | v1.0 | ✅ | Production | Execution |
| 21 | seo-reporting-intelligence | v5.0 | ✅ | Production | v5.0 adds 5 substantive client-ready output templates: executive-summary (1-page decision document with falsifiability), implementation-roadmap (30/60/90-day plan with owners + dependencies + effort + verification), ai-search-visibility-report (6-platform mention + citation tracking with content-gap analysis), compliance-audit-report (AHPRA/APVMA/ACL with verbatim quotes + clause citations + exact remediation), seo-monthly-progress-report (retainer format with named-driver metrics + falsifiability check-in). All templates enforce named-driver-per-metric + honesty-about-failures + explicit-client-actions-with-deadlines. |
| 22 | seo-automation-workflow | v1.0 | ✅ | Production | Agency process |

## Master Files (v3.3)

Maintained inside `seo-master/`:

**Outputs (canonical templates):**
- `outputs/master-run-final-output.md` — 17-section master run wrapper
- `outputs/example-master-run-warner-lakes.md` — worked example (17 sections filled)
- `outputs/implementation-ready-content-file.md` — 12-section ship deliverable format
- `outputs/example-dental-service-page.md` — worked example (12 sections filled)

**System (cross-cutting protocols):**
- `system/thinking-framework.md` — 10-Principle framework (PERCEIVE → ANALYZE → VALIDATE → ACT), 8-field output standard with falsifiability (v3.4 NEW)
- `system/expert-voice-protocol.md` — voice-by-industry authoritative reference
- `system/no-invention-rules.md` — what cannot be invented; verification tests; primary-source-only citation rule (v3.4 updated)
- `system/final-master-qa-checklist.md` — 16-item unified QA checklist

**References:**
- `references/github-research.md` — external open-source projects consulted (claude-seo MIT, marketingskills MIT); attribution + adoption log (v3.4 NEW)

**Routing:**
- `routing/compliance-routing.yaml` — compliance layers per industry
- `skill-routing/dental-routing.md`, `pest-control-routing.md`, `ecommerce-routing.md`, `local-business-routing.md`, `healthcare-routing.md`, `saas-routing.md`

**Registry:**
- `registry/seo-skill-registry.md` — all 22 skills catalogue
- `registry/skill-dependency-map.md` — flow diagrams
- `registry/skill-compatibility-matrix.md` — engagement bundles
- `registry/skill-version-matrix.md` — THIS FILE

## Archived (not for production)

- AI-content-gap-warfare-intelligence-v1_0 — byte-identical duplicate of content-gap-warfare (removed)
- competitor-intelligence-v3_0 — merged into seo-competitive-intelligence v4.0
- local-seo-intelligence-v3_0 (standalone) — merged into local-seo-intelligence v4.0
- OSDM-seo-master v1.1 — superseded by v3.3

## Batch Progression Log

- **Batch A** — Classifier rebuild (v1.1 → v1.2 → v1.3): added pest_control, trades, saas industries; 237 total triggers
- **Batches B1/B2/B3** — 15 specialist SKILL.md rebuilds (foundation, growth, lifecycle)
- **Batch C** — programmatic-seo-intelligence rebuilt from scratch (had no SKILL.md)
- **Batch D** — seo-master v3.0 orchestrator registry rebuild (all 22 skills catalogued)
- **Batch E** — Expert voice + no-invention protection (classifier v1.4, master expert-voice-protocol + no-invention-rules, content-optimizer 5 industry-rules rewritten, ahpra-reviewer v1.1)
- **Batch F** — Implementation-ready final file format (12-section canonical + 6 content-producing skills enforced)
- **Batch G** — 17-section master run output + 16-item unified QA (this batch)
- **Batch H** — GitHub research (Agrici Daniel `claude-seo` + Corey Haines `marketingskills`, both MIT-licensed) + adoptions: 10-Principle Thinking Framework, 8-field output standard with falsifiability, primary-source-only citation rule, schema currency updates 2024-2026, passage citability (134-167 words), rejection of 3 AI Search myths
| 23 | shopify-ecommerce-seo-intelligence | v1.0 | ✅ | Production | Phase 3 addition. Shopify-specific SEO patterns for Australian ecommerce clients (Club X + future). 7 engines: shopify-technical-seo (URL structure, canonical handling, robots.txt.liquid, sitemap), collection-page-structure (anatomy, meta patterns, canonical strategy, cannibalisation), product-page-optimisation (metafields, schema, variants, review integration), faceted-navigation (filter URL handling, recommendation matrix by catalogue size), product-schema-scale (template design, metafield-driven, batch validation, self-serving policy), shopify-content-scaling (tier classification, template-vs-unique, bulk operations, AAPD handling), shopify-migration-seo (pre-migration inventory, redirect matrix, handle collisions, ranking recovery timeline). Industry rules: clubx-rules, general-ecommerce-rules. Workflows: collection-audit, product-audit. |
| 24 | pest-control-seo-intelligence | v1.0 | ✅ | Production | Phase 3 addition. Vertical playbook for Australian pest control clients (Tom's, Orbit, BugFree, Dawson's). 6 engines: pest-species-content (species architecture, hub vs species pages, coverage audit), seasonal-calendar (climate zones, pest-by-pest patterns, content velocity planning), apvma-product-handling (compliant patterns, PubCRIS verification, warranty language), suburb-page-architecture (framework + inserts model, 300-500 word suburb-unique threshold), technician-credential (state licensing per jurisdiction, schema representation, verification workflow), commercial-pest-differentiation (residential vs commercial, HACCP-specific, URL structure). Industry rules: 4 client-specific. Libraries: australian-pest-species (20+ species with taxonomy, treatment), seasonal-pest-activity (climate zones, month-by-month calendar). |
| 25 | seo-content-production-intelligence | v1.0 | ✅ | Production | Phase 3 addition. Content production workflow overlay across all verticals. 7 engines: author-routing (real practitioner attribution per vertical), content-brief (per-content-type brief templates with 14 universal fields + type-specific additions), review-cycle (author → editor → client → compliance → publish with turnarounds), publish-gate (12-item enforced checklist including compliance, passage citability, schema, author, primary sources, dateModified, no-invention), photo-capture-workflow (headshots, before/after with AHPRA consent, in-field pest technician photography), content-velocity (realistic per-FTE-writer benchmarks by content type + vertical), client-copy-rewriting (handling supplied non-compliant/thin copy diplomatically). Industry rules: dental, pest, ecommerce, trades production. Workflows: blog production, service-page rebuild, author onboarding. |
