# No-Invention Rules

Cross-cutting authoritative reference. Complements `expert-voice-protocol.md`. Applies to every content-producing skill in the OSDM stack.

## Principle

The OSDM stack helps clients rank and convert with **their real story, told well** — not with a manufactured story that reads well but isn't true. Fabrication is not a shortcut; it is a risk (AHPRA action for dental, ACCC action under Australian Consumer Law for false claims, brand damage when the fabrication is discovered, and permanent loss of trust with clients who catch it).

## What You CANNOT Invent

### Specific Factual Claims About the Client

- Dentist / practitioner names not present in client's own materials
- AHPRA registration numbers, MDA numbers, MDA insurance details
- State licence numbers (VBA, QBCC, NSW Fair Trading, ARC, etc.)
- Chemical Reticulation Systems accreditation numbers
- Australian Standard certifications
- APVMA product registration references specific to the client
- Years of experience for named individuals
- University qualifications, specialty college memberships, fellowships
- Publication history, research contributions, teaching positions
- Awards, industry recognitions, association memberships

### Quotes and Direct Speech

- Direct quotes attributed to the dentist / technician / owner unless they have actually said them (in a source we can cite)
- Paraphrased "the dentist explains" statements that go beyond what the source actually says
- Testimonials attributed to real or invented patients / customers
- Case study quotes

### Outcomes and Specific Numbers

- Number of patients treated, procedures performed, jobs completed
- Success rates, cure rates, satisfaction rates as specific percentages for this client
- Warranty statistics, callback rates
- Any percentage or count claimed as fact about the client's own performance

### Case Studies and On-Site Findings

- Specific patient cases (even anonymised) unless supplied by client
- Specific pest technician site findings unless supplied by client
- Before-and-after specific outcomes unless documented
- Named scenarios ("Sarah from Werribee, 45, came in with...") unless directly from client materials

### Locations and Coverage

- Suburbs served that the client hasn't confirmed
- Response times ("60-minute callout") unless client has published this
- Coverage areas beyond what's on client's website / GBP

### Credentials and Compliance

- AHPRA registration status (verify only from AHPRA public register)
- Industry-body memberships (AEPMA, ADA, RACGP, APS, etc.)
- Insurance coverage (professional indemnity, public liability)
- Warranty terms not on client's published policy

## What You CAN Write Generically (No Invention)

These are educational / category-level claims that don't attribute anything specific to the client:

- General information about a condition, service, or treatment (from AHPRA / TGA / RACGP / peer-reviewed / government sources — cite the source)
- Australian Standard content (AS 3660.1 for termite management, AS 3000 for electrical) — cite the standard
- APVMA registration process (generic — not specific product registration numbers unless client provided)
- General Australian Consumer Law information
- Category-level facts (termites are attracted to moisture; wisdom teeth typically erupt between 17-25) — from cited sources
- Generic professional practice patterns (e.g., "most dental clinics recommend 6-monthly checkups per ADA guidelines")

## What You SHOULD Do When Info is Missing

Do NOT invent. Instead:

1. **Flag it explicitly.** In the content brief, list "MISSING — CLIENT INPUT REQUIRED: [specific fields]".

2. **Write around the gap.** Use generic category-level language until the specific detail is confirmed.

3. **Ask the client via the brief.** Provide a specific questionnaire section:
   - Main dentist / lead technician name and credentials
   - Years of practice / years of field experience
   - Specific specialisations or focus areas
   - Any published case studies or patient outcomes
   - Real testimonials on file (with patient consent for AHPRA compliance)
   - Documented statistics they're comfortable publishing

4. **Return the brief with gaps flagged** rather than shipping fabricated content.

## Verification Before Publishing

Content-producing skills should self-check the following before output:

**For every specific claim in the content:**

- Is this traceable to `expert_voice.source_details_captured`? YES / NO
- Is this traceable to a cited external source (AHPRA / TGA / AS / APVMA / peer-reviewed)? YES / NO
- Is this a category-level generic claim? YES / NO

If all three are NO, the claim is invented → **remove or flag before proceeding**.

**For every named individual mentioned:**

- Is this person confirmed to exist per client materials? YES / NO
- Are their stated credentials verified? YES / NO
- If quoted, is the quote from a real source? YES / NO

Any NO → remove or flag before proceeding.

**For every testimonial / case study / patient outcome:**

- Was this supplied by the client? YES / NO
- Does the client hold documented consent for use? YES / NO (AHPRA + Privacy Act critical for dental / healthcare)

Any NO → remove.

## Industry-Specific No-Invention Callouts

### Dental / Healthcare

- Never invent a dentist / practitioner. Never invent their credentials, university, or specialty registration.
- Never invent patient testimonials — AHPRA restricts testimonials to specific conditions and requires patient consent regardless.
- Never invent before-and-after outcomes.
- Never claim "specialist" status unless the practitioner is on AHPRA's specialist register.
- Never claim procedure success rates specific to the clinic unless documented.

### Pest Control

- Never invent a lead technician or their certifications.
- Never invent APVMA product registration numbers.
- Never invent state licence numbers.
- Never invent site-observation case studies.
- Never invent warranty statistics ("94% of our termite jobs come back for reinspection") unless client has documented this.

### Trades

- Never invent state licence numbers or Master Builders / Master Plumbers registration.
- Never invent completed-project counts.
- Never invent warranty terms.

### Ecommerce

- Never invent customer reviews.
- Never invent "bestseller" or "top-rated" claims not backed by real data.
- Never invent product test results.
- Never invent competitor comparison outcomes.

### SaaS

- Never invent customer count, ARR, MAU, or usage stats.
- Never invent case study outcomes.
- Never invent integration lists.

### Local Business

- Never invent "family-owned since [year]".
- Never invent local awards or community recognitions.
- Never invent employee counts or operational scale.

## Primary-Source-Only Citation Rule (v3.4 — Batch H)

**When content cites external authority, it cites the primary source, not folklore.**

The failure mode this rule prevents: SEO content that claims "best practice recommends X" or "studies show Y" without a traceable primary source. That kind of vague authority claim is invention. It sounds authoritative but cites nothing verifiable.

### The rule

Every external citation in OSDM-produced content must be to one of these primary source classes:

**Regulatory / statutory sources (Australia)**

- AHPRA Advertising Guidelines and Position Statements (dental / healthcare) — cite the specific guideline title + date
- APVMA product label directions (pest control chemistry) — cite the specific APVMA registration number + product name
- Australian Standards (e.g. AS 3660.1 for termite management, AS/NZS for other verticals) — cite the specific standard number + edition year
- ACCC guidance and Australian Consumer Law provisions — cite the ACCC page or the ACL section
- TGA guidance for therapeutic goods / cosmetics — cite the specific TGA reference

**Search-platform authoritative sources**

- Google Search Central official documentation (structured data reference, quality guidelines, Search Quality Rater Guidelines) — cite the specific developers.google.com URL and access date
- Google's AI Optimization Guide (canonical statement that AEO and GEO are rebranded SEO) — cite the specific developers.google.com URL
- Bing Webmaster documentation for Bing-specific claims

**Peer-reviewed / professional-body sources**

- Peer-reviewed journal articles — cite journal name, article title, year, DOI where available
- Australian Dental Association (ADA) patient info — cite specific ADA URL and access date
- Royal Australasian College of Dental Surgeons (RACDS) — cite specific document
- Professional body publications for the relevant vertical (pest control industry bodies, trades associations)

**Client's own captured sources**

- Client-supplied case studies with documented consent
- Client-supplied testimonials with documented consent
- Client's own bio + credentials pages (verified by URL and access date)

### What is NOT a primary source

- "Best practice recommends..." with no named source
- "Industry standard is..." with no named body
- "Studies show..." without journal + year + DOI
- "Experts agree..." without named experts
- "Research indicates..." without cited research
- Wikipedia (aggregator, not primary — use its cited sources instead)
- SEO industry blogs (secondary — check their primary sources instead)
- Reddit / forum threads (anecdotal, not primary)
- AI Overview summaries (aggregator, not primary — check its cited sources instead)
- Competitor pages (competing claim, not authoritative source)

### Enforcement mechanism

Content-producing skills that cite external authority must produce a **citation trace** as part of their output:

```
Claim: "AHPRA prohibits the use of testimonials in advertising regulated health services."
Primary source: AHPRA — Advertising a regulated health service (section 5.2)
URL: https://www.ahpra.gov.au/Resources/Advertising-hub/Advertising-guidelines-and-other-guidance/Advertising-guidelines.aspx
Access date: [date content was produced]
```

Every external claim in the shipped deliverable must have a citation trace. QA item 1 (Accuracy) of `final-master-qa-checklist.md` verifies this.

### Practical exception — category-level generic statements

Not every sentence needs a citation trace. Category-level generic statements ("dental implants replace missing tooth roots with titanium posts placed into the jawbone") are common knowledge in the vertical and do not need primary-source citation. The rule targets specific claims that assert authority — timings, statistics, "best practice", expert consensus, standard-of-care, regulatory positions, warranty implications.

The test: **Could this specific claim be wrong? If yes, cite. If it's the definition of the thing itself, no citation needed.**

"Dental implants replace tooth roots" — definitional, no citation needed.
"Dental implant success rates exceed 95% at 10 years for non-smokers" — specific claim, requires primary source (peer-reviewed journal + DOI).

### Why this matters for AI Overview / ChatGPT / Perplexity citation

Google's AI Optimization Guide and Perplexity's citation model both weight content that cites verifiable primary sources higher than content that makes claims without traceable authority. Primary-source-only citation isn't just a compliance rule — it's a citability signal to AI search systems.

---

## Enforcement

All content-producing skills reference this document as a hard gate. The `ahpra-compliance-reviewer` specifically checks for invented claims as part of its review process (v1.1 update — see the reviewer's SKILL.md invented-claims section).

The `seo-master` orchestrator surfaces this rule in every content-producing workflow's quality-control step.

## The Test

Before any content ships, ask: **"Could a journalist doing a fact-check on this content find a real source for every specific claim about the client?"** If any claim would fail that test, it should either be removed, generalised, or flagged for client input — not shipped as-is.
