# Skill Dependency Map

Enforced ordering rules across the OSDM SEO stack. These dependencies are hard constraints — running a skill without its prerequisites produces unsafe, low-quality, or industry-non-compliant output.

## Entry-Point Gate

```
┌────────────────────────────┐
│  seo-client-classifier     │  ← ALWAYS FIRST
│  (industry + compliance    │    for any new request
│   layer routing)           │
└──────────────┬─────────────┘
               │
               ▼
        All specialist skills receive industry classification
        + filename map + compliance layer list before running
```

## Foundation Layer (order-critical)

```
technical-seo-auditor     ← must precede content growth work
        │                   (no point growing content on broken infra)
        ▼
keyword-research-intelligence   ← must precede content-optimizer
        │                         (must know target keyword + intent)
        ▼
content-optimizer         ← must precede internal-linking-intelligence
        │                   (page content decides link relevance)
        ▼
internal-linking-intelligence   ← must precede programmatic-seo-intelligence
        │                         (cluster architecture before suburb scale)
        ▼
schema-intelligence       ← runs alongside foundation
                            (feeds local-seo, ai-search)
```

## Compliance Gate (dental / healthcare only)

```
Any content produced or edited by:
   content-optimizer / programmatic-seo / experimentation / implementation-manager
        │
        ▼  ← MANDATORY GATE if industry ∈ {dental, healthcare}
ahpra-compliance-reviewer
        │
        ▼
Only after clearance → ships to production
```

Bypassing this gate on dental/healthcare content is a governance failure — enforceable at implementation-manager approval step.

## Growth / Authority Layer

```
Foundation complete
        │
        ▼
seo-competitive-intelligence     ← site-level competitor context
        │
        ├─► topical-authority-intelligence   (INTERNAL authority)
        │        │
        │        ▼
        │   pillar + supporting content plan  ──► internal-linking + content-optimizer
        │
        ├─► authority-building-intelligence  (EXTERNAL authority)
        │        │
        │        ▼
        │   backlink + PR + citation roadmap
        │
        ├─► serp-domination-intelligence     (per-keyword tactical)
        │        │
        │        ▼
        │   top-3 outrank plan per strategic keyword
        │
        └─► seo-ai-search-intelligence       (GEO / AI Overview / LLM citation)
                 │
                 ▼
             AI visibility roadmap
```

## Diagnosis Before Recovery

```
Ranking drop / traffic drop detected
        │
        ▼
seo-forensics-recovery-intelligence   ← MUST run FIRST
        │                               (root-cause attribution before any fix)
        ▼
Only after root cause known:
        │
        ├─► technical-seo-auditor   (if technical root cause)
        ├─► content-optimizer       (if content root cause)
        ├─► authority-building      (if backlink loss root cause)
        └─► content-optimizer + internal-linking  (if cannibalisation)
```

Fixing a dropped page without diagnosis = doubling the damage.

## Experimentation Discipline (safety layer)

```
Any high-risk change (title/meta at scale, schema template change,
content refresh on high-traffic pages, sitewide internal link change)
        │
        ▼
seo-experimentation-intelligence      ← MUST wrap the change
        │                               (baseline → 5-10 page test → validate → scale)
        ▼
Staged rollout:
    5-10 pages  →  50-100 pages  →  sitewide/template-level
```

Skipping stages = highest-risk move in SEO.

## Scale Gate (programmatic)

```
programmatic-seo-intelligence         ← requires ALL of:
        │
        ├── keyword-research (opportunity sizing + long-tail set)
        ├── topical-authority (cluster architecture for the page-set)
        ├── internal-linking (link plan for the generated pages)
        ├── content-optimizer (per-page template + variable + uniqueness)
        └── ahpra-compliance-reviewer (HARD GATE for dental — blocks suburb-farming)
        │
        ▼
Only after all 5 prerequisites → generate at scale
```

## Execution + Reporting Loop

```
Any specialist skill's recommendations
        │
        ▼
seo-implementation-manager        ← tickets, sprint planning, QA, change log
        │
        ▼
Shipped work
        │
        ▼
seo-reporting-intelligence        ← detects impact, routes new signals back
        │
        ▼  ← detection→routing loop
Signals return to relevant specialist skill
        │
        ▼
Next cycle begins
```

## Agency Lifecycle Wrapping

```
seo-automation-workflow      ← wraps everything above
    (monthly cycle, role assignments, sprint capacity, client comms cadence)
```

## Enforced Ordering — Quick Reference Matrix

| Skill | Requires (must run first) |
|---|---|
| All specialist skills | `seo-client-classifier` |
| `content-optimizer` | `keyword-research-intelligence`, `technical-seo-auditor` |
| `internal-linking-intelligence` | `technical-seo-auditor`, `keyword-research-intelligence` |
| `schema-intelligence` | `technical-seo-auditor` |
| `local-seo-intelligence` | `classifier`, `schema-intelligence` |
| `seo-competitive-intelligence` | `keyword-research-intelligence`, `technical-seo-auditor` |
| `topical-authority-intelligence` | `keyword-research-intelligence`, `seo-competitive-intelligence` |
| `authority-building-intelligence` | `seo-competitive-intelligence`, `technical-seo-auditor` |
| `serp-domination-intelligence` | `keyword-research-intelligence`, `technical-seo-auditor`, `seo-competitive-intelligence` |
| `seo-ai-search-intelligence` | `schema-intelligence`, `content-optimizer` |
| `programmatic-seo-intelligence` | `keyword`, `topical-authority`, `internal-linking`, `content-optimizer`, `ahpra-reviewer` (dental) |
| `content-gap-warfare-intelligence` | `seo-competitive-intelligence`, `keyword-research-intelligence` |
| `seo-forensics-recovery-intelligence` | `classifier`, `technical-seo-auditor` |
| `seo-conversion-intelligence` | `content-optimizer`, `technical-seo-auditor` |
| `seo-experimentation-intelligence` | `content-optimizer` (or the skill producing the variant) |
| `seo-implementation-manager` | Any specialist skill (source of the recommendations) |
| `seo-reporting-intelligence` | Every specialist skill's outputs |
| `ahpra-compliance-reviewer` | Called BY other skills as a hard gate — not standalone |

## Forbidden Sequences

- ❌ Publishing dental content without `ahpra-compliance-reviewer` clearance
- ❌ Fixing a ranking drop without running `seo-forensics-recovery-intelligence` first
- ❌ Sitewide title/meta rollout without `seo-experimentation-intelligence` staged validation
- ❌ Programmatic suburb-page generation on dental without AHPRA gate
- ❌ Content growth work while `technical-seo-auditor` shows P0 crawl/index issues unresolved
- ❌ Skipping `seo-client-classifier` — silently misclassifying pest control as local_business is the documented failure mode this fixes
