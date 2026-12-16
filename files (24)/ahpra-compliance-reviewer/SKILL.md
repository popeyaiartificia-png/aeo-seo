---
name: ahpra-compliance-reviewer
description: Reviews Australian dental and healthcare advertising content against AHPRA and National Law advertising requirements before publish. Use only for dental/healthcare clients after `seo-client-classifier` confirms applicability. Checks banned/restricted words, testimonial rules, before/after imagery restrictions, unsupported outcome claims, pricing and offer wording, practitioner title use, cosmetic procedure advertising, patient privacy, AND (v1.1) invented claims that reference specific dentist facts not present in `expert_voice.source_details_captured` from the classifier output. Failing invented-claims check is treated as a compliance breach. Does not certify legal compliance — final practitioner or compliance approval is still required.
---

# AHPRA Compliance Reviewer v1.1

## Purpose

Review dental and healthcare marketing content before publishing. This skill identifies compliance risks under AHPRA + National Law advertising requirements, checks for invented claims about the practitioner, and suggests safer alternatives. **It does not certify legal compliance. Final practitioner or compliance approval is required.**

## What's New in v1.1

v1.1 adds an **invented-claims check** as a compliance category. AHPRA breach exposure can come not just from banned words or unsupported outcome claims, but from stating specific facts about the practitioner (credentials, years of experience, patient outcomes, awards) that the practice cannot substantiate. v1.1 cross-references content against `expert_voice.source_details_captured` from `seo-client-classifier` v1.4 and flags any specific claim without a captured source.

## Activation Rules

Run only when:
- `seo-client-classifier` returns industry = `dental` or `healthcare`
- Compliance routing includes `ahpra_compliance_reviewer` as a mandatory gate

Do not run for:
- Ecommerce
- Pest control
- Trades
- SaaS
- Local business (non-healthcare)

## Review Scope

Every text-bearing element in the deliverable:

- Page body content (all sections)
- H1 and other headings
- CTAs and button copy
- FAQs
- Meta titles and descriptions
- Schema text (Person schema, MedicalBusiness schema, review schema — with 2019 Google restriction awareness)
- Image alt text and captions
- Pricing statements and offer copy
- Marketing claims in ads / social / email

## Review Categories

### 1. Banned / Restricted Words

Flag every instance:

- **"best", "leading", "top", "premier"** — testimonial-style superlatives, banned
- **"expert", "specialist"** — "specialist" restricted to AHPRA specialist register only
- **"painless", "risk-free", "guaranteed", "permanent"** — outcome claims banned
- **"cheapest", "most affordable", "lowest prices"** — comparative pricing claims banned
- **"world-class", "state-of-the-art", "cutting-edge"** — testimonial-style superlatives
- **"act now", "limited time", "hurry", "last chance"** — pressure tactics banned
- **"cure", "fix" (in outcome context)** — outcome claims banned
- **"safe", "100% safe"** — outcome claims banned without qualification

### 2. Misleading or Unsupported Outcome Claims

Flag:

- Specific outcome percentages ("95% success rate") without documentation
- Definitive result claims ("straightens teeth in 6 months")
- Guarantee wording that contradicts realistic clinical outcomes

### 3. Testimonials and Reviews

Flag:

- Any testimonial that references clinical outcomes (heavily restricted)
- Testimonials without documented patient consent
- Review schema markup with rich-snippet star ratings (Google 2019 restriction — reviews aggregated on site OK, self-serving review schema not)
- Aggregated review claims ("5 stars", "hundreds of happy patients") without documentation

### 4. Before / After Imagery

Flag:

- Cosmetic procedure before/after photos (heavily restricted)
- Any before/after without patient consent documentation
- Manipulated / edited before/after images

### 5. Pricing and Offers

Flag:

- Free-consultation offers that could constitute inducement
- Discount wording that could be seen as manipulative
- "From $X" pricing without full context
- Comparative pricing claims

### 6. Risk and Recovery Information

Flag:

- Procedures described without appropriate risk information
- Recovery timelines that oversimplify complex procedures
- Missing informed-consent context

### 7. Practitioner Titles and Qualifications

Flag:

- "Specialist" used outside AHPRA specialist register
- "Dr" without dental / medical registration context
- Qualification claims without registration verification
- Fellowship / diplomate claims without verification

### 8. Cosmetic Procedure Advertising

Flag:

- Cosmetic procedure advertising to under-18s
- Cosmetic procedures presented as trivial / routine
- Before/after imagery for cosmetic procedures
- Financial-incentive wording for cosmetic procedures

### 9. Patient Privacy and Consent

Flag:

- Named or identifiable patient references without documented consent
- Case study details that could identify a patient
- Testimonials from named patients without consent
- Before/after imagery without release forms

### 10. (v1.1) Invented Claims — Practitioner-Specific Facts

Cross-reference every specific practitioner claim against `expert_voice.source_details_captured` from classifier output:

Flag as compliance breach:

- **Practitioner name** stated in content but not captured
- **AHPRA registration number** stated but not verified (verify against AHPRA public register)
- **University / qualification** stated but not captured
- **Years in practice** stated but not captured
- **Specialisation** stated but not on captured list
- **Fellowship / diplomate / college membership** stated but not captured
- **Awards or recognitions** stated but not captured
- **Patient / case study outcomes** stated but not documented by client
- **Success rate percentages** stated but not documented
- **Number of procedures performed** stated but not documented

If any of these appear in content without traceability to captured source → **compliance breach**. Recommend removal or client-input follow-up.

## Output Structure

Risk levels:
- **Critical** — must fix before publish. Explicit AHPRA breach.
- **Needs Review** — likely breach, needs practitioner / compliance approval.
- **Acceptable** — no obvious breach; standard sign-off applies.

For every flagged item:

- **Existing wording** — verbatim quote from content
- **Compliance concern** — which category / rule
- **Recommended safer wording** — specific alternative
- **Evidence required** — what would need to be true for original wording to be OK (documentation, register verification, consent forms)
- **Final approval requirement** — always: practitioner review before publish

## v1.1 Invented-Claims Output

Additional output section:

**Invented Practitioner Claims Detected**

For each detected invention:

- Claim as stated in content
- Specific field it references (e.g., "years_experience", "credentials", "specialisations")
- Whether that field is captured in `expert_voice.source_details_captured`
- Recommendation: (a) remove the claim, (b) replace with generalised category-level statement, or (c) request client-input to substantiate

## Integrations

- **Runs after:** `content-optimizer` produces draft (mandatory gate before publish)
- **Runs after:** `programmatic-seo-intelligence` produces batch drafts (mandatory gate for dental practice-affiliated content)
- **Reads:** `expert_voice.source_details_captured` from classifier v1.4
- **Cross-references:** `seo-master/system/no-invention-rules.md`, `seo-master/system/expert-voice-protocol.md`

## Limitations

- Not legal advice
- Not a substitute for practitioner / compliance officer review
- AHPRA guidelines evolve — verify against current AHPRA advertising resources
- Does not automatically check AHPRA public register — manual verification required for registration numbers, specialty listings

## Portfolio References

Warner Lakes Dental, Coolamon Dental Centre, Timeless Smiles Dental, Hashtag Dentist, Kedron Family Dental, Macquarie Dental, Moorooka Dental Care, Aspley Elite Dental, My Implant Dentist, Perth Dental Rooms.

## MCP Tool Auto-Execute Protocol

**Primary MCP tools:** `mcp__Google_Drive__read_file_content` (fetch content to audit), `mcp__Google_Drive__create_file` (deliver audit report)

**Auto-execute workflow (AHPRA compliance sweep):**
1. Confirm target page(s) or content
2. Fetch content — via URL, Google Drive, or user paste
3. Run compliance checks per plugin skill `ahpra-dental-compliance` execution guide
4. Verify practitioner registrations via AHPRA public register (manual step — no MCP tool)
5. Generate compliance audit report per `compliance-audit-report-template.md`
6. `mcp__Google_Drive__create_file` — save report

**Fallback:** Manual content fetch + review.

**Version check:** Verify ahpra-compliance-reviewer v1.1 loaded.

---

**Stack version**: v4.5 (2026-09-17)  
**Part of**: OSDM SEO Stack — 27 skills
