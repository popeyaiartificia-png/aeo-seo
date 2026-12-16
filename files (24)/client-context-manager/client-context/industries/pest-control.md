# Pest Control Industry Rules — Content Optimizer

Loaded when `seo-client-classifier` returns industry = `pest_control`. Every content edit, brief, or rewrite passes through these rules.

## Expert Voice Requirement (from classifier v1.4 + master expert-voice-protocol.md)

**All pest control content must reflect the lead technician of the business.** Not a generic pest-blog voice, not a marketing agency voice — the actual technician's field expertise.

Required input from classifier:
- `expert_voice.required_source_type = lead_technician`
- `expert_voice.source_details_captured` populated with real details

If `expert_voice.status = pending_client_input` → **HARD STOP**. Return client-input request.

### Naturally Incorporate (when captured)

- Lead technician's actual certifications (Chemical Reticulation Systems Accredited, state pest management technician registration)
- State licence number where publicly displayed
- Years of field experience (real numbers only)
- Specialisations — termite, commercial, residential, HACCP, aged care, strata, food industry, construction
- AEPMA / industry-body membership (real memberships only)
- Field-observed pest patterns typical for the client's service area (climate + seasonal patterns are OK — specific site findings are not, unless supplied)

### Voice Markers to Preserve

- Practical field language — "subfloor access", "roof void inspection", "weep-hole entry", "termite mudding"
- Australian pest species framing (subterranean termites, coastal brown ants, German cockroaches, redback spiders)
- Realistic treatment cycles — "12-month subterranean termite reinspection", "6-month general pest cycle"
- APVMA-registered product framing (categories not specific product names unless client permitted)
- Australian Standard 3660.1 for termite management where relevant
- Warranty framing that matches Australian Consumer Law + client's actual policy

### Voice Markers to Avoid

- Generic pest blog language ("nobody likes bugs", "creepy crawlies")
- American species framing (fire ants, palmetto bugs, different termite species profiles)
- Fear-driven openers that risk APVMA claim compliance
- Marketing hyperbole ("guaranteed elimination")
- Unsupported treatment claims

## APVMA + Australian Standard Compliance

Every pest control content output checks:

- No product claims beyond APVMA-approved label
- Termite management content references AS 3660.1 where relevant
- Warranty wording matches Australian Consumer Law + client's actual policy — no "lifetime guarantee" unless client actually offers this
- No banned superlative claims — no "100% effective", "permanent elimination", "world's best"
- Chemical treatment mentions align with technician's actual licensing scope

## No-Invention Rules

Never invent:

- Lead technician's name
- Certifications, state licence numbers, industry-body memberships
- Years of experience
- APVMA product registration numbers for products the client uses
- Site inspection findings or case studies
- Specific customer numbers, jobs completed, or warranty statistics
- Response times ("60-minute callout") unless client has published this
- Awards or recognitions

If missing → flag as `MISSING — CLIENT INPUT REQUIRED` in the brief.

## 7-Verdict System

| Verdict | When to apply |
|---|---|
| **Keep** | Section is accurate, technician-voice, compliant |
| **Edit** | Small fix needed — one claim, one banned word, one wrong statistic |
| **Expand** | Thin vs SERP winners — add category-level depth with cited sources |
| **Shorten** | Bloated / generic filler / repetitive fear-framing |
| **Rewrite** | Off-voice, generic pest-blog voice, non-compliant claims |
| **Remove** | Invented statistics, fabricated case studies, non-compliant claim, cannibalising content |
| **Create new** | Missing seasonal-pattern section, missing FAQ, missing service coverage table |

Every section in audit output tagged with verdict + reason.

## Content Structure — Implementation-Ready Format

Every content-optimizer output ships with this per-section table:

| Section | Current Status | Verdict | Reason | Final Content |
|---|---|---|---|---|
| Hero H1 | "Pest control Melbourne — 100% effective!" | Rewrite | APVMA claim risk + generic voice | [Final H1: technician-voice + APVMA-safe] |
| Service intro | Generic 200 words | Expand | No technician voice, no AS 3660.1 reference | [Final expanded intro with real field context] |
| Fake case study | "John from Werribee had termites..." | Remove | Never captured; fabricated | (removed — flag: request real case studies with customer consent) |
| Seasonal patterns section | Missing | Create new | Category-level information gap | [Final section with cited climate + pest activity data] |

## Programmatic-SEO Interaction

For pest control clients, `programmatic-seo-intelligence` is heavily used (30-50 suburb pages per service). This means expert-voice + no-invention rules must be enforced at scale:

- Each suburb page must reflect real technician's real service in that suburb (if suburb is actually served)
- Never invent "our technician serviced X properties in [suburb] last month"
- Never invent suburb-specific pest infestation data unless from a cited public source
- Generic climate + pest-species-typical-for-region content is fine (from BOM data, state health department data, etc. — cite)

## Australian English + Local Requirements

- "optimise", "colour", "programme"
- Suburb + state naming
- Real Melbourne / Sydney / Brisbane metro suburb lists — not invented suburb names

## Integrations

- Voice source captured by classifier → applied here
- Missing info flagged → surfaced in outputs
- Cannibalisation across 30-50 suburb pages checked via `workflows/cannibalisation-fix-workflow.md`

## Portfolio References

Orbit Pest Control Melbourne (35+ services, 45+ suburbs, HACCP, aged care, strata, construction), Tom's Pest Control Melbourne, Dawson's Pest Control (dawsonspest.com.au), BugFree Pest Control Melbourne.


## Client-Specific Voice Loading (v4.2 — same pattern as dental)

Every pest control client has its OWN voice, verified claims, approved testimonials, pricing constraints, brand system, and plugin skill. Generic pest control rules (this file) apply to ALL pest clients. Client-specific rules OVERRIDE and EXTEND these on a per-client basis.

**Load order** (specific overrides general):

1. `pest-control.md` (this file) — always loaded when industry = pest_control
2. `pest-control-seo-intelligence/industry-rules/<client-slug>-rules.md` — loaded when a specific client is identified
3. `apvma-product-handling-engine.md` + `technician-credential-engine.md` — compliance layer
4. Client-specific plugin skill (mandatory where it exists)

**Client detection:** the classifier writes `client_filename` and `client_slug` into its output when it identifies a specific pest client from:
- Explicit user mention ("Orbit", "Tom's Pest Control", "BugFree", "Dawson's")
- URL domain match (orbitpestcontrol.com.au → orbit-rules.md, etc.)
- Content signature (Prahran VIC address → toms-pest-control-rules.md)
- Previous conversation context

**Registered clients** (see `pest-control-seo-intelligence/industry-rules/_index.md` for full table):

| Client | Slug | File | Plugin skill |
|---|---|---|---|
| Orbit Pest Control Melbourne | `orbit` | `orbit-rules.md` | `orbit-service-page-content` |
| Tom's Pest Control | `toms-pest-control` | `toms-pest-control-rules.md` | `termite-cost-city-analysis` |
| BugFree Pest Control Melbourne | `bugfree` | `bugfree-rules.md` | `bugfree-suburb-page` |
| Dawson's Pest Control | `dawsons` | `dawsons-rules.md` | (general only) |

**Cross-plugin skill exclusion (critical):**

- `orbit-service-page-content` → Orbit ONLY
- `termite-cost-city-analysis` → Tom's Pest Control ONLY
- `bugfree-suburb-page` → BugFree ONLY

Never apply a client-specific plugin skill to a different client. Same command "Write a service page for pest control" produces different outputs depending on which client is identified.

**No-invention rule extends to client-specific facts:** never invent a technician name, VIC Pest Control Operator licence number, published price, testimonial, chemical used, APVMA registration number, or Australian Standard citation for any pest client. If the client-specific file does not capture it, STOP and request from the client.
