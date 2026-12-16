---
name: seo-client-classifier
description: Classifies SEO clients by industry AND captures the expert voice source before any SEO workflow runs. Use as the mandatory first step for every new SEO task, audit, strategy, recovery job, or content plan. Distinguishes dental, healthcare, pest control, ecommerce, trades, local business, SaaS, and other — determines which compliance layers apply (AHPRA for dental/healthcare, APVMA for pest control, TGA for healthcare, Consumer Law for commercial content, state licensing for trades) — AND captures the actual expert (main dentist, lead technician, lead tradesperson, subject matter expert) whose voice content must reflect. Uses current website evidence, business information, and explicit user confirmation only — never uses previous memory as primary classification evidence, never invents expert-voice source details. If the expert voice cannot be captured from evidence, flags status as pending_client_input which HARD STOPS downstream content skills until resolved.
---

# SEO Client Classifier v1.4

Entry-point skill for the OSDM agency SEO system.

## What's New in v1.4

v1.4 adds **expert voice source capture** to every classification run. The industry classification alone was not enough — content-producing skills also need to know WHOSE voice the content should reflect. This is now captured as a first-class field in the classifier output (see `output-schema.yaml → expert_voice`).

Without this field, downstream content skills either:
- produced generic AI-sounding content that didn't reflect the actual dentist / technician / expert, or
- were free to invent names, credentials, or observations to fill the gap.

Neither is acceptable. v1.4 makes the expert voice source a required output.

## Purpose

Identify a client's industry with high confidence **before** any SEO workflow runs, route the correct compliance and specialist modules based on that classification, AND capture the expert voice source that content-producing skills must honour.

## Why This Exists

Specialist SEO skills load different rules per industry — a pest control page has different topic patterns, schema needs, and compliance flags than a dental page. If classification is wrong or missing, the wrong industry-rules file gets loaded downstream and the entire recommendation set becomes generic (silent failure). This skill prevents that.

Additionally, content-producing skills (content-optimizer, programmatic-seo, seo-conversion, topical-authority, seo-ai-search) need to reflect the actual expert behind the client — the main dentist, lead technician, lead tradesperson, or subject matter expert. Without this information captured upfront, content becomes generic or (worse) invented. v1.4 enforces the capture step.

## Mandatory Evidence Rule

Never use previous conversation memory or project history as primary classification evidence.

**Evidence priority (highest first):**

1. Official website evidence (homepage copy, service pages, footer, about page)
2. Business information and official listings (GBP, LinkedIn, ABN lookup)
3. User-provided project information (in the current session)
4. Explicit user confirmation
5. Previous memory — only as supporting context, never as override

Previous memory MUST never override current website evidence.

## Supported Industries (v1.4)

| Industry key | Filename in specialists | Compliance | Expert voice source |
|---|---|---|---|
| `dental` | `dental.md` | AHPRA + National Law advertising | Main dentist |
| `healthcare` | `healthcare.md` | AHPRA + Therapeutic Goods Act | Main practitioner |
| `pest_control` | `pest-control.md` | APVMA + AS 3660.1 + Consumer Law + state licensing | Lead technician |
| `trades` | `trades.md` | Consumer Law + state licensing (VBA, QBCC, etc.) | Lead tradesperson |
| `ecommerce` | `ecommerce.md` | Australian Consumer Law | Subject matter expert or brand voice |
| `local_business` | `local-business.md` | Australian Consumer Law | Business owner or manager |
| `saas` | `saas.md` | Consumer Law + Privacy Act | Subject matter expert or brand voice |
| `other` | *(none — skill defaults)* | Consumer Law | Unknown — must ask user |

See `client-industry-rules.yaml` for full triggers, enabled modules and filename map.

## Classification Process

1. Review available business information from evidence sources 1–4 above.
2. Match against industry triggers in `client-industry-rules.yaml`.
3. Assign industry key + confidence level.
4. Load compliance layers from `compliance-routing.yaml`.
5. **Capture expert voice source** (v1.4 mandatory step).
6. Return the full output shape per `output-schema.yaml`.

## Expert Voice Source Capture (v1.4)

For each industry, capture:

**Dental / Healthcare:**
- Main dentist / practitioner name (real, from website "about" page or client confirmation)
- AHPRA registration number
- Qualifications (BDS, MDS, specialty registrations, university)
- Years in practice (if publicly stated)
- Clinical interests / focus areas
- Source URL where verified

**Pest control / Trades:**
- Lead technician / tradesperson name (real, from website)
- Certifications (Chemical Reticulation Systems, Australian Standards, technician registration)
- State licence number (VBA, QBCC, Fair Trading, etc.)
- Years of field experience (if publicly stated)
- Specialisations (termite, commercial, residential, HACCP, etc.)
- Source URL where verified

**Ecommerce / SaaS:**
- Subject matter expert (product specialist, category lead, brand founder) — or explicit confirmation that content uses brand voice only
- Credentials or product expertise where applicable
- Source URL where verified

**Local business:**
- Owner or manager name
- Business establishment year
- Distinguishing local credibility signals
- Source URL where verified

**If any required source detail cannot be captured from evidence:**

- Set `expert_voice.status = partial` (some captured, some missing) or `pending_client_input` (nothing captured)
- List the exact missing fields
- **NEVER invent to fill the gap**
- **Downstream content skills MUST refuse to proceed until resolved**

The classifier itself does not stop — it hands back the flagged status. It is up to the orchestrator (`seo-master`) to enforce the hard stop.

## Hard Rules (Non-Negotiable)

1. **Never invent expert names.** If the website does not show the main dentist, the classifier does not make one up.
2. **Never invent credentials.** Real AHPRA registration numbers, real state licence numbers, real qualifications only — from verifiable sources.
3. **Never invent years of experience.** Real numbers from the client's own materials, or nothing.
4. **Never invent clinical observations, technician site findings, or case studies.**
5. **If information is unavailable, flag it.** Every downstream skill respects the flag.
6. **Previous memory is not evidence.** Even if a past session mentioned "Dr. X has 20 years' experience," the current classification run must verify from current website evidence.

## Output

Full output shape defined in `output-schema.yaml`. Consumed by:

- `seo-master` (orchestrator — enforces expert voice gate before routing to content skills)
- `content-optimizer` (refuses to produce content if expert voice pending)
- `programmatic-seo-intelligence` (refuses suburb-page generation if expert voice pending)
- `seo-conversion-intelligence` (refuses CTA copy if expert voice pending)
- `ahpra-compliance-reviewer` (fails content that references specific facts absent from captured source details)
- Every other specialist skill (uses `filename_map` to load correct industry-rules)

## Integrations

- **Feeds into:** every specialist skill in the OSDM stack
- **Data sources:** client website (crawl), GBP, ABN lookup, LinkedIn, user session confirmation
- **Never used as source:** previous conversation memory as primary evidence

## Status Note

v1.4 introduces `expert_voice` as a required output field. Downstream skills' industry-rules files should be updated to enforce the expert voice + no-invention rules — this is implemented in `content-optimizer/industry-rules/*.md` and in the master `system/expert-voice-protocol.md` + `system/no-invention-rules.md` documents.

---

**Stack version**: v4.5 (2026-09-17)  
**Part of**: OSDM SEO Stack — 27 skills
