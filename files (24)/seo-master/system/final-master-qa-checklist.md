# Final Master QA Checklist — 16 Items

**Cross-cutting authoritative reference. Every master run's Section 15 (Final QA) populates from this checklist. All 16 items must be PASS before publish sign-off is issued.**

The QA runs AFTER all specialist skills have produced their outputs and BEFORE the Compliance QA final gate (Section 16). Think of it as: specialists produce, this checklist verifies, compliance approves.

Each item has:
- **What it checks**
- **How to verify**
- **PASS threshold** (unambiguous rule — no vibes-based passing)
- **FAIL action** (what to do if it fails)

---

## 1. Accuracy

**What it checks:** Every specific claim in the deliverable is factually verifiable.

**How to verify:**
- For every specific claim (name, credential, year, statistic, licence number, certification, award), confirm traceability to (a) `expert_voice.source_details_captured` from classifier, (b) a cited external source (AHPRA / TGA / APVMA / AS / peer-reviewed / government), or (c) a category-level generic statement.
- Cross-reference all cited sources — no dead links, no misrepresented citations.

**PASS threshold:**
- 100% of specific claims traceable
- 100% of cited sources verifiable
- Zero invented facts

**FAIL action:** Return to `content-optimizer` or relevant content-producing skill for removal or client-input follow-up. Cannot proceed to Section 16.

---

## 2. Search Intent

**What it checks:** The page type + content structure matches what SERP top-5 delivers.

**How to verify:**
- Confirm target keyword's SERP intent (from `keyword-research-intelligence` output)
- Confirm client page's type matches top-5 majority (commercial service page vs informational guide vs comparison vs hub)
- Confirm content structure delivers what the intent signals expect (procedure info for informational, pricing/CTA for commercial, comparison table for comparison intent)

**PASS threshold:**
- Client page type matches SERP top-5 majority OR
- Explicit intent-differentiation strategy documented (e.g. hybrid commercial-informational)

**FAIL action:** Return to `content-optimizer` for page-type rewrite. Blocking.

---

## 3. Content Quality (depth vs SERP)

**What it checks:** Content depth is within the SERP top-5 band — not thin, not bloated.

**How to verify:**
- Word count within ±25% of SERP top-5 median
- Section coverage matches SERP top-5 (all major sections present)
- Entity coverage from `content-gap-warfare-intelligence` output — no P0 entity gaps unresolved
- Depth scoring from `content-optimizer` engines/content-quality-engine ≥70/100

**PASS threshold:**
- Depth score ≥70/100
- Word count within SERP band
- Zero unresolved P0 entity gaps

**FAIL action:** Return to `content-optimizer` for Expand / Shorten application. Blocking.

---

## 4. Originality

**What it checks:** Content is not templated across similar pages on the site (critical for programmatic-seo — suburb pages).

**How to verify:**
- First-fold (first 500 characters) ≥40% unique across sibling pages
- No copy-paste blocks longer than 50 words shared across pages
- Uniqueness gate from `programmatic-seo-intelligence` decision gates confirmed pass

**PASS threshold:**
- First-fold uniqueness ≥40% (critical for suburb page batches)
- No shared block >50 words unless intentional and documented (e.g. legal disclaimer)

**FAIL action:** Return to `programmatic-seo-intelligence` or `content-optimizer` for rewriting. Blocking for programmatic runs.

---

## 5. Readability

**What it checks:** Content is scannable and appropriate for the audience.

**How to verify:**
- Flesch Reading Ease appropriate for audience (60-70 for general public health / consumer; 40-60 for professional B2B)
- Paragraph length ≤4 sentences typical
- Section headers every 200-300 words
- Bullet points / tables used where appropriate
- No wall-of-text sections

**PASS threshold:**
- Reading ease in appropriate band
- No paragraph >6 sentences
- No section >400 words without a subheader / bullet / table break

**FAIL action:** Return to `content-optimizer` for readability pass. Not always blocking (case-by-case).

---

## 6. Brand Alignment

**What it checks:** Content matches the client's established brand voice / positioning — no persona drift.

**How to verify:**
- Voice sample check — pick 3 random paragraphs; do they sound like the client's other established pages?
- Terminology consistency — are technical terms used consistently across the page and with existing client content?
- Tone check — does formality level match client's brand guidelines / existing site voice?

**PASS threshold:**
- Random-paragraph voice check: 3/3 sound consistent with existing client voice
- No persona drift (e.g. formal clinical voice suddenly becoming casual mid-page)

**FAIL action:** Return to `content-optimizer` for voice pass. Not blocking, but flag for content-lead review.

---

## 7. Expert Voice

**What it checks:** Content reflects the actual expert per captured source — not generic AI voice, not fabricated.

**How to verify:**
- Cross-reference every specific expert reference against `expert_voice.source_details_captured`
- Confirm voice markers preserved (per `expert-voice-protocol.md`)
- Confirm no invented quotes, credentials, or observations
- Confirm handling matches `expert_voice.status`:
  - `captured` → details incorporated faithfully
  - `partial` → gaps flagged, not filled
  - `generic_brand_voice_only` → no individual expert claims present
  - `pending_client_input` → run should have HARD STOPPED before Section 15

**PASS threshold:**
- All expert references trace to captured source
- No invented voice claims
- Status handling correct per protocol

**FAIL action:** Return to `content-optimizer` and `no-invention-rules` check. Blocking.

---

## 8. SEO Fundamentals

**What it checks:** Meta title, meta description, H1/H2 hierarchy, target keyword coverage, schema alignment.

**How to verify:**
- Meta title: present, ≤60 chars, target keyword in first half, brand at end
- Meta description: present, 150-160 chars, target keyword + CTA
- H1: present, one per page, contains target keyword or close variant
- H2/H3 hierarchy: logical, no skip levels
- Target keyword: present in H1, first paragraph, at least 2 H2s, meta title, meta description
- Schema markup: aligned with content (Person schema for dentist, LocalBusiness for practice, MedicalBusiness for healthcare, PestControlService for pest, etc. per `schema-intelligence` output)
- URL slug: readable, keyword-targeted, no session parameters

**PASS threshold:**
- All fundamentals present
- Meta character counts within band
- Schema validates (Rich Results Test pass)

**FAIL action:** Return to `content-optimizer` / `schema-intelligence` for missing elements. Blocking.

---

## 9. Internal Linking

**What it checks:** Money page support, no orphan pages, anchor text variety.

**How to verify:**
- Confirm `internal-linking-intelligence` output implemented — links added, removed, or re-anchored per plan
- Money pages receive minimum threshold of internal links (typically ≥5 for service pages, ≥3 for supporting)
- No new orphan created by content changes
- Anchor text variety: no more than 30% exact-match anchors to any single page
- Hub-and-spoke architecture applied for cluster content (per `topical-authority-intelligence`)

**PASS threshold:**
- Money-page link count meets threshold
- Zero orphans on money pages
- Anchor distribution within variety bands
- Hub-spoke plan implemented if applicable

**FAIL action:** Return to `internal-linking-intelligence` for adjustments. Blocking if money pages orphaned.

---

## 10. Cannibalisation Resolved

**What it checks:** No two pages competing for the same head term.

**How to verify:**
- Cross-reference `content-optimizer/workflows/cannibalisation-fix-workflow.md` output
- Confirm every flagged cannibalisation has a verdict applied (Consolidate / Differentiate / De-optimise)
- Confirm verdicts implemented (redirects live, page rewrites shipped, de-optimisation applied)

**PASS threshold:**
- Zero unresolved cannibalisation flags
- All verdicts implemented and verifiable

**FAIL action:** Return to `content-optimizer` for cannibalisation-fix-workflow. Blocking.

---

## 11. Compliance

**What it checks:** All applicable compliance layers cleared.

**How to verify:**
- For dental/healthcare: `ahpra-compliance-reviewer` v1.1 reports PASS on all categories
- For pest control: APVMA label rules + AS 3660.1 checked
- For trades: state licensing wording verified
- For all: Australian Consumer Law wording verified (warranties, guarantees, pricing)
- Note: this is a preview check — Section 16 is the final compliance gate

**PASS threshold:**
- Compliance reviewer PASS on all applicable layers (critical + needs-review resolved)
- No unresolved compliance flags

**FAIL action:** Return to `ahpra-compliance-reviewer` or industry equivalent. Blocking.

---

## 12. Unsupported Claims

**What it checks:** No invented statistics, credentials, patient outcomes, case studies, warranty numbers, response times, or awards.

**How to verify:**
- Runs `no-invention-rules.md` verification test
- Every specific claim traces to captured source OR cited external OR is category-level generic
- Named individuals confirmed to exist
- Testimonials confirmed to have documented consent
- Case studies confirmed to be real + supplied by client

**PASS threshold:**
- Zero unverified specific claims
- Zero invented individuals / quotes / outcomes

**FAIL action:** Return to `content-optimizer` for removal or client-input flag. Blocking.

---

## 13. No AI-Generic Language

**What it checks:** Content doesn't read as generic AI-produced.

**How to verify:**
- Check for common AI-tell patterns:
  - "In today's fast-paced world..."
  - "It's no secret that..."
  - "In this comprehensive guide..."
  - "When it comes to X, Y is key..."
  - "Whether you're X or Y..."
  - Excessive "moreover", "furthermore", "additionally"
  - Symmetric section structures with identical opener patterns
  - Vague trust-signal claims ("trusted by many", "highly regarded", "renowned")
- Confirm captured expert voice reads distinctly (not swappable with generic voice)

**PASS threshold:**
- Zero identified AI-tell patterns
- Distinct voice presence (per Expert Voice check #7)

**FAIL action:** Return to `content-optimizer` for voice pass. Blocking.

---

## 14. No Repetition

**What it checks:** No section repeats what another section says.

**How to verify:**
- Semantic similarity check across sections — no two sections cover the same ground with different wording
- Bullet lists vs paragraph forms of same content flagged as duplication
- FAQ Q&As don't duplicate main body content wording

**PASS threshold:**
- Every section adds distinct information
- FAQ content complements, doesn't duplicate, main body

**FAIL action:** Return to `content-optimizer` for consolidation. Blocking if severe.

---

## 15. No Over-Optimisation

**What it checks:** Keyword usage is natural, not stuffed.

**How to verify:**
- Target keyword density ≤3% (rough guide, not strict — but flag if suspiciously high)
- No keyword stuffing in alt text, anchor text, meta description
- Semantic variety — LSI/related terms used, not just repeated head term
- Anchor text: ≤30% exact-match to any single page (from Internal Linking check #9)
- H1/H2 hierarchy natural, not forced-keyword

**PASS threshold:**
- Keyword density in natural band
- Semantic variety present
- Anchor text distribution healthy

**FAIL action:** Return to `content-optimizer` for de-stuff pass. Blocking.

---

## 16. Implementation-Readiness

**What it checks:** The Section 17 implementation-ready content file (per canonical template) is complete and unambiguous.

**How to verify:**
- All 12 sections of `implementation-ready-content-file.md` present and populated
- Every section on the page has a verdict + reason in Section C table
- Every Rewrite verdict has side-by-side existing vs recommended in Section G
- Every Create new verdict has placement + full content in Section F
- Every Remove verdict is in Section D with reason
- All redirects documented in Section L
- All asset requirements listed
- All sign-off checkpoints identified

**PASS threshold:**
- 12/12 sections present
- Zero ambiguous verdicts (every section has one)
- Zero "TBD" placeholders in final content

**FAIL action:** Return to `content-optimizer` and rerun output packaging. Blocking — this is the ship deliverable.

---

## QA Summary Output

The Section 15 population of the 17-section master output uses this shape:

| # | QA item | Status | Evidence | Owner if failing |
|---|---|---|---|---|
| 1 | Accuracy | [pass/fail/needs review] | [notes + specific instance] | content-optimizer |
| 2 | Search intent | [status] | [notes] | keyword-research + content-optimizer |
| 3 | Content quality | [status] | [notes] | content-optimizer |
| 4 | Originality | [status] | [notes] | programmatic-seo / content-optimizer |
| 5 | Readability | [status] | [notes] | content-optimizer |
| 6 | Brand alignment | [status] | [notes] | content-optimizer |
| 7 | Expert voice | [status] | [notes] | content-optimizer + master expert-voice-protocol |
| 8 | SEO fundamentals | [status] | [notes] | content-optimizer + schema-intelligence |
| 9 | Internal linking | [status] | [notes] | internal-linking-intelligence |
| 10 | Cannibalisation | [status] | [notes] | content-optimizer |
| 11 | Compliance | [status] | [notes] | ahpra-compliance-reviewer / industry equivalent |
| 12 | No unsupported claims | [status] | [notes] | no-invention-rules verification |
| 13 | No AI-generic language | [status] | [notes] | content-optimizer |
| 14 | No repetition | [status] | [notes] | content-optimizer |
| 15 | No over-optimisation | [status] | [notes] | content-optimizer |
| 16 | Implementation-readiness | [status] | [notes] | content-optimizer output packaging |

**All 16 must be PASS. Any FAIL blocks Section 16 (final compliance gate) which blocks publish sign-off.**

---

## Escalation

If any item fails and the owning skill cannot resolve it, escalate to the SEO manager (per `seo-automation-workflow` agency operating rules). Do not ship a partial pass. Do not override a FAIL with a manual note. The 16-item checklist is the single source of truth for whether the deliverable is ready to ship.
