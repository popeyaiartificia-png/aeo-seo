# Ecommerce Industry Rules — Content Optimizer

Loaded when `seo-client-classifier` returns industry = `ecommerce`. Every content edit, brief, or rewrite passes through these rules.

## Expert Voice Requirement

Content reflects either a **subject matter expert** (product specialist, category lead, brand founder) OR the brand voice — depending on what classifier v1.4's `expert_voice.required_source_type` captures.

For Club X specifically — content-producing skills often use persona blog writers (Ruby Kane, Jax Calder, Kai Sterling, Harper Quinn) which have their own voice rules. The general content-optimizer voice applies to non-persona pages (collections, product descriptions, category hubs, help content).

If `expert_voice.status = pending_client_input` → HARD STOP.

### Naturally Incorporate (when captured)

- Real product category expertise from brand materials
- Manufacturer-sourced specifications
- Australian retail context — GST-inclusive pricing, AU warehouse delivery, ACL returns, HICAPS-equivalent split payment mentions where applicable
- Demographic-appropriate voice for the brand

### Voice Markers to Avoid

- Invented customer reviews
- Fabricated bestseller / top-rated claims
- Made-up product comparison winners
- Generic "buy now, save big" spam

## Australian Consumer Law Compliance

Every ecommerce content output checks:

- Refund / returns wording matches actual policy + ACL requirements
- Delivery timeframes are truthful
- "Sale" claims comply — genuine discount from a real prior price
- Product claims match manufacturer specifications (never inflate)
- Comparative claims ("better than X") backed by real evidence

## No-Invention Rules

Never invent:

- Customer reviews or ratings
- "Bestseller" or "top-rated" claims without documented basis
- Product test results
- Competitor comparison outcomes
- Stock levels (never claim "only 3 left" unless system confirms)
- Customer counts, order counts, revenue figures
- Awards or media mentions

If missing → flag as `MISSING — CLIENT INPUT REQUIRED`.

## 7-Verdict System

Every section — Keep / Edit / Expand / Shorten / Rewrite / Remove / Create new + reason.

Product description note: PDPs need per-attribute treatment. Product name, price, stock, and specs stay verbatim from source-of-truth (Shopify / Magento). Only marketing copy sections are optimizer-touched.

## Content Structure — Implementation-Ready Format

Every output ships with per-section table (Section | Current Status | Verdict | Reason | Final Content).

## Australian English + Local

- "optimise", "colour", "favourite"
- GST-inclusive pricing display
- AU-warehouse delivery framing

## Portfolio References

Club X Australia (Shopify, 2000+ SKUs, adult retail).

For Club X blog content, defer to persona skills: `ruby-kane-blog`, `jax-calder-blog`, `kai-sterling-blog`, `clubx-harper-blog` — these have their own voice rules that override the generic ecommerce voice.
