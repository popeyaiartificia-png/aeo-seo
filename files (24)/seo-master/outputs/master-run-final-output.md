# Master Run Final Output — 17-Section Template

**This is the canonical wrapper for every full master run in the OSDM stack.**

When `seo-master` orchestrates a complete engagement — audit, strategy, recovery, or content build — the final deliverable follows this 17-section structure. Every section is populated by one or more specialist skills. The 17th section is the implementation-ready content file (from `outputs/implementation-ready-content-file.md`), which is the ship-ready deliverable for the developer/content team.

Sections 1-16 are the **analytical scaffolding** that justifies the recommendations in section 17. The client, practitioner, or account manager reads sections 1-16 to understand the "why"; the content/dev team reads section 17 to know the "what" and "where."

---

## Section 1 — Client Classification

**Produced by:** `seo-client-classifier` v1.4

| Field | Value |
|---|---|
| Client | [Client name] |
| Industry | [dental / healthcare / pest_control / trades / ecommerce / local_business / saas / other] |
| Confidence | [high / medium / low] |
| Evidence sources | [website / GBP / LinkedIn / ABN / user_confirmation] |
| Expert voice source type | [main_dentist / lead_technician / lead_tradesperson / subject_matter_expert / business_owner_or_manager] |
| Expert voice status | [captured / partial / pending_client_input / generic_brand_voice_only] |
| Expert voice source details captured | [name / credentials / years_experience / specialisations / bio_source_url] |
| Compliance layers active | [ahpra_compliance_reviewer, apvma_label_rules, australian_consumer_law, etc.] |
| Filename map (specialists) | [industry.md across all specialist skills] |

**Hard stop check:** If expert voice status is `pending_client_input`, the master run pauses here and returns a client-input request. No downstream sections proceed until resolved.

---

## Section 2 — Website / Page Analysis

**Produced by:** `technical-seo-auditor`

| Field | Value |
|---|---|
| URL(s) audited | [list] |
| Total pages crawled | [N] |
| Indexation status | [N indexed / N excluded / N with issues] |
| Core Web Vitals | [LCP / INP / CLS per URL — pass/fail per Google threshold] |
| Mobile-friendly status | [pass/fail with issues listed] |
| Crawl issues | [N — priority-tagged P0/P1/P2/P3] |
| Redirect chains / loops | [N found] |
| Schema markup present | [list of types found + errors] |
| HTTPS + security headers | [pass/fail] |

**Priority findings (P0):** Any P0 technical issue blocks content changes until resolved.

---

## Section 3 — Existing Content Analysis

**Produced by:** `content-optimizer` v3.2 (existing-page-optimisation workflow)

Summary of what the current content contains, per section, per URL:

| URL | Total sections | Sections tagged Keep | Edit | Expand | Shorten | Rewrite | Remove | Missing |
|---|---|---|---|---|---|---|---|---|
| /page-a/ | [N] | [N] | [N] | [N] | [N] | [N] | [N] | [N] |

**Top-level content findings:**

- [Finding 1]
- [Finding 2]
- [Finding 3]

Full per-section detail flows into Section 17 (implementation-ready file).

---

## Section 4 — Search Intent Analysis

**Produced by:** `keyword-research-intelligence` + `serp-domination-intelligence`

| Target keyword | Monthly search volume | Intent type | SERP top-3 page types | Client page type | Alignment |
|---|---|---|---|---|---|
| [keyword] | [volume] | [informational / commercial / transactional / navigational] | [service page / blog / comparison / hub] | [current page type] | [aligned / misaligned — with rewrite recommendation] |

**Intent alignment verdicts:**

- Aligned: [N keywords]
- Misaligned — page-type rewrite needed: [N keywords]
- SERP feature opportunities (PAA, AI Overview, video): [N]

---

## Section 5 — Content Gaps

**Produced by:** `content-gap-warfare-intelligence` v4.1

Gaps identified against top 3-5 SERP winners:

| Gap type | Count | Priority | Where addressed in Section 17 |
|---|---|---|---|
| Section-level gaps | [N] | P0/P1/P2 | [Section F — new content required] |
| Entity gaps | [N] | | [Section G — full rewrites incorporate captured entities] |
| FAQ gaps | [N] | | [Section F.1 — FAQ block] |
| Comparison content gaps | [N] | | [Section F — new comparison content] |
| E-E-A-T gaps | [N] | | [Section G — voice + credentials integrated] |
| Trust-signal gaps | [N] | | [Section G — trust signals rewritten] |
| AI citation gaps | [N] | | [Section G + F — extractability rewrites] |

---

## Section 6 — SEO / Content Recommendations

**Produced by:** `content-optimizer` + `seo-competitive-intelligence` + `topical-authority-intelligence` + `serp-domination-intelligence`

Top-level recommendations, ranked by impact:

| # | Recommendation | Skill(s) | Impact | Effort | Priority | Where actioned in Section 17 |
|---|---|---|---|---|---|---|
| 1 | [e.g. Rewrite H1 to remove banned superlative + add captured dentist entity] | content-optimizer + ahpra | High | Low | P0 | Section C row 1 |
| 2 | [e.g. Add 5-question FAQ block for AI Overview + PAA opportunity] | seo-ai-search + content-optimizer | High | Medium | P0 | Section F.1 |
| 3 | [e.g. Consolidate cannibalising /dental-implants/ page with 301 redirect] | content-optimizer | Medium | Medium | P1 | Section H |
| ... | ... | ... | ... | ... | ... | ... |

---

## Section 7 — E-E-A-T / Expert Perspective

**Produced by:** master `system/expert-voice-protocol.md` + `authority-building-intelligence` + `topical-authority-intelligence`

**Captured expert voice source:**

| Field | Value |
|---|---|
| Name | [Real captured name] |
| Credentials | [Real credentials from client source] |
| Years experience | [Real captured number] |
| Specialisations | [Real captured list] |
| Bio source URL | [Where verified] |

**How the content reflects the expert:**

- Voice markers preserved: [list]
- Category-level education + citations used where captured details insufficient
- No invented quotes, credentials, or clinical observations

**External authority signals (from authority-building-intelligence):**

- Backlinks pointing to page / site
- Brand mentions (linked + unlinked)
- Citations from AHPRA-safe expert positioning
- Industry-body memberships (real only)

**No-invention verification:**

- All specific claims traced to captured source OR cited external OR category-level generic
- Invented claims flagged and removed (see Section 11)

---

## Section 8 — Industry Compliance

**Produced by:** `ahpra-compliance-reviewer` v1.1 (dental/healthcare) OR industry equivalent

**Compliance status by layer:**

| Layer | Status | Critical breaches | Needs-review items | Action |
|---|---|---|---|---|
| AHPRA (dental/healthcare) | [pass / fail / needs review] | [N — see Section 17 Section I] | [N] | [action] |
| APVMA + AS 3660.1 (pest) | [status] | [N] | [N] | [action] |
| Australian Consumer Law | [status] | [N] | [N] | [action] |
| State licensing (trades) | [status] | [N] | [N] | [action] |
| Privacy Act (health / SaaS) | [status] | [N] | [N] | [action] |

**Final compliance sign-off:** Requires practitioner / compliance officer approval before publish. This deliverable does not certify legal compliance.

---

## Section 9 — Required Content Changes

**Produced by:** `content-optimizer` (Edit + Expand + Shorten verdicts)

Summary of small-to-medium changes required to existing sections:

| # | URL | Section | Verdict | Change summary |
|---|---|---|---|---|
| 1 | /page-a/ | H1 | Edit | Remove banned word "best"; add captured dentist entity |
| 2 | /page-a/ | Service intro | Expand | Increase from 180 words to 400 with cited category info |
| ... | ... | ... | ... | ... |

Full ready-to-ship content in Section 17 Section C + G.

---

## Section 10 — New Content Requirements

**Produced by:** `content-optimizer` (Create new verdicts) + `topical-authority-intelligence`

Summary of net-new sections/pages required:

| # | New content | Placement | Word count | Why needed |
|---|---|---|---|---|
| 1 | FAQ block (5 Q&As) | After pricing, before final CTA | 300-400 total | AI Overview + PAA opportunity; SERP winners have it |
| 2 | "What to expect" section | Between overview and pricing | 300 | SERP top-3 all have it; addresses top-of-funnel intent |
| 3 | Recovery timeline section | After FAQ | 250 | PAA data shows high user demand |

Full ready-to-ship content in Section 17 Section F.

---

## Section 11 — Content to Remove

**Produced by:** `content-optimizer` (Remove verdicts) + `no-invention-rules.md` + `ahpra-compliance-reviewer` (breach items)

Summary of content to remove entirely:

| # | Content | Location | Why remove |
|---|---|---|---|
| 1 | Fake testimonial block | Section 3 | Fabricated — no captured source. AHPRA breach + invented-claim breach. |
| 2 | Outdated fee mention | Sidebar | Pricing outdated + inducement wording risky. |

Full detail in Section 17 Section D.

---

## Section 12 — Full Rewritten Content

**Produced by:** `content-optimizer` (Rewrite verdicts)

Summary of major rewrites (side-by-side existing vs recommended):

| # | Section | Length before | Length after | Why rewritten |
|---|---|---|---|---|
| 1 | H1 | 4 words | 8 words | AHPRA + entity + voice |
| 2 | Hero subhead | 5 words | 22 words | 3 banned words removed; descriptive rewrite |
| 3 | Service overview | 180 words | 400 words | Expand + voice + citations |

Full side-by-side content in Section 17 Section G.

---

## Section 13 — FAQs / Supporting Content

**Produced by:** `seo-ai-search-intelligence` v1.1 + `content-optimizer`

FAQ blocks + supporting content optimised for AI Overview / ChatGPT / Perplexity extractability:

- FAQ Q&As: [N — each 40-60 words, category-level with cited sources]
- "What to expect" sections: [N]
- Recovery / aftercare sections: [N]
- Definitions / glossary content: [N]
- Comparison tables: [N]

All content produced follows expert-voice-protocol + no-invention-rules.

Full content in Section 17 Section F.

---

## Section 14 — Internal Linking Recommendations

**Produced by:** `internal-linking-intelligence`

Summary of internal linking changes:

| Change type | Count | Where actioned |
|---|---|---|
| Links to add | [N] | Section 17 Section L |
| Links to remove | [N] | Section 17 Section L |
| Anchor text changes | [N] | Section 17 Section L |
| Money-page support enhancements | [N] | Section 17 Section L |
| Orphan pages resolved | [N] | Section 17 Section L |
| Hub-and-spoke architecture applied | [Yes/No] | Section 17 Section L |

Full per-link table in Section 17 handoff notes.

---

## Section 15 — Final QA (from `system/final-master-qa-checklist.md`)

16-item unified QA checklist (see full checklist):

| # | QA item | Status | Evidence |
|---|---|---|---|
| 1 | Accuracy | [pass/fail/needs review] | [notes] |
| 2 | Search intent | [status] | [notes] |
| 3 | Content quality (depth vs SERP) | [status] | [notes] |
| 4 | Originality | [status] | [notes] |
| 5 | Readability | [status] | [notes] |
| 6 | Brand alignment | [status] | [notes] |
| 7 | Expert voice | [status] | [notes] |
| 8 | SEO fundamentals (meta, hierarchy, schema) | [status] | [notes] |
| 9 | Internal linking | [status] | [notes] |
| 10 | Cannibalisation resolved | [status] | [notes] |
| 11 | Compliance | [status] | [notes] |
| 12 | No unsupported claims | [status] | [notes] |
| 13 | No AI-generic language | [status] | [notes] |
| 14 | No repetition | [status] | [notes] |
| 15 | No over-optimisation | [status] | [notes] |
| 16 | Implementation-readiness | [status] | [notes] |

**All 16 must be PASS before publish sign-off is issued.**

---

## Section 16 — Compliance QA (final gate)

**Produced by:** `ahpra-compliance-reviewer` v1.1 (dental/healthcare) OR industry compliance layer

Final compliance gate — separate from Section 15 QA. This section must clear before the master run marks the deliverable ready-to-publish.

| Compliance category | Status | Blocking? |
|---|---|---|
| Banned/restricted words | [pass/fail] | [Y/N] |
| Unsupported outcome claims | [status] | [Y/N] |
| Testimonials & reviews | [status] | [Y/N] |
| Before/after imagery | [status] | [Y/N] |
| Pricing & offers | [status] | [Y/N] |
| Risk & recovery info | [status] | [Y/N] |
| Practitioner titles & qualifications | [status] | [Y/N] |
| Cosmetic procedure advertising | [status] | [Y/N] |
| Patient privacy & consent | [status] | [Y/N] |
| Invented practitioner claims (v1.1) | [status] | [Y/N] |

**Final approval:** Practitioner / compliance officer sign-off required before publish. This master run does not certify legal compliance.

---

## Section 17 — Final Implementation-Ready Content File

**The ship-ready deliverable for the content/dev team.**

Full 12-section implementation-ready file per canonical template at `seo-master/outputs/implementation-ready-content-file.md`:

- A — Run metadata
- B — Existing content analysis summary
- C — Per-section implementation table (main deliverable)
- D — Content to REMOVE list
- E — Content to RETAIN list
- F — NEW content required (with placement)
- G — Full rewrite sections (side-by-side existing vs recommended)
- H — Cannibalisation flags + actions
- I — Compliance sign-off
- J — Missing info flags (client input required)
- K — QA checklist
- L — Developer / content team handoff notes

Worked example: `seo-master/outputs/example-dental-service-page.md`

**This is what the content team receives. Sections 1-16 justify it. Section 17 is what gets implemented.**

---

## Sign-off log

| Role | Name | Date | Status |
|---|---|---|---|
| SEO manager (OSDM) | [name] | [date] | [reviewed/approved] |
| Content lead (OSDM) | [name] | [date] | [reviewed/approved] |
| Compliance reviewer (AHPRA/APVMA/ACL) | [name] | [date] | [reviewed/approved] |
| Practitioner / lead technician / owner | [name] | [date] | [reviewed/approved] |
| Client account manager (OSDM) | [name] | [date] | [reviewed/approved] |
| Developer / content team | [name] | [date] | [received / implemented] |

---

## Enforcement

- `seo-master` orchestrator: every full master run MUST produce this 17-section structure
- If any section is empty or skipped, the run is INCOMPLETE
- Section 17 is the mandatory final output for content/dev team
- Sections 15 + 16 are BLOCKING gates — all items must pass before sign-off
- No section without the skill(s) that produced it named
- No recommendation without a source (skill / evidence / captured detail)

This is the standard the entire OSDM SEO stack delivers to.
