# Pest Control Routing

When `seo-client-classifier` returns industry = `pest_control`, the master orchestrator loads this routing.

## Mandatory Compliance Layer

- **APVMA** — chemical label registration must match on-page claims
- **Australian Standard 3660.1** (termite management) referenced in termite pages
- **Australian Consumer Law** — guarantee wording, warranty claims
- **State licensing** — technician licence + registered pest management technician

No AHPRA gate (unlike dental). Content-optimizer applies pest-control industry-rules directly.

## Skill Bundle

| Layer | Skill | Notes |
|---|---|---|
| Entry | seo-client-classifier | Loads `industry-rules/pest-control.md` in specialists (86 triggers) |
| Foundation | technical-seo-auditor | Indexation-critical — 30-50 suburb pages per service create index bloat risk |
| Foundation | keyword-research-intelligence | Heavy long-tail (suburb × pest × service matrix), termite-cost city variants |
| Foundation | content-optimizer | Pest-control industry-rules, APVMA-compliant claim wording |
| Foundation | internal-linking-intelligence | Service ↔ suburb bi-directional matrix (critical) |
| Foundation | schema-intelligence | PestControlService + HomeAndConstructionBusiness, areaServed enumeration of suburbs |
| Local | local-seo-intelligence | Melbourne metro / Sydney / Brisbane suburb coverage |
| Authority | topical-authority-intelligence | Pest species clusters (termite, ant, cockroach, rodent, spider, bird, bee-wasp, bedbug) |
| Scale | programmatic-seo-intelligence | 30-50 suburb pages per service — the flagship pest control scale pattern |
| AI | seo-ai-search-intelligence | Long-tail termite queries dominate AI Overview appearances |
| Authority | authority-building-intelligence | AEPMA + industry-body citations, APVMA registration numbers, technician certifications |
| Tactical | serp-domination-intelligence | Per-suburb top-3 campaigns for high-value services |
| Conversion | seo-conversion-intelligence | Call-first CTA discipline, 60-min response promise, AEPMA badge near CTA |
| Lifecycle | seo-experimentation-intelligence | Seasonal effects confound tests — control for termite spring surge, cockroach summer |
| Lifecycle | seo-implementation-manager | Large page-set rollout coordination |
| Lifecycle | seo-reporting-intelligence | Pest-control reporting with seasonality overlay + suburb-page performance table |
| Lifecycle | seo-forensics-recovery-intelligence | Seasonal overlay before attributing to algorithm |
| Wrapper | seo-automation-workflow | Pest-control industry-routing, seasonal campaign cadence |

## Client Portfolio References

Orbit Pest Control Melbourne (35+ services, 45+ suburbs), Tom's Pest Control Melbourne, Dawson's Pest Control (dawsonspest.com.au), BugFree Pest Control Melbourne.

## Sibling Skills (called by this bundle)

- `orbit-service-page-content` — Orbit-specific service page writer
- `bugfree-suburb-page` — BugFree-specific suburb page workflow
- `termite-cost-city-analysis` — termite cost city page workflow
- `pest-control-seo-master` — pest control service-page master
- `pest-control-blog-writer` — pest control blog authoring
