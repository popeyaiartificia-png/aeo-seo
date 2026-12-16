# Implementation-Ready Content File

**This is the canonical output format for every content-producing skill in the OSDM stack.**

Every content deliverable — existing page audit, new page brief, cluster content plan, suburb page batch, CTA rewrite, extractability rewrite — ships in this format. The developer or content team should be able to open this file and know exactly what to change, where, why, and with what final content — with zero guesswork.

Skills that must produce this format:

- `content-optimizer` — existing page optimisation, new page briefs, cannibalisation fixes
- `programmatic-seo-intelligence` — suburb / route / city page batches
- `seo-conversion-intelligence` — CTA copy, form copy, trust-signal copy
- `topical-authority-intelligence` — cluster architecture + supporting page briefs
- `seo-ai-search-intelligence` — extractability rewrites, AI Overview optimisation
- `content-gap-warfare-intelligence` — competitor-gap content plans

---

## Section A — Run Metadata

| Field | Value |
|---|---|
| Client | [Client name] |
| URL(s) being optimised | [Full URL or URL list] |
| Industry (from classifier v1.4) | [dental / healthcare / pest_control / trades / ecommerce / local_business / saas / other] |
| Expert voice source | [main_dentist / lead_technician / etc.] |
| Expert voice status | [captured / partial / pending_client_input / generic_brand_voice_only] |
| Compliance layers active | [ahpra_compliance_reviewer, apvma_label_rules, australian_consumer_law, etc.] |
| Skill(s) that produced this deliverable | [content-optimizer / programmatic-seo / etc.] |
| Date generated | [YYYY-MM-DD] |
| Reviewer / approver | [To be filled by client / practitioner] |

---

## Section B — Existing Content Analysis Summary

Every content deliverable begins with a summary of what was found in the existing content — before recommending any change.

| Metric | Value |
|---|---|
| Total sections audited | [N] |
| Sections tagged **Keep** | [N] |
| Sections tagged **Edit** | [N] |
| Sections tagged **Expand** | [N] |
| Sections tagged **Shorten** | [N] |
| Sections tagged **Rewrite** | [N] |
| Sections tagged **Remove** | [N] |
| **New** sections to Create | [N] |
| Search intent alignment | [Aligned / Misaligned — with note on what SERP expects vs what page delivers] |
| Cannibalisation flags | [N pages found competing for the same head term — see Section H] |
| AHPRA compliance status (dental only) | [N breaches found — see Section I] |
| APVMA / Consumer Law status (pest, ecom, trades) | [Status + notes] |
| Missing info flags requiring client input | [N fields — see Section J] |

### Top-Level Findings (max 3)

1. **[Finding 1]** — [1 sentence]
2. **[Finding 2]** — [1 sentence]
3. **[Finding 3]** — [1 sentence]

---

## Section C — Per-Section Implementation Table (main deliverable)

Every section on the page gets a row. No section without a verdict + reason. No claim without a source.

| # | Section | Location on page | Current Status | Verdict | Reason | Final Content |
|---|---|---|---|---|---|---|
| 1 | H1 | Above the fold, hero | [Verbatim quote OR "Missing"] | Keep / Edit / Expand / Shorten / Rewrite / Remove / Create new | [Why this verdict was chosen — 1-2 sentences] | [Final ready-to-ship content, or "See Section G" for full rewrites] |
| 2 | Meta title | `<head>` | [Verbatim quote OR "Missing"] | [Verdict] | [Reason] | [Final content, max 60 chars] |
| 3 | Meta description | `<head>` | [Verbatim quote OR "Missing"] | [Verdict] | [Reason] | [Final content, 150-160 chars] |
| 4 | H2 - Service intro | Section 1 | [Current] | [Verdict] | [Reason] | [Final content] |
| ... | ... | ... | ... | ... | ... | ... |

### 7-Verdict Definitions

- **Keep** — section is accurate, on-voice, compliant, and matches SERP intent. Leave as-is.
- **Edit** — small fix. One claim, one banned word, one wrong statistic, one broken sentence.
- **Expand** — section is thin vs SERP winners. Add category-level depth. Never invent to fill.
- **Shorten** — bloated, repetitive, dilutes intent. Trim without losing signal.
- **Rewrite** — off-voice, non-compliant, or misaligned throughout. Full section replacement.
- **Remove** — invented, non-compliant, duplicated, outdated, or cannibalising other content.
- **Create new** — missing but SERP winners have it, or user intent requires it.

---

## Section D — Content to REMOVE (dedicated list)

Every section tagged **Remove**, with reason and where it lives on the page.

| # | Section | Current Content (verbatim) | Location on page | Reason for removal |
|---|---|---|---|---|
| 1 | [e.g. Fake testimonial block] | "[verbatim quote]" | Below hero | Fabricated — no captured source. AHPRA breach risk. |
| 2 | [e.g. Outdated fee mention] | "$99 checkup — this month only!" | Sidebar | Pricing outdated; inducement wording risky. |

---

## Section E — Content to RETAIN (Keep verdict list)

Every section tagged **Keep**, with a note on why it's already good — so the content team knows not to "improve" it accidentally.

| # | Section | Location on page | Why keep it |
|---|---|---|---|
| 1 | [e.g. Service description para 2] | Section 3 | Well-written, AHPRA-compliant, reflects captured dentist voice, matches SERP depth |

---

## Section F — NEW Content Required (Create new verdict list)

Every section tagged **Create new**, with placement and full content.

| # | New section title | Where to place it | Why it's needed | Final content |
|---|---|---|---|---|
| 1 | FAQ block (5 Q&As) | After the pricing section, before final CTA | Missing — 3 competitors ranking top-3 have FAQ blocks; strong AI Overview + PAA opportunity | [Full 5 Q&A block ready to paste, each answer 40-60 words, category-level with cited sources] |
| 2 | "What to expect" section | Between service overview and pricing | Missing — SERP winners have it; addresses top-of-funnel intent | [Full section ready to paste] |

---

## Section G — Full Rewrite Sections (side-by-side existing vs recommended)

For every **Rewrite** verdict, show existing and recommended side by side so the team can compare.

### G.1 — [Section name]

**Location on page:** [where]

**Verdict reason:** [why rewrite]

| Existing | Recommended |
|---|---|
| [Verbatim current content] | [Full ready-to-ship rewritten content] |

**Voice notes:** [How the rewrite reflects the captured expert voice / brand voice]
**Compliance notes:** [What compliance concerns the rewrite addresses]
**Source citations:** [If the rewrite references external sources — AHPRA, TGA, APVMA, AS, peer-reviewed — list them]

### G.2 — [Next section]

[Same structure...]

---

## Section H — Cannibalisation & Duplication Flags

If any section / page conflicts with another page on the site.

| # | Conflicting page(s) | Head term being cannibalised | Verdict | Action |
|---|---|---|---|---|
| 1 | /service-a/ vs /service-b/ | "keyword phrase" | Consolidate | 301 /service-b/ → /service-a/; migrate unique content sections |
| 2 | /blog/x/ vs /service-y/ | "keyword phrase" | Differentiate | Rewrite blog to informational intent; keep service page commercial |

---

## Section I — Compliance Sign-off

### AHPRA compliance status (dental / healthcare only)

- Reviewer skill: `ahpra-compliance-reviewer` v1.1
- Critical breaches found: [N — listed below]
- Needs-review items: [N — listed below]
- Invented practitioner claims detected: [N — listed below]

| # | Item | Category | Existing wording | Recommended safer wording | Status |
|---|---|---|---|---|---|
| 1 | H1 | Banned superlative | "Best cosmetic dentist" | "Cosmetic dentistry with Dr [Name]" | Critical |

### APVMA / Australian Consumer Law status (pest / trades / ecom / local)

Same table structure — specific to the applicable compliance layer.

### Final approval note

**This deliverable does not certify compliance.** Practitioner / compliance officer sign-off required before publish.

---

## Section J — Missing Info Flags (client input required)

Fields flagged during expert-voice pre-flight that could not be captured from evidence.

| # | Field | Why it's needed | How to source it |
|---|---|---|---|
| 1 | Main dentist AHPRA reg number | Referenced in schema + About section | Provide reg number for verification against AHPRA public register |
| 2 | Lead technician years of experience | Referenced in trust-signal copy | Provide real number from client HR records |

**Downstream skills using this file MUST NOT proceed with any content that would require these fields until they are captured.**

---

## Section K — QA Checklist (pre-publish)

Every checkbox must be marked before publish.

- [ ] All specific claims trace to captured expert voice source OR cited external source OR are category-level generic
- [ ] No invented names, credentials, licence numbers, statistics, or case studies
- [ ] AHPRA compliance reviewer pass (dental / healthcare)
- [ ] APVMA / AS 3660.1 compliance pass (pest control)
- [ ] Australian Consumer Law pass (ecom / trades / local)
- [ ] Australian English throughout ("optimise", "colour", "programme")
- [ ] Search intent alignment with SERP top 5
- [ ] Internal linking targets confirmed (see internal-linking-intelligence output)
- [ ] Schema markup aligned with content (see schema-intelligence output)
- [ ] Cannibalisation risk resolved
- [ ] Missing info flags either resolved or flagged for client input
- [ ] Redirect requirements documented (if URL changing)
- [ ] Practitioner / client final sign-off recorded

---

## Section L — Developer / Content Team Handoff Notes

| Item | Notes |
|---|---|
| Implementation order | [Which sections should be pushed first — e.g. remove non-compliant items immediately, then apply rewrites in staged rollout] |
| Breaking changes | [URL changes, schema changes, canonical changes, form changes — anything that could break existing links or third-party integrations] |
| Redirects required | [Old URL → new URL] |
| Asset requirements | [Images to source, forms to update, PDFs to link] |
| Dependencies | [Other skills' outputs this depends on — internal-linking-intelligence output, schema-intelligence output, technical-seo-auditor fixes required first] |
| Sign-off checkpoints | [Whose approval is needed before publish — practitioner, compliance officer, client account manager] |

---

## Standards this file enforces

- Every section on the page gets a verdict — no ambiguity
- Every specific claim traces to captured source or cited external
- Every invented claim is either removed or flagged for client input
- Every compliance concern is called out explicitly, not buried in a footer
- Every URL / redirect / schema change is documented
- The content team should not have to guess what to change, where, or why

This is the file that ships. If the run does not produce this, the run is not complete.
