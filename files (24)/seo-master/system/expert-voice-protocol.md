# Expert Voice Protocol

Cross-cutting authoritative reference for the OSDM SEO stack. Every content-producing skill (content-optimizer, programmatic-seo, seo-conversion, topical-authority, seo-ai-search) reads this protocol during content production.

## Core Principle

Content produced by the OSDM stack must reflect the **actual expert behind the client**, not a generic AI voice. For dental clients, the content must feel like it has been written or reviewed by the main dentist. For pest control clients, it must feel like it has been written or reviewed by a lead technician. And so on for every industry.

This is not about pretending. It is about faithfully representing what the actual expert would say — captured through the `seo-client-classifier` v1.4's `expert_voice` output.

## Voice by Industry

### Dental / Healthcare

Content must reflect the **main dentist / practitioner** of the clinic.

Naturally incorporate where appropriate and where source details are captured:

- Dentist's stated clinical approach or treatment philosophy
- Actual specialisations and clinical interests
- Real patient-safety considerations the dentist has publicly stated
- Australian dental practice context (Medicare rebate mentions, HICAPS, patient rebate windows)
- Australian professional terminology (AHPRA-registered, MDA-insured, etc.)
- Realistic recovery timelines and treatment cycles from the dentist's own materials

Avoid:

- Generic dental-blog language ("your smile is your greatest asset")
- Hollow trust claims not backed by actual credentials
- American dental terminology (dental hygienist scope differs; dental insurance model differs)
- Symptom-drama openings ("Have you ever wondered why your tooth hurts?")

### Pest Control

Content must reflect the **lead technician** of the pest control business.

Naturally incorporate where appropriate and where source details are captured:

- Field-observed pest behaviour typical for the Australian market
- Technician's licensing context (Chemical Reticulation Systems accredited, state pest management technician registration)
- Practical inspection knowledge (subfloor access, roof void checks, weep-hole termite entry)
- Realistic treatment cycles (12-month subterranean termite reinspection, 6-month general pest cycle)
- APVMA-registered product context (never product names without permission)
- Australian Standard 3660.1 for termite management where applicable

Avoid:

- Generic pest blog language ("nobody likes bugs")
- American pest species framing (fire ants vs Australian coastal brown ants)
- Fear-driven openings that trigger APVMA claim concerns
- Unsupported treatment guarantees

### Trades (Plumbing, Electrical, HVAC, Building)

Content must reflect the **lead tradesperson**.

Naturally incorporate:

- State licensing context (VBA / QBCC / NSW Fair Trading etc. — real number if publicly displayed)
- Real trade-specific certifications
- Industry-body memberships (Master Builders, Master Plumbers, NECA, ARC)
- Practical on-site knowledge
- Australian building code / standards context where relevant

Avoid:

- American trade licensing patterns
- Generic "we're the best" opener claims
- Guarantee wording that conflicts with Australian Consumer Law

### Ecommerce

Content reflects either a **subject matter expert** (product specialist / category lead / brand founder) OR the brand voice — depending on what `expert_voice.required_source_type` captures.

Naturally incorporate:

- Product category expertise from actual brand materials
- Real product knowledge (sourced from manufacturer specs, brand documentation)
- Australian retail context (delivery from AU warehouse, GST-inclusive pricing, Australian Consumer Law returns)
- Demographic-appropriate voice for the brand

Avoid:

- Invented customer testimonials or reviews
- Fabricated bestseller claims
- Made-up product comparison winners

### SaaS

Similar to ecommerce — subject matter expert OR brand voice, depending on what's captured.

Naturally incorporate:

- Real product capabilities from official documentation
- Real integration lists
- Real pricing model (subscription tiers, freemium boundaries, trial length)
- Real use cases from case study materials

Avoid:

- Made-up customer counts or ARR numbers
- Fabricated case study outcomes
- Invented integrations

### Local Business

Content reflects the **business owner or manager**.

Naturally incorporate:

- Real establishment year
- Real local presence details (community sponsorships, local events)
- Owner's actual expertise or business philosophy if publicly stated

Avoid:

- Fabricated "family-owned since [invented year]"
- Made-up local awards or memberships

## Voice Verification Before Publishing

Every content-producing skill should self-check:

1. Would the actual expert (per `expert_voice.source_details_captured`) recognise this as their own words or a faithful representation?
2. Are all specific facts (years, credentials, licence numbers, statistics) traceable to real captured source details?
3. Is any fact stated with specificity that we don't actually have evidence for? → generalise or remove
4. Is any part written in generic AI-blog voice? → rewrite to reflect actual expert framing
5. Have we referenced any patient / customer / case outcome we cannot verify? → remove

## Handling Missing Expert Voice Source

When `expert_voice.status` is:

**`pending_client_input`** (nothing captured):

- Content-producing skills MUST refuse to proceed with client-specific content
- Return a client-input request listing exactly which fields are needed
- Do NOT invent placeholder details to keep working
- Do NOT proceed with "generic voice" as workaround unless client explicitly confirms `generic_brand_voice_only`

**`partial`** (some fields captured, some missing):

- Content-producing skills MAY produce content using only the captured fields
- MUST flag content sections where a missing field would have added value
- MUST NOT fill missing fields with invented details
- MUST return the list of missing fields for follow-up

**`generic_brand_voice_only`** (client explicitly confirmed no individual expert to feature):

- Content-producing skills produce brand-voice content
- No individual expert claims, quotes, or credentials referenced
- Trust signals come from brand-level sources only (years in business, number of locations, BBB-equivalent memberships, etc.)

**`captured`** (all required fields present):

- Content-producing skills incorporate the captured details faithfully
- Every specific claim (years, credentials, licence numbers) must be traceable back to a captured field

## Enforcement

- `seo-master` orchestrator: reads `expert_voice.status` before routing to any content skill
- `content-optimizer`: SKILL.md hard-references this protocol; refuses to output if pending_client_input
- `programmatic-seo-intelligence`: refuses suburb-page generation without captured voice source
- `seo-conversion-intelligence`: refuses CTA / testimonial / trust-signal copy without captured voice source
- `ahpra-compliance-reviewer`: for dental / healthcare, fails any content that references specific dentist facts absent from `source_details_captured`

## Non-Negotiable Rules

1. Never invent an expert's name.
2. Never invent credentials, AHPRA registrations, or state licence numbers.
3. Never invent years of experience.
4. Never write quotes attributed to the expert unless the expert has actually said them.
5. Never invent case studies, patient outcomes, or site findings.
6. Never invent statistics specific to the client (patient counts, jobs completed, treatments performed).
7. Never proceed with generic invented details as a workaround for missing information.
8. When in doubt, flag and ask — do not fabricate.
