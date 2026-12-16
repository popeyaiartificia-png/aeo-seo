# GitHub Research — External Sources Consulted

**Batch H research log for the OSDM SEO stack v3.4.**

Two external open-source projects were reviewed as part of the build process to identify methodology, patterns, and currency updates worth adopting for the OSDM stack.

Both are MIT-licensed (safe to adapt with attribution). Both operate in adjacent domains: one is a full-scope SEO plugin for Claude Code, the other is a broad marketing skills library for AI agents.

---

## Source 1 — Agrici Daniel · `claude-seo`

- **Repo:** https://github.com/AgriciDaniel/claude-seo
- **Author:** Daniel Agrici (Rankenstein co-founder, AI Marketing Systems Architect)
- **Stars:** 15.1k · **Forks:** 2.2k
- **License:** MIT
- **Version reviewed:** v2.2.5 (August 2026)
- **Scope:** Universal SEO plugin for Claude Code — 25 sub-skills + 18 specialist agents covering technical SEO, E-E-A-T, schema, GEO/AEO, backlinks, local SEO, maps, semantic clustering, e-commerce, international SEO, Google APIs, PDF/Excel reporting

**Note:** The OSDM user already has `claude-seo:*` skills installed as a Claude Code plugin. Our stack is deliberately different scope — deep vertical for Australian dental / pest control / trades / adult ecommerce, with AHPRA / APVMA compliance layers claude-seo doesn't have. The two stacks are complementary, not competitive.

### What claude-seo does well (worth understanding)

1. **Falsifiability principle in every recommendation.** Every emitted recommendation carries four fields: (a) the first-principle observation it rests on, (b) its dependency relationship to other recommendations, (c) an explicit "how would we know this failed?" check, (d) a leading indicator to monitor. This is a substantial methodology upgrade — most SEO tools produce vibes-based recommendations that never carry a falsifiability check.

2. **10-Principle framework grouped into 4 phases.** PERCEIVE (OBSERVE external / OBSERVE internal / LISTEN) → ANALYZE (THINK / CONNECT lateral / CONNECT system) → VALIDATE (FEEL / ACCEPT) → ACT (CREATE / GROW). Applied to every audit.

3. **QRG-aligned content quality gates.** Filler detector and AI-pattern humanizer keyed to Search Quality Rater Guidelines September 2025 §4.6.5 and §4.6.6.

4. **AI Search reframing (Google's official position).** Explicitly aligned with Google's [AI Optimization Guide](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide) which states AEO and GEO are rebranded labels for SEO. AI Overviews and AI Mode are grounded in the same ranking systems as classic Search; pages must be indexed and eligible for snippet display to appear in any AI feature.

5. **Passage citability specifics.** Optimal AI-citation answer blocks are 134-167 words, self-contained, question-based heading hierarchy, high attribution density.

6. **Currency of schema updates.** Actively tracks:
   - FAQPage rich results retired 7 May 2026 (Google stopped showing them for all sites)
   - HowTo rich results retired September 2023
   - SpecialAnnouncement, ClaimReview, VehicleListing, EstimatedSalary, LearningVideo, CourseInfo carousel — all retired June 2025
   - INP replaced FID March 12, 2024
   - IPTC `TrainedAlgorithmicMedia` required on AI-generated product images per Google Merchant Center policy
   - Google Search ignores llms.txt (evidence-based — see [llmstxt-evidence.md](https://github.com/AgriciDaniel/claude-seo/blob/main/skills/seo-geo/references/llmstxt-evidence.md))
   - E-E-A-T Trust weighted highest per Google's public statement

7. **Rejection of 3 popular AI SEO myths.** llms.txt is not a citation lever (per primary-source evidence). Content chunking is not required. AI-specific keyword rewriting is unnecessary because synonym understanding is sufficient.

8. **Multi-tier credential system for Google APIs.** Tier 0 (API key only) → Tier 1 (+ OAuth / service account) → Tier 2 (+ GA4) → Tier 3 (+ Ads token).

9. **Parallel execution architecture.** Spawns up to 15 specialist agents simultaneously.

10. **Primary-source-only citations.** Every recommendation cites Google's own guides, not "best practice" folklore.

### What we're adopting from claude-seo

- **Falsifiability field** — add to OSDM output standard, expanding 7-field to 8-field
- **10-Principle framework** — install as authoritative `system/thinking-framework.md` for master orchestrator
- **Currency updates in schema-intelligence** — deprecate FAQ rich results, remove HowTo, add IPTC AI image tag, retired schemas
- **Passage citability specifics (134-167 words)** — add to seo-ai-search-intelligence
- **AI search myths rejection** — 3 explicit rejections in seo-ai-search-intelligence
- **Primary-source-only citation rule** — strengthen no-invention-rules

### What we're NOT adopting (out of scope for OSDM)

- Full claude-seo skill duplication — user already has `claude-seo:*` plugin installed
- Multi-tier Google API credential wizard — user has direct GSC access via Windsor.ai/Composio
- WeasyPrint PDF report generation — OSDM delivers via Word docs (`.docx`), which is client-expected format
- 15-agent parallel dispatch — our seo-master already handles orchestration; different architecture

### Attribution

Where the OSDM stack directly adopts claude-seo methodology (falsifiability field, 10-Principle framework, currency schema updates, AI search myths), we credit "Adapted from Agrici Daniel's claude-seo (MIT-licensed) — https://github.com/AgriciDaniel/claude-seo".

---

## Source 2 — Corey Haines · `marketingskills`

- **Repo:** https://github.com/coreyhaines31/marketingskills
- **Author:** Corey Haines (Conversion Factory founder; ex-SaaS marketing lead; SwipeFiles newsletter)
- **Stars:** 50.1k · **Forks:** 7.6k
- **License:** MIT
- **Version reviewed:** v2.0
- **Scope:** Full marketing skills library — 50+ skills covering CRO, copywriting, SEO, analytics, growth engineering, events, ads, retention, sales, monetization

### What marketingskills does well (worth understanding)

1. **`product-marketing` as the foundation skill.** Every other skill reads it first to understand the product, audience, and positioning before doing anything. Essentially a shared-context document pattern for marketing AI skills.

2. **Consolidation pattern (v2.0 rename map).** 17 skills renamed for cleaner naming; `page-cro` + `form-cro` merged into single `cro`. Signals project maturity — consolidating rather than fragmenting.

3. **Skill trigger clarity.** Every SKILL.md description starts with "When the user wants to..." + concrete triggers. Very well-crafted; low ambiguity.

4. **Related Skills section per skill.** Each SKILL.md has a "Related Skills" section showing sibling and dependency skills. Enables easy navigation across a 50-skill library.

5. **Broad marketing scope.** CRO, copywriting, SEO, analytics, growth engineering, ads, retention, sales, monetization. Recognises marketing is broader than any single vertical.

6. **Multiple installation paths.** CLI (npx skills), Claude Code Plugin, Clone, Submodule, Fork, SkillKit (multi-agent). Meets users where they are.

7. **Partners integration pattern.** Verified partners (Converly for tracking, Ploy for websites) with disclosed integration, never influencing core skill recommendations.

### What we're adopting from marketingskills

- **Related Skills section per SKILL.md** — where not already present, add a Related Skills section to each OSDM skill (we have this in `registry/skill-dependency-map.md` but not consistently in every SKILL.md)
- **Trigger-clarity discipline** — apply Corey's "When the user wants to..." pattern more strictly in every SKILL.md description (already partially there in our stack)

### What we're NOT adopting (out of scope for OSDM)

- Full marketing stack scope (50 skills). OSDM is deliberately SEO-focused with compliance layers. Ads, CRO forms, retention, RevOps are out of our scope.
- Corey's `product-marketing` foundation skill — we already have `seo-client-classifier` v1.4 with expert voice capture, which serves the same "read this first" purpose for SEO-scoped work.
- Full Corey-style consolidation rewrite of skill names — our stack is already at v3.3 with stable naming.

### Attribution

Where the OSDM stack directly adopts marketingskills patterns (Related Skills discipline, trigger-clarity), we credit "Inspired by Corey Haines' marketingskills (MIT-licensed) — https://github.com/coreyhaines31/marketingskills".

---

## Summary of Batch H adoption

| # | Adopted from | What | Where implemented |
|---|---|---|---|
| 1 | claude-seo | Falsifiability field | New 8-field output standard |
| 2 | claude-seo | 10-Principle framework | `system/thinking-framework.md` |
| 3 | claude-seo | Schema currency updates | schema-intelligence v1.1 |
| 4 | claude-seo | Passage citability specifics | seo-ai-search-intelligence v1.2 |
| 5 | claude-seo | AI search myth rejections | seo-ai-search-intelligence v1.2 |
| 6 | claude-seo | Primary-source citation rule | no-invention-rules.md v1.1 |
| 7 | marketingskills | Related Skills section discipline | Every SKILL.md (audit pass) |
| 8 | marketingskills | Trigger clarity discipline | Every SKILL.md (audit pass) |

## Full stack size after Batch H

- **Total OSDM skills:** 22 (unchanged — Batch H is upgrades, not new skills)
- **Master orchestrator system files:** 4 (expert-voice-protocol, no-invention-rules, final-master-qa-checklist, thinking-framework)
- **Master orchestrator output templates:** 4 (implementation-ready-content-file, example-dental-service-page, master-run-final-output, example-master-run-warner-lakes)
- **External sources credited:** 2 (claude-seo, marketingskills) — both MIT

## What we DO NOT ship in the OSDM stack

- Duplicates of claude-seo or marketingskills skills — user's Claude Code environment already has these plugins installed (see `claude-seo:*` in installed skills). The OSDM stack complements those with:
  - Australian compliance layers (AHPRA, APVMA, AS 3660.1, ACL) that claude-seo doesn't have
  - Industry-specific expert voice protocols (main dentist, lead technician)
  - No-invention enforcement across content-producing skills
  - Client-portfolio-specific patterns (Orbit 45 suburbs, Tom's, Warner Lakes, Club X)

The two ecosystems are complementary. The OSDM stack is the vertical (compliance-heavy Australian agency work); claude-seo and marketingskills are the horizontal foundations.
