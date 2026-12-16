# OSDM SEO Skill Registry

Purpose: Canonical registry of all 27 skills in the OSDM SEO stack v4.5. This is the source of truth for `seo-master` when routing a request to the right specialist.

Every skill listed here has:
- A proper `SKILL.md` with YAML frontmatter (name + description) so Claude's auto-selection can find it
- Real inline workflow logic in the SKILL.md
- Module folders (engines / workflows / industry-rules / integrations / outputs / system) as v1 outlines
- Consistent 7-field output standard (Finding · Evidence · Impact · Priority · Owner · Steps · Verification)

## Skill Categories

- **Entry point (1):** classifier
- **Orchestrators (2):** master, automation-workflow
- **Context layer (1) [new v4.4]:** client-context-manager
- **Compliance (1):** ahpra-reviewer
- **Foundation (5):** technical-seo-auditor, keyword-research, content-optimizer, internal-linking, schema-intelligence
- **Local + Competitive (2):** local-seo-intelligence, seo-competitive-intelligence
- **Growth / Authority (5):** ai-search, authority-building, topical-authority, serp-domination, experimentation
- **Growth loop layer (1) [new v4.4]:** seo-growth-loop-engine
- **Scale (2):** programmatic-seo, content-gap-warfare
- **Lifecycle (4):** forensics-recovery, conversion, implementation-manager, reporting
- **Production layer (1):** seo-content-production-intelligence
- **Vertical overlays (2):** pest-control-seo-intelligence, shopify-ecommerce-seo-intelligence

Total: 27 skills (v4.4, 2026-09-16).

**v4.4 additions on top of v4.3 (330 engines):**
- New skill `client-context-manager` — 3 engines (context-builder, decision-history-recorder, context-consistency-check) + 3 data models + 5 canonical industry files
- New skill `seo-growth-loop-engine` — 4 engines (next-action, opportunity-prioritisation, growth-cycle, learning-loop) + 4 workflows + 3 data models
- `seo-forensics-recovery-intelligence` gains 2 engines (anomaly-detection, data-reconciliation)

New engine count: 9 (2 in forensics + 3 in context-manager + 4 in growth-loop).
Total engine count: 330 → 339. Plus 4 new workflows and 6 new data-model schemas.

## Full Registry

| # | Skill | Category | Purpose | Trigger | Key Inputs | Key Outputs | Depends On | Feeds Into |
|---|---|---|---|---|---|---|---|---|
| 1 | seo-client-classifier | Entry | Classify client industry + route compliance layers | Any new client, any SEO request start | Client site URL, brand name, service list | Industry classification, filename map for specialist skills, compliance layer list | — | Every specialist skill (industry-aware) |
| 2 | seo-master | Orchestrator | Per-request skill orchestration | Any SEO request | User request + client classification | Skill sequence, ordered specialist calls | classifier | All specialist skills |
| 3 | seo-automation-workflow | Orchestrator | Agency-level lifecycle + role coordination | Monthly cycle, new client onboarding, sprint planning | Client + roster + cadence | Cycle plan, role assignments, sprint tickets | classifier, master | implementation-manager, reporting |
| 4 | ahpra-compliance-reviewer | Compliance | Dental / healthcare AHPRA advertising compliance | Any dental / healthcare content pre-publish | Draft content (page, ad, social) | Compliant rewrite + breach findings | classifier (industry = dental/healthcare) | content-optimizer, implementation-manager, experimentation |
| 5 | technical-seo-auditor | Foundation | Technical audit (crawl, index, canonicals, CWV, redirects, JS, schema errors) | Technical audit, post-launch, migration, rank drop tech-layer | Screaming Frog, GSC, Ahrefs Site Audit | Prioritised technical fix list | classifier | schema, internal-linking, forensics-recovery, implementation-manager |
| 6 | keyword-research-intelligence | Foundation | Keyword strategy (volume, intent, cannibalisation, clusters, GSC mining) | New page targeting, cluster planning, GSC opportunity mining | Ahrefs, GSC, AWR | Per-page keyword targets, cluster maps | classifier | content-optimizer, internal-linking, topical-authority, programmatic-seo, seo-competitive |
| 7 | content-optimizer | Foundation | Per-page + site-wide content optimisation | Page not ranking, brief needed, cannibalisation, thin content, AI extractability | Ahrefs, GSC, page content, keyword target | Edit list, content brief, cannibalisation fix plan | keyword, technical-audit, seo-competitive | internal-linking, ahpra-reviewer (dental gate), implementation-manager, reporting |
| 8 | internal-linking-intelligence | Foundation | Site-wide internal link strategy | New link plan, orphan fix, money-page support, cluster architecture | Screaming Frog, Ahrefs internal links, GSC | Link roadmap (source → target → anchor → reason) | technical-audit, keyword, content-optimizer | topical-authority, programmatic-seo, implementation-manager |
| 9 | schema-intelligence | Foundation | Full structured data strategy | Schema audit, rich result eligibility, competitor schema gap, AI search readiness | Page HTML, Rich Results Test, Ahrefs | Schema roadmap, per-page JSON-LD spec | technical-audit, classifier | local-seo, ai-search, implementation-manager, ahpra-reviewer (dental review markup) |
| 10 | local-seo-intelligence | Local + Competitive | Local pack + GBP + local citations | Local business SEO, "near me" queries, map pack | GBP, Google Maps, local directories | Local SEO roadmap, GBP action list, citation plan | classifier, schema | reporting, implementation-manager, authority-building |
| 11 | seo-competitive-intelligence | Local + Competitive | Site-level competitor comparison | Competitor gap analysis, market positioning | Ahrefs Site Explorer, competitor URLs | Site-level competitor gap report | classifier, keyword, technical-audit | content-optimizer, topical-authority, serp-domination, authority-building |
| 12 | seo-ai-search-intelligence | Growth / Authority | GEO for AI Overview, ChatGPT, Perplexity, Gemini, Claude web | AI-search audit, prompt monitoring, entity graph, citation growth | AI search prompts, Ahrefs Brand Radar, entity data | AI visibility roadmap, prompt library, citation report | classifier, schema, content-optimizer | authority-building, reporting, content-gap-warfare |
| 13 | authority-building-intelligence | Growth / Authority | External authority (backlinks, PR, mentions, citations, entity signals) | Backlink strategy, PR planning, gap analysis, unlinked mentions | Ahrefs Site Explorer + Content Explorer + Brand Radar, GSC | Authority roadmap, outreach prospect list | classifier, seo-competitive, technical-audit | serp-domination, ai-search, topical-authority, local-seo, reporting |
| 14 | topical-authority-intelligence | Growth / Authority | Internal authority (semantic completeness, clusters, pillar+support, entity graph) | Topical map planning, cluster design, gap vs competitors, freshness | Ahrefs, GSC, SERP data | Topical map, cluster architecture, pillar strategy | keyword, seo-competitive, technical-audit | content-optimizer, internal-linking, ai-search, serp-domination, programmatic-seo, authority-building |
| 15 | serp-domination-intelligence | Growth / Authority | Per-keyword tactical (reverse-engineer top 3, outrank plan) | Strategic keyword campaign, AI Overview capture, page-level rank recovery | Ahrefs SERP data, competitor pages, backlink data | Per-keyword outrank plan | keyword, technical-audit, seo-competitive | content-optimizer, internal-linking, authority-building, schema, implementation-manager, reporting |
| 16 | seo-experimentation-intelligence | Growth / Authority | Hypothesis-driven SEO testing (CTR, schema, links, content, AI-search) | Title/meta test, schema test, content refresh test, rollback decision | GSC, Ahrefs, AWR, GA4 baseline | Test design, statistical validation, learning library entry | classifier, technical-audit, content-optimizer | content-optimizer, schema, internal-linking, forensics-recovery, reporting, master |
| 17 | programmatic-seo-intelligence | Scale | Page-set generation at scale (suburb pages, route pages, category-attribute combos) | Suburb-page rollout, route-page rollout, attribute-combo scale | Keyword clusters, uniqueness sources, industry constraints | Page-set plan with quality gates (uniqueness, indexing decision) | keyword, topical-authority, internal-linking | content-optimizer, ahpra-reviewer (dental hard gate), implementation-manager |
| 18 | content-gap-warfare-intelligence | Scale | Content gap analysis vs competitors + AI search | Competitor content coverage audit, missing topic detection | Ahrefs Content Explorer, competitor URLs, AI-search prompts | Gap report + priority-ordered content plan | seo-competitive, keyword, ai-search | topical-authority, content-optimizer, authority-building |
| 19 | seo-forensics-recovery-intelligence | Lifecycle | Reactive investigation for traffic + ranking losses | Ranking drop, traffic drop, core update hit, migration collapse, manual action | GSC + Ahrefs history, Wayback, Screaming Frog | 8-suspect root-cause attribution + recovery roadmap | classifier, technical-audit, seo-competitive | content-optimizer, technical-audit, authority-building, implementation-manager, experimentation, reporting |
| 20 | seo-conversion-intelligence | Lifecycle | SEO ↔ CRO intersection (turn traffic into leads/sales) | Ranked pages converting poorly, revenue opportunity prioritisation, landing page CRO | GSC + GA4 + heatmap + page content | Conversion barrier list, revenue opportunity report | classifier, content-optimizer, technical-audit | content-optimizer, experimentation, implementation-manager, reporting |
| 21 | seo-implementation-manager | Lifecycle | Task/sprint execution layer | Convert recommendations to tickets, sprint planning, dev handoff, QA, change log | Recommendations from any specialist skill | Tickets, sprint plan, dev handoffs, QA checklists, change log | Every specialist skill, automation-workflow (for roles), ahpra-reviewer (dental gate) | reporting, experimentation, forensics-recovery, master |
| 22 | seo-reporting-intelligence | Lifecycle | Monthly client reports + detection→routing | Monthly report, QBR, ranking drop alert, opportunity surfacing | GSC + Ahrefs + GA4 + AWR + Screaming Frog + implementation-manager status | Monthly deck, executive summary, health dashboard, routing signals | Every specialist skill outputs, implementation-manager, experimentation | Every diagnostic/growth skill (via detection→routing), master |
| 23 | seo-content-production-intelligence | Production | Executes content briefs into deliverables (docx / html / wp) | Content brief handoff, blog production, service page draft | Brief from content-optimizer or content-gap-warfare | Formatted deliverable per client CMS | content-optimizer, ahpra-reviewer (dental gate) | implementation-manager |
| 24 | pest-control-seo-intelligence | Vertical | Pest-control-specific overlay (APVMA + AS 3660.1 + seasonal) | Pest client SEO, termite / ant / rodent content, seasonal planning | Client site, industry pest data | Pest-specific compliance + seasonality overlay | classifier | content-optimizer, local-seo, seasonal cycles |
| 25 | shopify-ecommerce-seo-intelligence | Vertical | Shopify-specific overlay (metafields, collections, product schema) | Shopify client SEO, product page optimisation, collection strategy | Shopify Admin + storefront | Shopify-specific plan | classifier | content-optimizer, schema, implementation-manager |
| 26 | client-context-manager | Context [new v4.4] | Single-source client context + decision history | Every workflow start (mandatory second step) | classifier output, per-client facts + decisions | Unified context bundle, decision history writes | classifier | Every downstream skill |
| 27 | seo-growth-loop-engine | Growth loop [new v4.4] | Portfolio continuous improvement orchestrator | Weekly next-action, monthly cycle review, quarterly portfolio review | client-context-manager, forensics-recovery (anomaly/monitor), reporting | Next action per client, portfolio schedule, cycle status, learnings | client-context-manager, forensics-recovery, reporting | implementation-manager + every specialist skill (routed per decision) |

## Routing Notes

- **Every request starts at `seo-client-classifier`** before any specialist skill fires. Industry-aware routing is not optional.
- **[NEW v4.4] After classifier, `client-context-manager` loads context** — assembles unified client context bundle (industry rules, brand voice, decision history, regression watches) that every downstream skill reads from. Skips only for ad-hoc classifier-only calls.
- **AHPRA gate is mandatory for dental/healthcare** — content-optimizer, implementation-manager, experimentation, programmatic-seo all route dental content through `ahpra-compliance-reviewer` before publish.
- **`seo-reporting-intelligence` is the detection layer** — it routes detected signals (drop / opportunity / competitor move / schema error / CWV regression / AI Overview change / conversion drop) to the correct specialist skill.
- **[NEW v4.4] `seo-forensics-recovery-intelligence` gains anomaly-detection + data-reconciliation** — anomaly detection provides early warning; data reconciliation must run before multi-source reporting.
- **`seo-forensics-recovery-intelligence` is the diagnosis layer** — always run BEFORE fixing a dropped page, so root cause is known first.
- **`seo-experimentation-intelligence` is the safety layer** — every major change on a live client should pass through experimentation discipline (staged 5 → 50 → sitewide, statistical validation, rollback rules).
- **[NEW v4.4] `seo-growth-loop-engine` is the portfolio orchestration layer** — turns per-page fixes into a continuous cycle. Runs weekly (next action per client), bi-weekly (portfolio prioritisation), monthly (cycle review), quarterly (portfolio review). Consumes signals from forensics + reporting, feeds decisions to implementation-manager, feeds learnings back into client-context-manager.

## Status Note

All 22 skills have production-ready SKILL.md with proper YAML frontmatter. Module files (engines, workflows, industry-rules, outputs, integrations, system) are v-labelled outlines carrying intent — SKILL.md carries the operating logic that Claude executes today. Deep module authoring is progressive future work; each skill's SKILL.md ends with a Status Note listing priority order for that skill.


## v4.5 Micro-Patch Additions (2026-09-17)

**Type**: Micro-patch — no new skills, only additions to existing skills + centralised assets.

**Additions:**

- **4 centralised data schemas** in `seo-master/data-models/`:
  - `keyword-performance-schema.yaml`
  - `page-performance-schema.yaml` (centralised from programmatic-seo local copy)
  - `backlink-performance-schema.yaml`
  - `technical-audit-schema.yaml`

- **1 new engine** in `technical-seo-auditor`:
  - `screaming-frog-parser-engine.md` (bumps skill to v3.1)

- **1 new registry** in `seo-master/integrations/`:
  - `mcp-tool-registry.yaml` (catalogues 16 connected MCPs + capability routing table)

- **1 new workflow** in `seo-master/workflows/`:
  - `keyword-cannibalisation-investigation-workflow.md` (orchestrates cannibalisation across 5 skills)

- **1 refactor** in `seo-master/workflows/`:
  - `ranking-drop-recovery-workflow.md` — stub replaced with pointer to `seo-growth-loop-engine/workflows/ranking-recovery-workflow.md` (authoritative)

**Stack stats after v4.5:**

| Metric | v4.3 | v4.4 | v4.5 |
|---|---|---|---|
| Skills | 25 | 27 | 27 |
| Engines | 330 | 339 | 340 |
| Workflows | 21 | 25 | 26 |
| Data schemas | 40 | 46 | 50 |
| MCP registry | ✗ | ✗ | ✓ |

**Why micro-patch instead of skills-growth**: Advisor + internal audit converged on this — v4.4 already covers cannibalisation, AI monitoring, and data connectors across existing skills. What was missing was **standardisation** (schemas), **MCP visibility** (registry), and **orchestration** (workflow). v4.5 fills those three gaps without adding skill sprawl.
