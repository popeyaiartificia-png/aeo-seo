# Agency SEO Playbook — reference

## 1. Industries

Pick from evidence on the client's own site first. Low confidence → ask the user. `other` is allowed; then ask who the expert is.

| Key | Typical triggers on the site | Expert voice | Notes |
|---|---|---|---|
| `dental` | dentist, implants, aligners, root canal, whitening, orthodontics | Main dentist (registration no. from the official register) | YMYL; healthcare advertising rules apply |
| `healthcare` | clinic, physiotherapy, dermatology, IVF, diagnostics | Main practitioner | YMYL; healthcare advertising rules apply |
| `manufacturer` | manufacturer, factory, exporter, dealers/distributors, catalogue, SKU, specs, tiles, sanitaryware, building materials | Product/technical head or founder | B2B + B2C; dealer locator; product specs and certificates are the proof |
| `ecommerce` | cart, checkout, shop, collections, products, free shipping | Category lead or brand voice | Faceted URLs, variants, out-of-stock handling |
| `local_business` | single/multi location service, "near me", bookings | Owner or manager | GBP + location pages |
| `trades` | electrician, plumber, builder, installer, waterproofing | Lead tradesperson (licence from the issuing body) | Licence display, guarantee wording |
| `pest_control` | termite, pest, fumigation, rodent | Lead technician | Chemical/product claims need label evidence |
| `saas` | pricing plans, free trial, integrations, API, dashboard | Product specialist or brand voice | Use-case and comparison pages |
| `other` | none of the above | Ask | Default compliance only |

Industry changes which rules load, not the method. The OSDM source has deep Australian packs for dental and pest control; adapt
them only for Australian clients.

## 2. Compliance packs (by country, then industry)

Always on, every country: no invented facts (SKILL.md), no fake reviews or self-serving review stars, no unprovable "best / No.1 /
cheapest / guaranteed", competitor comparisons must be accurate and sourced.

### India (Papermark default market)
Verify the current version of each before relying on it; this list is a starting point, not legal advice.
- **All industries:** Consumer Protection Act 2019 and the CCPA Guidelines for Prevention of Misleading Advertisements (2022);
  ASCI Code for Self-Regulation of Advertising Content (incl. influencer disclosure). Superlatives and comparisons need proof the
  client can show.
- **Health (dental, healthcare):** professional-conduct rules for doctors (NMC/IMC regulations) and dentists (DCI Code of Ethics)
  restrict self-promotion by practitioners; Drugs and Magic Remedies (Objectionable Advertisements) Act 1954 bans cure claims for
  listed conditions. No guaranteed outcomes, no before/after without documented consent, no patient testimonials about outcomes.
- **Manufacturer / ecommerce:** standards and certifications (BIS, ISO, CE, green-building ratings) only with the certificate or
  test report on file; specs must match the product's spec sheet; prices with taxes as shown on the site.

### Australia (from OSDM, keep for AU clients only)
- **Dental/healthcare:** AHPRA + National Law advertising (s133). Flag: best, leading, top, premier, expert, specialist (unless on
  the specialist register), painless, risk-free, guaranteed, permanent, cheapest, world-class, state-of-the-art, act now / limited
  time, cure. No outcome testimonials, restricted before/after, "from $X" pricing needs context, free-consult offers can be
  inducements. Therapeutic Goods Act for products.
- **Pest control:** APVMA label rules, AS 3660.1 (termite), state licensing, Australian Consumer Law guarantees.
- **Trades:** state licensing (VBA, QBCC, NSW Fair Trading), ACL guarantee wording.
- **Ecommerce/SaaS/local:** Australian Consumer Law; Privacy Act for SaaS.

### Other countries
Ask the user which rules apply and record them in `context.json` → `compliance_gates` before writing any content.

## 3. QA — 16 items (all must PASS; record evidence in the QA sheet)

| # | Item | PASS when |
|---|---|---|
| 1 | Accuracy | 100% of specific claims trace to the client's material, the catalog, or a cited primary source; zero invented facts |
| 2 | Search intent | Page type matches the SERP top-5 majority, or a documented reason to differ |
| 3 | Depth vs SERP | Word count within ±25% of the top-5 median; major SERP sections covered; no high-priority entity gap left |
| 4 | Originality | No shared block >50 words across sibling pages (except intended legal text); first screen ≥40% unique on scale pages |
| 5 | Readability | No paragraph >6 sentences; no section >400 words without a subhead, list or table |
| 6 | Brand voice | Three random paragraphs all sound like the client's existing voice; no tone drift |
| 7 | Expert voice | Every expert reference traces to the captured source; status handled per preflight |
| 8 | SEO fundamentals | Title ≤60, description 150–160, one H1, clean headings, alt text, canonical, schema validates in Rich Results Test |
| 9 | Internal linking | Money page has its link quota, no orphans, anchors varied |
| 10 | Cannibalisation | No two pages target the same query; each conflict resolved (consolidate / differentiate / 301) |
| 11 | Compliance | Pack from §2 passes, no open critical flags |
| 12 | Unsupported claims | Zero unverified specific claims, zero invented people, quotes or outcomes |
| 13 | No AI-generic language | No filler openers, empty superlatives or stock phrases; the page says something only this client could say |
| 14 | No repetition | Each section adds new information; FAQs don't repeat the body |
| 15 | No over-optimisation | Keyword use reads naturally; semantic variety; anchors not exact-match heavy |
| 16 | Implementation-ready | Every section has a verdict, no "TBD", developer notes say where each change goes |

Any FAIL goes back to the module that produced it; it does not ship.

## 4. Pages at scale (10+ from one template)

Build only when all are true: each page has real data of its own (local proof, product attributes, price, stock, case); the client
really serves each location or sells each combination; total demand across the set is worth it (OSDM rule of thumb ≥500 searches/mo);
the site's crawl/indexing is healthy. Gates in order: cannibalisation check → uniqueness (QA #4) → quality score → human review of a
sample → publish in batches → watch indexing for 30 days. Never build pages where only the keyword in the title changes.

## 5. Schema notes

Use JSON-LD from real data only (Organization, LocalBusiness/subtype, Product + Offer, BreadcrumbList, Article, Person for real
authors). HowTo rich results were retired in 2023; FAQ rich results are restricted. Keep FAQ markup only where it helps AI extraction,
and say so. Check current eligibility in Google's Search Gallery before promising any rich result; the OSDM pack's dated claims
(e.g. "FAQPage fully retired 7 May 2026") were not verified in this review.

## 6. Tools

OSDM assumed Ahrefs, GSC, GA4, Screaming Frog, AWR and Windsor.ai connectors. Use whatever this project has connected in Papermark
Setup (GSC, GA4, rank data, crawl) and say which source each number came from. A number with no source is left out.
