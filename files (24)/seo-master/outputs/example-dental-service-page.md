# Implementation-Ready Content File — WORKED EXAMPLE

**Example client:** Warner Lakes Dental (Warner, north Brisbane) — All-on-4 service page

Purpose: show the content team what a filled-in `implementation-ready-content-file.md` looks like for a typical dental engagement. Not shipping content — all values are illustrative.

---

## Section A — Run Metadata

| Field | Value |
|---|---|
| Client | Warner Lakes Dental |
| URL(s) being optimised | https://warnerlakesdental.com.au/all-on-4/ |
| Industry (from classifier v1.4) | dental |
| Expert voice source | main_dentist |
| Expert voice status | captured |
| Compliance layers active | ahpra_compliance_reviewer, australian_consumer_law |
| Skill(s) that produced this deliverable | content-optimizer v3.1, ahpra-compliance-reviewer v1.1 |
| Date generated | 2026-09-15 |
| Reviewer / approver | Dr [Captured Name] + practice manager |

---

## Section B — Existing Content Analysis Summary

| Metric | Value |
|---|---|
| Total sections audited | 12 |
| Sections tagged **Keep** | 2 |
| Sections tagged **Edit** | 3 |
| Sections tagged **Expand** | 2 |
| Sections tagged **Shorten** | 1 |
| Sections tagged **Rewrite** | 2 |
| Sections tagged **Remove** | 1 |
| **New** sections to Create | 3 |
| Search intent alignment | Misaligned — SERP top 5 is commercial-informational hybrid; page is currently pure commercial with no procedure-education content |
| Cannibalisation flags | 1 conflict — /dental-implants/ page competing for "dental implants Warner Brisbane" |
| AHPRA compliance status | 2 critical breaches, 3 needs-review items, 1 invented-claim breach |
| Missing info flags | 0 — all captured |

### Top-Level Findings

1. **H1 contains banned "best" superlative** — critical AHPRA breach. Immediate rewrite required.
2. **Fake testimonial block** with 3 fabricated patient quotes — critical AHPRA + invented-content breach. Remove.
3. **Missing procedure-education section** — SERP winners all have it; blocks AI Overview eligibility.

---

## Section C — Per-Section Implementation Table

| # | Section | Location on page | Current Status | Verdict | Reason | Final Content |
|---|---|---|---|---|---|---|
| 1 | H1 | Above the fold, hero | "Best All-on-4 Dentist Brisbane" | Rewrite | AHPRA banned "best" superlative; missing dentist entity | See Section G.1 |
| 2 | Meta title | `<head>` | "Best All-on-4 Brisbane \| Warner Lakes Dental" | Rewrite | AHPRA banned "best" | "All-on-4 Dental Implants Brisbane \| Warner Lakes Dental" |
| 3 | Meta description | `<head>` | Missing | Create new | Not present in current head | "All-on-4 dental implants at Warner Lakes Dental in north Brisbane. Full-arch tooth replacement with Dr [Captured Name]. Book a consultation." |
| 4 | Hero subhead | Hero | "Painless. Permanent. Guaranteed results." | Rewrite | 3 banned outcome words in one line — critical AHPRA | See Section G.2 |
| 5 | Service overview intro | Section 2 | 180-word generic All-on-4 description | Expand | Thin vs SERP; no dentist voice; missing category-level education | See Section G.3 |
| 6 | Fake testimonial block | Section 3 | "Sarah, 52, said 'Best dentist in Brisbane!'" + 2 more | Remove | Fabricated — no captured source. AHPRA + invented-claim breach. | (removed — flag: request real testimonials with documented patient consent) |
| 7 | Treatment process section | Section 4 | 8-step outline, 40 words | Expand | Thin vs SERP winners' avg 350 words; no dentist voice | Expand to 300-400 words with captured dentist's actual approach. See Section G.4 |
| 8 | Pricing statement | Section 5 | "From $XX,XXX — cheapest in Brisbane!" | Edit | "Cheapest" AHPRA-banned; specific number needs qualification | "From $XX,XXX. Final cost depends on individual clinical needs — please book a consultation for a personalised quote." |
| 9 | Aftercare paragraph | Section 6 | 300 words, generic | Keep | Well-written, category-level, AHPRA-safe | (unchanged) |
| 10 | "Why choose us" | Section 7 | 6 bullets, 2 use "leading" and "world-class" | Edit | 2 banned superlatives; other 4 bullets fine | Replace bullets 2 and 5. New wording in Section G.5 |
| 11 | FAQ block | (missing) | Missing | Create new | SERP winners have it; strong AI Overview + PAA opportunity | See Section F.1 |
| 12 | "What to expect on the day" section | (missing) | Missing | Create new | SERP top-3 all have it; addresses top-of-funnel intent | See Section F.2 |
| 13 | Recovery timeline section | (missing) | Missing | Create new | Missing from page; SERP + PAA data shows high user demand | See Section F.3 |
| 14 | Trust-signal footer | Section 8 | Contains "20 years' experience" (captured), AHPRA reg (captured), MDA insurance (captured) | Keep | All captured and compliant | (unchanged) |
| 15 | Final CTA | Bottom of page | "Book Now! Limited spots!" | Edit | "Limited spots" pressure tactic — AHPRA needs-review | "Book a consultation with Dr [Name] — enquire online or call [phone]" |

---

## Section D — Content to REMOVE

| # | Section | Current Content (verbatim) | Location | Reason |
|---|---|---|---|---|
| 1 | Fake testimonial block | "Sarah, 52, said 'Best dentist in Brisbane!' ★★★★★" + 2 more fabricated quotes | Section 3 | Fabricated — no captured source. Critical AHPRA breach (testimonials on clinical outcomes restricted) + invented-claim breach. Replace only if client supplies real testimonials with documented patient consent. |

---

## Section E — Content to RETAIN (Keep)

| # | Section | Location | Why keep |
|---|---|---|---|
| 1 | Aftercare paragraph | Section 6 | Well-written, category-level information about post-op care, AHPRA-safe, matches SERP depth |
| 2 | Trust-signal footer | Section 8 | Contains captured facts (real years, real AHPRA reg, real MDA insurance) — do not "improve" without checking captured source |

---

## Section F — NEW Content Required

### F.1 — FAQ Block (5 Q&As)

**Where to place:** After the pricing section, before final CTA
**Why needed:** SERP winners have it; strong AI Overview + PAA opportunity
**Final content:**

**Q1: How long does All-on-4 dental implant treatment take from start to finish?**
Most All-on-4 treatments involve initial consultation and planning, surgery on the day of implant placement (typically same-day teeth), and follow-up appointments over the next 3-6 months as the implants integrate with the jawbone. Final permanent teeth are usually fitted after full integration. Individual timelines vary based on clinical assessment. (Source: Australian Dental Association patient information)

**Q2: Am I a candidate for All-on-4 implants?**
Suitability depends on jawbone density, overall dental and general health, and specific clinical assessment. During your consultation with Dr [Captured Name], we assess your case using clinical examination and imaging. Some patients need preparatory treatment before implants can proceed. (Source: category-level clinical information — assessed at consultation)

**Q3: Is All-on-4 painful?**
The procedure is performed under local anaesthetic and sedation options are available. Post-operative discomfort is normal and typically managed with prescribed pain relief. Recovery experience varies by individual. (No outcome guarantees; AHPRA-safe phrasing)

**Q4: What is the difference between All-on-4 and traditional dentures?**
All-on-4 uses four dental implants to secure a full-arch of replacement teeth to the jawbone, offering stability that traditional removable dentures cannot. Traditional dentures rest on the gum. Both have specific indications — Dr [Captured Name] can advise which suits your clinical circumstances. (Source: ADA patient information + captured dentist context)

**Q5: How do I care for All-on-4 implants long-term?**
Daily brushing, interdental cleaning with recommended tools, and regular professional maintenance are essential. Long-term outcomes depend on ongoing oral hygiene and clinical care. Follow-up appointments are typically 6-monthly. (Source: category-level clinical information)

### F.2 — "What to expect on the day of surgery" section

**Where to place:** Between service overview and pricing
**Why needed:** SERP top-3 all have it; addresses top-of-funnel intent
**Final content:**

[300-word section drawn from category-level clinical information + captured dentist's approach; no invented specifics]

### F.3 — Recovery Timeline section

**Where to place:** After the FAQ block
**Why needed:** Missing from page; SERP + PAA data shows high user demand
**Final content:**

[250-word section on typical recovery phases, generic timeframes from ADA / peer-reviewed sources; no invented client-specific numbers]

---

## Section G — Full Rewrite Sections

### G.1 — H1

**Location on page:** Above the fold, hero
**Verdict reason:** AHPRA banned "best" superlative; missing entity clarity; no dentist voice

| Existing | Recommended |
|---|---|
| "Best All-on-4 Dentist Brisbane" | "All-on-4 Dental Implants in Brisbane — with Dr [Captured Name]" |

**Voice notes:** References captured dentist name; positions clinic in Brisbane; removes AHPRA-banned superlative
**Compliance notes:** Complies with AHPRA advertising guidelines — no banned superlatives, no outcome claims, no comparative language
**Source citations:** N/A (H1 factual statement)

### G.2 — Hero subhead

**Location on page:** Below H1 in hero
**Verdict reason:** 3 banned outcome-claim words ("Painless. Permanent. Guaranteed.") — critical AHPRA breach

| Existing | Recommended |
|---|---|
| "Painless. Permanent. Guaranteed results." | "Full-arch dental implant treatment. Local anaesthetic with sedation options. Personalised treatment planning with Dr [Captured Name]." |

**Voice notes:** Descriptive rather than promissory; references clinical reality without outcome guarantees
**Compliance notes:** Removes all three banned outcome-claim words; no guarantee wording

### G.3 — Service overview intro

[Full rewrite showing existing vs recommended — 400-word section]

### G.4 — Treatment process section

[Full rewrite showing existing vs recommended — expand from 40 words to 350 words with captured dentist's actual approach and category-level clinical information]

### G.5 — "Why choose us" bullets 2 and 5

**Location on page:** Section 7
**Verdict reason:** "Leading" and "world-class" — AHPRA-banned superlatives

| Existing | Recommended |
|---|---|
| Bullet 2: "Leading All-on-4 provider in Brisbane" | Bullet 2: "AHPRA-registered dentist with [captured years] years of clinical experience — Dr [Captured Name]" |
| Bullet 5: "World-class facilities and technology" | Bullet 5: "Modern dental facilities in Warner, north Brisbane" |

---

## Section H — Cannibalisation Flags

| # | Conflicting pages | Head term | Verdict | Action |
|---|---|---|---|---|
| 1 | /all-on-4/ vs /dental-implants/ | "dental implants Warner Brisbane" | Differentiate | Retarget /dental-implants/ to broader informational intent about dental implants generally; /all-on-4/ stays commercial for All-on-4 specifically |

---

## Section I — Compliance Sign-off

### AHPRA compliance status

- Critical breaches found: 2 (banned words in H1 + hero subhead)
- Needs-review items: 3 (pricing wording, CTA pressure tactic, 2 "why choose us" bullets)
- Invented practitioner claims detected: 1 (fake testimonial block — Section 6)

| # | Item | Category | Existing wording | Recommended safer wording | Status |
|---|---|---|---|---|---|
| 1 | H1 | Banned superlative | "Best All-on-4 Dentist" | "All-on-4 Dental Implants with Dr [Name]" | Critical |
| 2 | Hero subhead | Outcome claim (banned) | "Painless. Permanent. Guaranteed." | See G.2 | Critical |
| 3 | Fake testimonial block | Invented practitioner claim | 3 fabricated quotes | Remove entirely | Critical |
| 4 | Pricing statement | Comparative claim | "Cheapest in Brisbane" | Remove; individualised quote wording | Needs Review |
| 5 | CTA | Pressure tactic | "Book Now! Limited spots!" | "Book a consultation" | Needs Review |
| 6 | "Why choose us" bullets | Banned superlative | "Leading", "world-class" | See G.5 | Needs Review |

### Final approval note

**This deliverable does not certify compliance.** Practitioner + practice manager sign-off required before publish.

---

## Section J — Missing Info Flags

None. All expert voice source details captured from client website + practitioner bio.

---

## Section K — QA Checklist

- [x] All specific claims trace to captured expert voice source OR cited external OR are category-level generic
- [x] No invented names, credentials, licence numbers, statistics, or case studies
- [ ] AHPRA compliance reviewer pass — 2 critical + 3 needs-review require fix before publish
- [x] Australian Consumer Law pass
- [x] Australian English throughout
- [x] Search intent alignment with SERP top 5 (after implementing F.1, F.2, F.3)
- [ ] Internal linking targets confirmed — awaiting internal-linking-intelligence output
- [ ] Schema markup aligned with content — awaiting schema-intelligence output
- [x] Cannibalisation risk resolved (Section H action)
- [x] Missing info flags — none
- [ ] Redirect requirements — none (URL unchanged)
- [ ] Practitioner + practice manager final sign-off recorded

---

## Section L — Developer / Content Team Handoff Notes

| Item | Notes |
|---|---|
| Implementation order | (1) Remove fake testimonial block immediately (compliance risk). (2) Apply H1, hero subhead, meta title, meta description rewrites next. (3) Apply pricing + CTA edits. (4) Roll out F.1, F.2, F.3 new sections in staged rollout. (5) Update /dental-implants/ page separately (see Section H). |
| Breaking changes | None — URL unchanged, schema unchanged |
| Redirects required | None |
| Asset requirements | None (no new images) |
| Dependencies | Internal linking plan (internal-linking-intelligence output) required before F.1 FAQ ships. Schema audit (schema-intelligence output) required to align Person schema with captured dentist details. |
| Sign-off checkpoints | (1) Practitioner review of all AHPRA-touched sections before publish. (2) Practice manager sign-off. (3) Client account manager sign-off. |

---

**End of worked example.** This is the standard every content-producing skill output must meet. The content team should be able to open this file and act on it with zero guesswork.
