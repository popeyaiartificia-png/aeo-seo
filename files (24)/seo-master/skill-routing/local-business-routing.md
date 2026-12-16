# Local Business / Trades Routing

When `seo-client-classifier` returns industry = `local_business` or `trades`, the master orchestrator loads this routing.

## Compliance Layer

- **Trades:** state licensing (VBA, QBCC, NSW Fair Trading), industry associations (Master Builders, Master Plumbers)
- **Australian Consumer Law** — quote wording, guarantee claims
- No AHPRA gate

## Skill Bundle

| Layer | Skill | Notes |
|---|---|---|
| Entry | seo-client-classifier | Loads `industry-rules/local-business.md` or `industry-rules/trades.md` |
| Foundation | technical-seo-auditor | GBP embed CWV impact, click-to-call phone number consistency |
| Foundation | keyword-research-intelligence | "Near me" queries, service × suburb matrix |
| Foundation | content-optimizer | Local proof, service area clarity, contact prominence |
| Foundation | internal-linking-intelligence | Service ↔ location page bi-directional linking |
| Foundation | schema-intelligence | LocalBusiness / HomeAndConstructionBusiness subtypes, areaServed, licence numbers |
| Local | local-seo-intelligence | GBP as primary channel, citations, review acquisition |
| Authority | topical-authority-intelligence | Service pillar + suburb supporting pattern |
| Scale | programmatic-seo-intelligence | Suburb page rollout for service-area coverage |
| AI | seo-ai-search-intelligence | Perplexity "near me + service" queries (Google AI Overview less common for hyper-local) |
| Authority | authority-building-intelligence | Council preferred-supplier lists, industry-body memberships |
| Conversion | seo-conversion-intelligence | Call vs form vs quote choice depends on service value — trades skew call-first |
| Lifecycle | seo-experimentation-intelligence | Map-pack changes and organic changes can move independently — measure both |
| Lifecycle | seo-implementation-manager | Standard execution |
| Lifecycle | seo-reporting-intelligence | Local-business industry-rules — call/quote/form tracking + GBP performance |
| Lifecycle | seo-forensics-recovery-intelligence | Standard reactive coverage |
| Wrapper | seo-automation-workflow | Local-business industry-routing |

## Client Portfolio References

Auto Mover Australia (route pages).

## Sibling Skills (called by this bundle)

- `car-transport-page-seo` — Auto Mover route page SEO SOP
