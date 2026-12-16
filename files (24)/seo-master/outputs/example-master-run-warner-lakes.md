# Master Run Final Output — WORKED EXAMPLE

**Example client:** Warner Lakes Dental — All-on-4 service page optimisation

Purpose: show what a completed 17-section master run looks like. All values illustrative. Illustrates the flow from classification → analysis → recommendations → QA → ship deliverable.

---

## Section 1 — Client Classification

| Field | Value |
|---|---|
| Client | Warner Lakes Dental |
| Industry | dental |
| Confidence | high |
| Evidence sources | website, GBP, ABN, user_confirmation |
| Expert voice source type | main_dentist |
| Expert voice status | captured |
| Expert voice source details captured | Dr [Captured Name], AHPRA reg [captured], BDS + relevant qualifications [captured], [captured years] years in practice, [captured specialisations], warnerlakesdental.com.au/about |
| Compliance layers active | ahpra_compliance_reviewer, australian_consumer_law |
| Filename map | dental.md across all specialists |

**Hard stop check:** PASSED — expert voice captured.

---

## Section 2 — Website / Page Analysis

| Field | Value |
|---|---|
| URL audited | https://warnerlakesdental.com.au/all-on-4/ |
| Total pages crawled | 45 (client site) |
| Indexation status | 42 indexed, 2 excluded (noindex correctly applied), 1 with soft 404 (blog draft) |
| Core Web Vitals | LCP 2.1s (pass), INP 180ms (pass), CLS 0.05 (pass) |
| Mobile-friendly status | Pass |
| Crawl issues | 3 total — 1 P1 (broken internal link), 2 P3 (unoptimised image alt) |
| Redirect chains | 0 |
| Schema markup present | Person (correct), MedicalBusiness (correct), Service (missing on this page — flagged) |
| HTTPS + security headers | Pass |

**Priority findings:** No P0 blockers. Service schema missing on target page — action in Section 14.

---

## Section 3 — Existing Content Analysis

| URL | Total sections | Keep | Edit | Expand | Shorten | Rewrite | Remove | Missing |
|---|---|---|---|---|---|---|---|---|
| /all-on-4/ | 12 | 2 | 3 | 2 | 1 | 2 | 1 | 3 |

**Top-level content findings:**

- H1 contains AHPRA-banned "best" superlative — critical breach
- Fake testimonial block with 3 fabricated patient quotes — critical AHPRA + invented-claim breach
- Missing FAQ, "what to expect" and recovery timeline sections — blocks AI Overview eligibility

---

## Section 4 — Search Intent Analysis

| Target keyword | Volume | Intent | SERP top-3 page types | Client page type | Alignment |
|---|---|---|---|---|---|
| all on 4 dental implants brisbane | 480/mo | Commercial-informational hybrid | Service page + procedure education | Pure commercial | Misaligned — expand with informational sections |
| all on 4 cost brisbane | 210/mo | Commercial | Service page with pricing | Service page | Aligned |
| all on 4 recovery time | 170/mo | Informational | Blog / procedure guide | Missing | Missing content opportunity — see Section 13 |

**Verdicts:**
- Aligned: 1
- Misaligned — page-type expand: 1
- SERP feature opportunities: PAA (5 questions), AI Overview (procedure info)

---

## Section 5 — Content Gaps

| Gap type | Count | Priority | Where addressed |
|---|---|---|---|
| Section-level gaps | 3 | P0 | Section F — FAQ, what-to-expect, recovery timeline |
| Entity gaps | 5 | P1 | Section G — rewrites incorporate zirconia framework, ADA guidelines, immediate load context |
| FAQ gaps | 5 questions from PAA | P0 | Section F.1 |
| E-E-A-T gaps | 2 (dentist voice absent from body copy) | P0 | Section G — captured dentist voice integrated |
| Trust-signal gaps | 1 (real credentials not surfaced) | P1 | Section G — footer expanded with captured credentials |
| AI citation gaps | 3 | P1 | Section G + F — extractable Q&A format |

---

## Section 6 — SEO / Content Recommendations

| # | Recommendation | Skill(s) | Impact | Effort | Priority |
|---|---|---|---|---|---|
| 1 | Rewrite H1 to remove "best" + add captured dentist entity | content-optimizer + ahpra | High | Low | P0 |
| 2 | Remove fake testimonial block immediately | content-optimizer + ahpra + no-invention | High | Low | P0 |
| 3 | Add 5-question FAQ block for AI Overview + PAA | seo-ai-search + content-optimizer | High | Medium | P0 |
| 4 | Add "what to expect on the day" section | content-optimizer | Medium | Medium | P1 |
| 5 | Add recovery timeline section | content-optimizer | Medium | Medium | P1 |
| 6 | Consolidate /dental-implants/ cannibalisation | content-optimizer | Medium | Medium | P1 |
| 7 | Expand service intro from 180w to 400w with dentist voice | content-optimizer | Medium | Medium | P1 |

---

## Section 7 — E-E-A-T / Expert Perspective

**Captured:**

| Field | Value |
|---|---|
| Name | Dr [Captured Name] |
| Credentials | BDS + [captured additional qualifications], AHPRA reg [captured], MDA-insured |
| Years experience | [captured number] years |
| Specialisations | [captured — implant dentistry, restorative dentistry] |
| Bio source URL | warnerlakesdental.com.au/about |

**How reflected:**
- H1 references captured name
- Body copy incorporates captured clinical approach
- Trust-signal footer expanded with captured credentials
- No invented case studies or quotes

**External authority (from authority-building-intelligence):**
- 12 backlinks pointing to /all-on-4/ from local directories + 1 real news mention
- Unlinked brand mention opportunity: 4 unlinked mentions on north-Brisbane parenting forums (outreach in progress)

**No-invention verification:** PASSED.

---

## Section 8 — Industry Compliance

| Layer | Status | Critical | Needs review | Action |
|---|---|---|---|---|
| AHPRA | Fail before rewrites | 3 (H1, subhead, fake testimonials) | 3 (pricing, CTA, 2 bullets) | See Section 17 Section I |
| Australian Consumer Law | Fail on pricing wording | 1 (cheapest claim) | 0 | Section 17 Section I |

**Note:** Section 16 (final compliance gate) will reassess after Section 17 rewrites applied.

---

## Section 9 — Required Content Changes

| # | URL | Section | Verdict | Change summary |
|---|---|---|---|---|
| 1 | /all-on-4/ | Meta title | Rewrite | Remove "best" |
| 2 | /all-on-4/ | Meta description | Create new | Missing entirely |
| 3 | /all-on-4/ | Service intro | Expand | 180w → 400w with captured voice |
| 4 | /all-on-4/ | Treatment process | Expand | 40w → 350w with cited category info |
| 5 | /all-on-4/ | Pricing | Edit | Remove "cheapest" + reword |
| 6 | /all-on-4/ | Why choose us bullets 2, 5 | Edit | Remove "leading" and "world-class" |
| 7 | /all-on-4/ | Final CTA | Edit | Remove "limited spots" |
| 8 | /all-on-4/ | Aftercare | Keep | Well-written, compliant |
| 9 | /all-on-4/ | Trust-signal footer | Keep | Captured facts already present |

---

## Section 10 — New Content Requirements

| # | New content | Placement | Word count | Why needed |
|---|---|---|---|---|
| 1 | FAQ block (5 Q&As) | After pricing, before final CTA | 300-400 | AI Overview + PAA |
| 2 | "What to expect on the day" section | Between overview and pricing | 300 | SERP top-3 have it |
| 3 | Recovery timeline section | After FAQ | 250 | PAA + user demand |

---

## Section 11 — Content to Remove

| # | Content | Location | Why remove |
|---|---|---|---|
| 1 | Fake testimonial block (3 fabricated quotes) | Section 3 | Fabricated — AHPRA + invented-claim breach |

---

## Section 12 — Full Rewritten Content

| # | Section | Before | After | Why |
|---|---|---|---|---|
| 1 | H1 | 4 words | 8 words | AHPRA + entity + voice |
| 2 | Hero subhead | 5 words | 22 words | 3 banned words → descriptive |

Full side-by-side in Section 17 Section G.

---

## Section 13 — FAQs / Supporting Content

- FAQ block: 5 Q&As, 40-60 words each, category-level with cited sources (ADA patient info, category clinical info)
- "What to expect": 300 words, cites ADA + captured dentist approach
- Recovery timeline: 250 words, category-level from peer-reviewed sources
- All content extractable-format optimised for AI Overview

---

## Section 14 — Internal Linking Recommendations

| Change type | Count |
|---|---|
| Links to add (to /all-on-4/) | 6 (from 3 blog posts + 2 supporting service pages + homepage) |
| Links to remove | 0 |
| Anchor text changes | 2 (over-optimised exact-match anchors diversified) |
| Money-page support | /all-on-4/ now receives 9 internal links (was 3) |
| Orphan resolution | 1 orphan post now links here |
| Schema addition | Service schema markup + FAQPage schema (for FAQ block) |

---

## Section 15 — Final QA (16-item)

| # | QA item | Status | Evidence |
|---|---|---|---|
| 1 | Accuracy | PASS | All specific claims traced to captured source (dentist name, credentials, years, specialisations) OR cited external (ADA, peer-reviewed) |
| 2 | Search intent | PASS | Page now hybrid commercial-informational per SERP top-5 |
| 3 | Content quality (depth) | PASS | Depth score 78/100, word count within SERP band |
| 4 | Originality | PASS | Not applicable — single page, not programmatic run |
| 5 | Readability | PASS | Flesch 65 (general public band), sections <300w, headers every 200w |
| 6 | Brand alignment | PASS | Voice consistent with existing WLD blog posts |
| 7 | Expert voice | PASS | All expert references trace to captured source; captured dentist approach reflected in body |
| 8 | SEO fundamentals | PASS | Meta title 58 chars, meta description 155 chars, H1 present, hierarchy correct, Service + FAQPage schema added, target keyword coverage confirmed |
| 9 | Internal linking | PASS | 9 internal links to money page (up from 3), anchor variety maintained, no orphans |
| 10 | Cannibalisation | PASS | /dental-implants/ page differentiated to informational intent |
| 11 | Compliance | PASS (preview) | AHPRA reviewer preview clear on all body content; Section 16 final gate to confirm |
| 12 | No unsupported claims | PASS | Zero invented claims — fake testimonial block removed; all specifics traced |
| 13 | No AI-generic language | PASS | No AI-tell patterns detected; captured voice distinct |
| 14 | No repetition | PASS | Every section adds distinct information |
| 15 | No over-optimisation | PASS | Keyword density 1.8%, semantic variety present, anchor distribution healthy |
| 16 | Implementation-readiness | PASS | Section 17 file complete with all 12 sub-sections |

**Result: 16/16 PASS.** Ready for Section 16 final gate.

---

## Section 16 — Compliance QA (final gate)

| Category | Status | Blocking |
|---|---|---|
| Banned/restricted words | PASS after rewrites | N |
| Unsupported outcome claims | PASS | N |
| Testimonials & reviews | PASS (fake block removed) | N |
| Before/after imagery | N/A (none on page) | N |
| Pricing & offers | PASS after rewrites | N |
| Risk & recovery info | PASS (new sections include appropriate context) | N |
| Practitioner titles & qualifications | PASS (captured only) | N |
| Cosmetic procedure advertising | PASS | N |
| Patient privacy & consent | PASS (no identifiable patient references) | N |
| Invented practitioner claims (v1.1) | PASS | N |

**Final approval:** Awaiting practitioner + practice manager sign-off. This master run does not certify legal compliance.

---

## Section 17 — Final Implementation-Ready Content File

**See:** `outputs/example-dental-service-page.md` (the 12-section ship deliverable for Warner Lakes Dental All-on-4)

This is the file the content/dev team receives and implements. Sections 1-16 above justify every recommendation in it.

---

## Sign-off log

| Role | Name | Date | Status |
|---|---|---|---|
| SEO manager (OSDM) | [Onestop team lead] | 2026-09-15 | Reviewed |
| Content lead (OSDM) | [Team member] | 2026-09-15 | Reviewed |
| Compliance reviewer | [Team member using ahpra-compliance-reviewer v1.1] | 2026-09-15 | Reviewed |
| Practitioner | Dr [Captured Name] | Awaiting | Pending |
| Practice manager | [Name] | Awaiting | Pending |
| Client account manager | [OSDM AM] | 2026-09-15 | Reviewed |
| Developer / content team | [WLD team] | Pending | Awaiting handoff after practitioner sign-off |

---

**End of worked example.**
