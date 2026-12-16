---
name: agency-seo-playbook
description: "Agency SEO playbook for Papermark projects, condensed from the OSDM v4.5 stack (27 skills). Runs one client project at a time: classify the business, load its context and product catalog, run the Papermark module the task needs (Keywords, Technical, On-Page/Content, Link Intel, Backlinks, Google Business, AI search), pass a compliance and 16-item QA gate, and write everything into that project's own workbook (one sheet per module). Use for any client SEO audit, strategy, page rewrite, product-page work, monthly cycle or recovery job in Papermark."
---

# Agency SEO Playbook (Papermark)

Source: OSDM SEO Stack v4.5, reviewed 2026-12-16. Kept: the rules that carry real judgment (evidence-first classification,
no-invention, 7-verdict page rewrites, P0–P3 scoring, 16-item QA, regression watches). Dropped: the 500+ placeholder engine files,
Australian-only assumptions as defaults, and the source agency's client data. Full detail on industries, compliance packs and QA
thresholds: [reference.md](reference.md).

## Rule 0: one project at a time

Every run names exactly one Papermark project. Its files live in `papermark-growth-os/data/projects/<project-slug>/` (git-ignored):

| File | What it holds |
|---|---|
| `context.json` | Client facts: identity, industry, country, compliance layers, expert voice, brand voice, services, **products**, excluded services, regression watches |
| `workbook.json` | Every row of work, keyed by sheet name (see "Sheets") |
| `<slug>-seo-workbook.xlsx` | Built from `workbook.json` by `node .claude/skills/agency-seo-playbook/workbook.js data/projects/<slug>` |
| `deliverables/YYYY-MM-DD-<page>.md` | Implementation-ready page files |

Never read or write another project's folder in the same run. Never carry facts from one client to another. Memory of past
sessions is supporting context only, never evidence.

## Preflight (every run, in order)

1. **Locate the project.** Ask for the project name or domain if not given. Create the folder and an empty `context.json` + `workbook.json` if new.
2. **Classify from current evidence** (website, GBP, official listings, what the user says now). Set `industry`, `business_model`,
   `country`, confidence. Triggers and industry keys: reference.md §1. If confidence is low, ask; do not guess.
3. **Capture the expert voice**: the real person whose expertise the content reflects (main dentist, lead technician, founder, product
   specialist) with the source URL. Status = `captured` / `partial` / `pending_client_input` / `generic_brand_voice_only`.
   Content work stops while status is `partial` or `pending_client_input` unless the user picks brand voice only.
4. **Load compliance layers for the client's country and industry** (reference.md §2). Never apply Australian AHPRA rules to an Indian
   clinic, or any healthcare rule to a non-healthcare client.
5. **Load the product/service catalog** (next section). Pages, keywords and content must map to real catalog rows.
6. **Read regression watches** in `context.json` and the Decisions sheet. Nothing on that list may reappear.
7. **Detect the goal and pick the module(s)** (Modules table). State the plan in two lines before doing the work.

## Products and services (the catalog)

`context.json` → `products[]` and `services[]`; mirrored to the **Products** sheet. One row per product or service:

`Name · Type (product|service) · Category · Product URL · Status (active|discontinued|coming soon) · Focus keyword · Key specs ·
Price shown on site · Proof (certificates, test reports, awards, each with source) · Source · Notes`

How to fill it, best source first:
1. The client's own catalog or price list (xlsx/csv the user drops in). Map their columns to the ones above, keep their names.
2. The site: sitemap product/service URLs, then each page's H1, specs table and price. Source = the URL.
3. Shopify / WooCommerce product export when the user provides one.

Rules: no row without a source. Never invent specs, prices, certifications or stock. Services the client does **not** offer go in
`excluded` and get no content. A discontinued product keeps its row (redirect decision lives in Technical). Every keyword cluster,
content-plan row and page fix names the catalog row it serves, so work stays tied to what the client actually sells.

## Modules (mapped to Papermark)

| Papermark module | Do this | Sheet(s) | OSDM skills merged in |
|---|---|---|---|
| Keywords & Ranks | Seed from catalog → volume/difficulty → intent from the live SERP → cannibalisation check → clusters (1 pillar + supporting) → GSC page-2 and CTR-outlier mining → FAQ/question keywords | Keywords, Competitors | keyword-research, serp-domination, competitive |
| Technical SEO | Crawl + GSC + one more source, never one alone. Crawlability, indexation, canonicals, CWV (LCP ≤2.5s, INP ≤200ms, CLS ≤0.1; INP replaced FID 12 Mar 2024), redirects, rendering, sitemaps, hreflang, schema errors. Root-cause each: origin, blast radius (URL/template/site), fix owner. Migrations get a pre/post checklist. | Technical | technical-seo-auditor, schema, forensics-recovery |
| On-Page Intel / Page Checklist / Content Studio | Page work uses the **7-verdict** method (below). New content from gaps vs the top 3–5 SERP winners: sections, entities, FAQs, comparisons, trust signals, freshness. Product/category pages: unique intro, specs table, use cases, FAQs, Product schema from real data. | Page fixes, Content plan | content-optimizer, content-gap, topical-authority, content-production, conversion |
| Link Intel | Money pages ≤2 clicks from home with ≥5 relevant internal links; no orphans; pillar ↔ supporting both ways; varied, descriptive anchors; links never point two pages at one query. | Internal links | internal-linking |
| Backlinks | Gap vs competitors, keep only relevant and legitimate sources, unlinked-mention recovery, digital PR from real data, citations. Toxic links: Keep / Removal request / Disavow, never auto-disavow. No paid or PBN links. | Backlinks | authority-building |
| Google Business | GBP categories, services/products from the catalog, hours, photos, posts, Q&A, review replies, NAP identical to site and citations, local pages only where the client really operates. | Local & GBP | local-seo |
| AI search (AI Answer Tracking) | Hand off to the existing skills: **ai-citation-strategist** (20–40 prompt audit + fix pack), **ai-visibility-finder** (full audit), **ai-citation-intelligence-tracker** (1,000+ question bank). Here, only add: robots.txt/llms.txt access for AI crawlers, question-first H2s with ≤50-word direct answers, entity consistency (sameAs, NAP). | AI search | seo-ai-search |
| Tasks & Board | Every finding becomes one task row (Output standard). | Tasks | implementation-manager, automation-workflow |
| Reports | Monthly: what shipped, what moved (rank, clicks, leads, AI citations), what's next and why. Measured vs inferred kept apart. | (all) | reporting, growth-loop |

Scale pages (10+ from one template: city, product × attribute, comparison) only when every page has real data of its own; gates
in reference.md §4. Experiments: one variable per page, baseline first, wait 14–28 days, record win/lose/inconclusive in Decisions.

## 7-verdict page method

Verdict before edit. Every section of the page gets one row in **Page fixes**:

`URL · Section · Location · Current (verbatim or "Missing") · Verdict · Reason · Final content · Source`

Verdicts: **Keep** (accurate, on-voice, matches intent) · **Edit** (one small fix) · **Expand** (thin vs SERP; add category-level depth,
never invented detail) · **Shorten** · **Rewrite** · **Remove** (invented, non-compliant, duplicate, outdated, cannibalising) ·
**Create new** (SERP winners have it or the intent needs it). Meta title ≤60 chars, description 150–160.

Deliverable file `deliverables/YYYY-MM-DD-<page>.md`, in this order: run metadata · summary (verdict counts, top 3 findings, intent
alignment) · per-section table · remove list · new sections · full rewrites (old vs new) · cannibalisation flags · compliance sign-off ·
missing info · QA result · developer/content handoff notes. No "TBD" in final content.

## No-invention rules (hard)

Never invent: names, credentials, licence or registration numbers, years of experience, quotes, testimonials, case studies, patient or
customer counts, success rates, prices, specs, certifications, awards, service areas, response times, warranties, stock.
When something is missing: write around it with category-level facts from a cited primary source, add a row to **Missing info**
(field, why it is needed, question for the client), and leave the claim out until answered. AI-search results: record only answers
actually observed; label everything else "inferred".

## Priority and output standard

Priority: **P0** blocks publish/launch · **P1** this sprint · **P2** next sprint · **P3** backlog. Score on business impact, ranking
impact, blast radius, effort, urgency. Rank by business impact, not vanity metrics.

Every finding (Tasks sheet): `Finding · Evidence · Business impact · Priority · Papermark module · Owner (team) · Steps · Verification
(how and when: day 1/7/30) · Status`. A finding without evidence is not a finding.

## Gates before anything ships

1. **Compliance** for the client's country + industry (reference.md §2). Critical flags block.
2. **QA, 16 items, all PASS** (reference.md §3): accuracy, search intent, depth vs SERP, originality, readability, brand voice, expert
   voice, SEO fundamentals, internal linking, cannibalisation resolved, compliance, unsupported claims, no AI-generic language, no
   repetition, no over-optimisation, implementation-ready. Record each in the **QA** sheet with evidence.
3. **Decision log**: strategic decisions and anything removed for cause go to **Decisions**; things that must never come back also go
   to `context.json` → `regression_watches`.

## Sheets (one workbook per project)

`Context · Products · Keywords · Competitors · Technical · Page fixes · Content plan · Internal links · Backlinks · Local & GBP ·
AI search · Tasks · QA · Missing info · Decisions`. Column lists are in `workbook.js` (`SHEETS`). Write rows into `workbook.json` as
`{"Sheet name": [{column: value}, ...]}` and rebuild the xlsx after each run:

```
node .claude/skills/agency-seo-playbook/workbook.js data/projects/<slug>
```

Unknown columns are kept (added at the end); missing sheets come out empty with headers, so the file always has the same tabs.

## Load the results into Papermark

- **Keywords + competitors:** Onboarding → keyword sheet upload → choose `<slug>-seo-workbook.xlsx`. Papermark reads only the
  Keywords and Competitors tabs (Parent keyword, Child keyword, Target URL, Volume, Intent; Competitor domain).
- **Product catalog:** Onboarding → Brand profile → Products, markets & positioning → **Import Excel / CSV** → choose the same
  workbook (only its Products tab is read; rows merge by name). It is saved as `S.profile.catalog` on launch, and the active rows
  become the profile's services list and the [PRODUCTS / SERVICES] prompt fill. A client's own price list can be imported the same way.
- **Business profile:** copy Context into Onboarding (description, USP, audience).
- **AI-search evidence:** `research_data.json` via AI Answer Tracking → Import AI citation research (see the three AI skills).
- **Tasks:** create them from the Tasks sheet in the matching module's command box, one module at a time.

**Stack version**: condensed from OSDM v4.5 (2026-09-17) on 2026-12-16 for Papermark Growth OS.
