# Skill Compatibility Matrix

Maps which skills run together for common OSDM engagement types, and clarifies complementary pairs vs overlapping-but-distinct skills.

## Engagement Type → Skill Bundle

### New Client Onboarding (any industry)

Runs in first 30 days:

1. `seo-client-classifier` — establish industry + compliance layer
2. `technical-seo-auditor` — baseline technical health
3. `keyword-research-intelligence` — target keyword baseline
4. `seo-competitive-intelligence` — competitor landscape
5. `topical-authority-intelligence` — topical map for the site
6. `schema-intelligence` — schema audit + gap
7. `seo-reporting-intelligence` — baseline report

Days 31-60:

8. `content-optimizer` — start refresh cycle on money pages
9. `internal-linking-intelligence` — link plan
10. `local-seo-intelligence` (if applicable) — GBP + local citations
11. `seo-conversion-intelligence` — landing page CRO baseline

Days 61-90:

12. `authority-building-intelligence` — first PR / link campaign
13. `seo-ai-search-intelligence` — AI-search visibility baseline + prompt monitoring setup
14. `seo-implementation-manager` — sprint rhythm established
15. `seo-experimentation-intelligence` — first CTR test cycle

### Dental Practice (Warner Lakes, Coolamon, Timeless Smiles, Kedron, Hashtag, Macquarie, Moorooka, MID)

Required stack:

- `seo-client-classifier` (industry = dental)
- **`ahpra-compliance-reviewer`** — hard gate on all content
- `technical-seo-auditor`
- `keyword-research-intelligence`
- `content-optimizer` (with dental industry-rules + AHPRA gate)
- `internal-linking-intelligence` (money-page support for booking pages)
- `schema-intelligence` (Dentist schema, careful review markup — Google 2019 rule)
- `local-seo-intelligence` (GBP + suburb + service pages)
- `seo-ai-search-intelligence` (AI Overview for YMYL — E-E-A-T dependent)
- `authority-building-intelligence` (AHPRA-safe expert positioning)
- `topical-authority-intelligence` (condition-explainer → treatment cluster)
- `seo-conversion-intelligence` (booking-first flow)
- `seo-reporting-intelligence` (dental reporting industry-rules)
- `seo-experimentation-intelligence` (every variant clears AHPRA before test)

Optional / on-demand:

- `serp-domination-intelligence` (for a strategic keyword campaign)
- `seo-forensics-recovery-intelligence` (post-drop)
- `programmatic-seo-intelligence` — **generally NOT recommended for dental** — AHPRA gate typically blocks suburb-farming

### Pest Control (Orbit Melbourne, Tom's Melbourne, Dawson's, BugFree)

Required stack:

- `seo-client-classifier` (industry = pest_control)
- `technical-seo-auditor`
- `keyword-research-intelligence` (heavy long-tail suburb + species matrix)
- `content-optimizer` (with pest-control industry-rules — APVMA-compliant claim wording)
- `internal-linking-intelligence` (service ↔ suburb bi-directional matrix)
- `schema-intelligence` (PestControlService + HomeAndConstructionBusiness + areaServed)
- `local-seo-intelligence` (Melbourne metro suburb coverage)
- `topical-authority-intelligence` (pest species clusters)
- `programmatic-seo-intelligence` (30-50 suburb pages per service — Orbit pattern)
- `seo-ai-search-intelligence` (long-tail termite queries dominate AI Overview)
- `authority-building-intelligence` (AEPMA + industry-body citations)
- `serp-domination-intelligence` (per-suburb top-3 campaigns)
- `seo-conversion-intelligence` (call-first CTA discipline)
- `seo-reporting-intelligence` (pest-control reporting with seasonality overlay)
- `seo-implementation-manager` (large page-set rollout coordination)

### Ecommerce (Club X)

Required stack:

- `seo-client-classifier` (industry = ecommerce)
- `technical-seo-auditor` (heavy focus on faceted URL parameters, variant canonicals)
- `keyword-research-intelligence` (category × attribute × modifier matrix)
- `content-optimizer` (with ecommerce industry-rules — PDP depth, FAQ, review integration)
- `internal-linking-intelligence` (category → subcategory → product architecture)
- `schema-intelligence` (Product + Offer + AggregateRating with self-serving-review safety)
- `topical-authority-intelligence` (buying-guide clusters supporting categories)
- `content-gap-warfare-intelligence` (competitor category coverage)
- `seo-ai-search-intelligence` (product comparison AI queries)
- `authority-building-intelligence` (publisher + review-site placements)
- `seo-conversion-intelligence` (PDP add-to-cart flow)
- `seo-reporting-intelligence` (revenue attribution + category performance)

Note: Club X has persona-specific content skills (`ruby-kane-blog`, `jax-calder-blog`, `kai-sterling-blog`, `clubx-harper-blog`) — those are outside this SEO stack but pair with it.

### Local Service Route Pages (Auto Mover Australia)

Required stack:

- `seo-client-classifier` (industry = local_business or trades depending on service)
- `technical-seo-auditor` (WordPress / Elementor peculiarities)
- `keyword-research-intelligence` (city-pair route matrix)
- `content-optimizer`
- `internal-linking-intelligence` (route-page hub architecture)
- `schema-intelligence` (LocalBusiness + Service + areaServed for route pairs)
- `topical-authority-intelligence` (city cluster + route sub-clusters)
- `programmatic-seo-intelligence` (route-page template with uniqueness rules)
- `local-seo-intelligence` (city-level GBP presence)
- `seo-conversion-intelligence` (quote-form flow)
- `seo-reporting-intelligence`

### Ranking Drop / Recovery (any client)

Reactive stack:

- `seo-reporting-intelligence` (detected the drop, routed here)
- `seo-forensics-recovery-intelligence` (root cause attribution — FIRST)
- Based on root cause, one or more of:
  - `technical-seo-auditor` (technical cause)
  - `content-optimizer` (content cause)
  - `authority-building-intelligence` (backlink loss cause)
  - `internal-linking-intelligence` + `content-optimizer` (cannibalisation cause)
  - `seo-competitive-intelligence` (competitor-driven displacement)
- `seo-experimentation-intelligence` (stage recovery fixes)
- `seo-implementation-manager` (execute recovery tickets)
- `seo-reporting-intelligence` (report recovery progress)

### AI-Search Push (any client wanting AI Overview / ChatGPT / Perplexity visibility)

Focused stack:

- `seo-ai-search-intelligence` (the primary skill)
- `schema-intelligence` (JSON-LD is directly consumed by AI search)
- `content-optimizer` (extractability + entity clarity)
- `topical-authority-intelligence` (entity graph + cluster ownership)
- `authority-building-intelligence` (entity mentions across the web)
- `content-gap-warfare-intelligence` (topic gaps that AI cites competitors for)
- `seo-experimentation-intelligence` (test extractability changes and measure citation impact)

## Complementary Pairs (work together, distinct roles)

| Pair A | Pair B | Distinction |
|---|---|---|
| `authority-building-intelligence` | `topical-authority-intelligence` | External vs Internal authority |
| `seo-competitive-intelligence` | `serp-domination-intelligence` | Site-level strategic vs per-keyword tactical |
| `content-optimizer` | `seo-conversion-intelligence` | Does the page rank vs does ranked traffic convert |
| `seo-reporting-intelligence` | `seo-forensics-recovery-intelligence` | Detect the drop vs diagnose the drop |
| `seo-implementation-manager` | `seo-automation-workflow` | Task-level (tickets/QA) vs agency-level (roles/cycles) |
| `seo-master` | `seo-automation-workflow` | Per-request orchestration vs agency-process lifecycle |
| `keyword-research-intelligence` | `topical-authority-intelligence` | Individual keyword strategy vs topic ownership |
| `content-gap-warfare-intelligence` | `topical-authority-intelligence` | Competitor gap detection vs own-site cluster architecture |
| `technical-seo-auditor` | `schema-intelligence` | HTML/rendering health vs structured data quality |

## Overlap Warnings (skills that seem similar but are distinct)

- **`seo-master` vs `seo-automation-workflow`** — master orchestrates skills for one request; automation-workflow runs the agency lifecycle across many requests.
- **`seo-reporting-intelligence` vs `seo-forensics-recovery-intelligence`** — reporting DETECTS drops; forensics DIAGNOSES them. Reporting routes to forensics, not the reverse.
- **`seo-implementation-manager` vs `seo-automation-workflow`** — implementation-manager owns ticket-level execution; automation-workflow owns role and cycle coordination around it.
- **`content-optimizer` vs `programmatic-seo-intelligence`** — content-optimizer works on individual pages; programmatic-seo scales page sets. Programmatic-seo REQUIRES content-optimizer discipline plus uniqueness gates.
- **`seo-competitive-intelligence` vs `serp-domination-intelligence`** — competitive is site-vs-site landscape; serp-domination is keyword-by-keyword outrank plan. Competitive feeds the target list; serp-domination executes the win.
- **`authority-building-intelligence` vs `local-seo-intelligence`** — authority-building includes citation-building (NAP directories); local-seo also includes citations as part of local pack strategy. For local clients, local-seo owns citations; authority-building owns editorial link-building.

## Non-OSDM / Sibling Skills (referenced by name in SKILL.md files, not part of core registry)

These live in the user's skill library alongside the OSDM stack:

- `ahpra-dental-compliance` — full AHPRA reviewer (referenced by the OSDM ahpra-compliance-reviewer for deep checks)
- `dental-seo-master` — service-page-specific master for dental
- `pest-control-seo-master` — service-page-specific master for pest control
- `warner-lakes-dental-blog` — client-specific blog authoring
- `bugfree-suburb-page` — BugFree-specific suburb pages
- `orbit-service-page-content` — Orbit-specific service pages
- `termite-cost-city-analysis` — termite cost city page workflow
- `car-transport-page-seo` — Auto Mover route pages
- `clubx-collection-optimisation`, `clubx-product-optimisation`, `clubx-spelling-grammar` — Club X Shopify-specific
- `ruby-kane-blog`, `jax-calder-blog`, `kai-sterling-blog`, `clubx-harper-blog` — Club X persona blog writers
- `macquarie-dental-blog` — Macquarie Dental blog writer
- `ai-visibility-report` — client-facing AI performance report

These skills pair with the OSDM stack but are not part of the core 22 — they're client-specific execution skills that CONSUME the strategy the core stack produces.
