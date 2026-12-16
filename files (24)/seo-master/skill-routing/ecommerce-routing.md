# Ecommerce Routing

When `seo-client-classifier` returns industry = `ecommerce`, the master orchestrator loads this routing.

## Compliance Layer

- Australian Consumer Law — warranty, refund, delivery claim wording
- Age-restricted product regulations where applicable (Club X — adult retail)

No AHPRA. Content-optimizer applies ecommerce industry-rules directly.

## Skill Bundle

| Layer | Skill | Notes |
|---|---|---|
| Entry | seo-client-classifier | Loads `industry-rules/ecommerce.md` in specialists |
| Foundation | technical-seo-auditor | Faceted URL parameters, out-of-stock indexing, product variant canonicals |
| Foundation | keyword-research-intelligence | Category × attribute × modifier matrix |
| Foundation | content-optimizer | Ecommerce industry-rules — PDP depth, FAQ blocks, review integration |
| Foundation | internal-linking-intelligence | Category → subcategory → product architecture |
| Foundation | schema-intelligence | Product + Offer + AggregateRating with self-serving-review safety |
| Authority | topical-authority-intelligence | Buying-guide clusters supporting categories |
| Scale | content-gap-warfare-intelligence | Competitor category coverage + product page gaps |
| Scale | programmatic-seo-intelligence | Attribute-combo category page generation |
| AI | seo-ai-search-intelligence | Product comparison AI queries, "best X for Y" citations |
| Authority | authority-building-intelligence | Publisher + review-site placements, affiliate networks |
| Tactical | serp-domination-intelligence | Head-term category page campaigns |
| Conversion | seo-conversion-intelligence | PDP add-to-cart flow, checkout friction, trust badges |
| Lifecycle | seo-experimentation-intelligence | Watch promotional periods (sales, holidays) confounding tests |
| Lifecycle | seo-implementation-manager | Shopify / WooCommerce / Magento execution nuances |
| Lifecycle | seo-reporting-intelligence | Revenue attribution + category performance + product performance |
| Lifecycle | seo-forensics-recovery-intelligence | Product-review update sensitivity — audit review depth, first-hand experience signals |
| Wrapper | seo-automation-workflow | Ecommerce industry-routing |

## Client Portfolio References

Club X Australia (Shopify, 2000+ SKUs, adult retail).

## Sibling Skills (called by this bundle)

- `clubx-collection-optimisation` — Club X collection page SOP
- `clubx-product-optimisation` — Club X product page SOP
- `clubx-spelling-grammar` — Screaming Frog spelling/grammar cleanup
- `ruby-kane-blog`, `jax-calder-blog`, `kai-sterling-blog`, `clubx-harper-blog` — persona blog writers
