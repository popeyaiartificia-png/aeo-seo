# Dental Industry Rules — Content Optimizer

Loaded when `seo-client-classifier` returns industry = `dental`. Every content edit, brief, or rewrite passes through these rules.

## Expert Voice Requirement (from classifier v1.4 + master expert-voice-protocol.md)

**All dental content must reflect the main dentist of the clinic.** Not a generic AI dental voice, not a marketing agency voice — the actual dentist.

Required input from classifier:
- `expert_voice.required_source_type = main_dentist`
- `expert_voice.source_details_captured` populated with real details from client's own materials

If `expert_voice.status = pending_client_input` → **HARD STOP**. Return client-input request instead of proceeding.

### Naturally Incorporate (when captured in source details)

- Dentist's stated clinical approach or treatment philosophy
- Actual specialisations and clinical interests
- Australian dental practice context — Medicare CDBS eligibility, HICAPS on-the-spot claims, patient rebate windows
- Actual treatment timelines from the dentist's own patient education materials
- The dentist's real approach to nervous patients, complex cases, or specific patient groups

### Voice Markers to Preserve

- Australian dental terminology — "check-up and clean" not "dental exam", "wisdom teeth" not "third molars" in patient-facing copy
- AHPRA-registered / MDA-insured framing where appropriate
- Australian rebate + insurance context
- Patient-centred framing that matches how the actual dentist speaks

### Voice Markers to Avoid

- Generic dental-blog language ("your smile is your greatest asset", "we all want a beautiful smile")
- American dental terminology or insurance model references
- Hollow trust claims not backed by real credentials
- Symptom-drama openings ("Have you ever wondered why your tooth hurts?")
- Marketing-agency voice ("At [Clinic Name], we believe...")

## AHPRA Compliance (hard gate)

Every dental content output MUST route through `ahpra-compliance-reviewer` before it ships.

Banned or restricted words to check for during draft:

- "best", "leading", "expert", "specialist" (specialist restricted to AHPRA specialist register)
- "painless", "risk-free", "guaranteed", "permanent"
- "cheapest", "most affordable"
- "world-class", "state-of-the-art" (superlatives)
- "act now", "limited time", "hurry" (pressure tactics)
- "cure", "fix" (in outcome context)

Restricted content patterns:

- Testimonials — AHPRA restricts testimonials, especially for clinical outcomes; check with reviewer
- Before-and-after photos — heavily restricted for cosmetic/clinical outcomes
- Success rate percentages specific to the clinic (unless documented + AHPRA-safe)
- Comparisons with other practitioners
- Discount / free offer framing that could constitute inducement



## Client-Specific Voice Loading (v4.2 — parallel to pest control model)

Every dental client has its OWN voice, USPs, warranty terms, AHPRA history, and design system. Generic dental rules (this file) apply to ALL dental clients. Client-specific rules OVERRIDE and EXTEND these on a per-client basis.

**Load order** (specific overrides general):

1. `dental.md` (this file) — always loaded when industry = dental
2. `dental-clients/<client-slug>-rules.md` — loaded when a specific client is identified
3. `ahpra-compliance-reviewer` — hard gate before publish (never bypassed)

**Client detection:** the classifier writes `client_filename` into its output when it identifies a specific dental client from:
- Explicit user mention ("Warner Lakes Dental", "Coolamon", "MID", etc.)
- URL domain match (warnerlakesdental.com.au → warner-lakes-dental-rules.md)
- Content signature (Dr Nimesh Patel bio text → timeless-smiles-dental-rules.md)
- Previous conversation context

**Registered clients** (see `dental-clients/_index.md` for full table):

Detailed rules (data captured):
- Warner Lakes Dental (`warner-lakes-dental-rules.md`)
- Coolamon Dental Centre (`coolamon-dental-rules.md`)
- Hashtag Dentist (`hashtag-dentist-rules.md`)
- Kedron Family Dental (`kedron-family-dental-rules.md`)
- Timeless Smiles Dental (`timeless-smiles-dental-rules.md`)
- My Implant Dentist / MID (`my-implant-dentist-rules.md`)
- Moorooka Dental Care (`moorooka-dental-care-rules.md`)
- Macquarie Dental (`macquarie-dental-rules.md`)
- Capalaba Dental Surgery (`capalaba-dental-surgery-rules.md`)
- Island Dental Hobart (`island-dental-hobart-rules.md`)

Stub rules (awaits client input — do not proceed without capture):
- Aspley Elite Dental (`aspley-elite-dental-rules.md`)
- Perth Dental Rooms (`perth-dental-rooms-rules.md`)
- Ashgrove West Dental (`ashgrove-west-dental-rules.md`)
- Focus Dental Group (`focus-dental-group-rules.md`)
- Wattle Park Dental (`wattle-park-dental-rules.md`)

**Unknown dental client:** if the classifier cannot match to any registered client, it must:
1. Ask the user to identify the client
2. Recommend creating a stub file for the new client
3. NOT proceed with content until the client is registered (even at stub level)

**No-invention rule extends to client-specific facts:** never invent a dentist name, AHPRA registration number, procedure count, USP, or warranty term for any client. If the specific client file does not capture it, STOP and request from client.

## No-Invention Rules (from master no-invention-rules.md)

Never invent:

- The dentist's name if not on the website
- AHPRA registration number
- Qualifications (BDS, MDS, specialty college memberships)
- University attended
- Years in practice
- Fellowship or membership status
- Patient testimonials
- Case studies or before/after scenarios
- Success rate statistics for the clinic
- Awards or recognitions

If missing → flag as `MISSING — CLIENT INPUT REQUIRED` in the brief. Do not proceed with fabricated placeholders.

## 7-Verdict System (mandatory per-section decision)

Every section of an existing dental page gets one of these verdicts. Never edit-first, decide-first:

| Verdict | When to apply | Example |
|---|---|---|
| **Keep** | Section is accurate, AHPRA-safe, on-brand, reflects dentist voice | Well-written service intro that AHPRA-clears |
| **Edit** | Section is mostly right but has a specific problem to fix | Meta description has "best dentist" — swap to compliant wording |
| **Expand** | Section is thin vs SERP winners; add depth without invention | 200-word procedure section → expand to 400-500 with cited category info |
| **Shorten** | Section is bloated / repetitive / dilutes intent | 8 paragraphs of generic filler before treatment info |
| **Rewrite** | Section is misaligned, off-voice, or AHPRA-risky throughout | Old copy with multiple banned words + generic voice |
| **Remove** | Section is redundant / duplicated elsewhere / outdated / non-compliant | Fake testimonial block, outdated fee claim, competitor mention |
| **Create new** | Section is missing but SERP winners have it, or user intent requires it | Missing FAQ block, missing "what to expect" section |

Every section in the audit output must be tagged with one of these verdicts + reason.

## Content Structure — Implementation-Ready Format

Every content-optimizer output must ship as an implementation-ready file with this table format for every affected section:

| Section (H2 / H3 / element) | Current Status | Verdict | Reason | Final Content |
|---|---|---|---|---|
| Hero H1 | "Best cosmetic dentist Brisbane" | Rewrite | AHPRA-restricted "best"; missing entity clarity | [Final H1: "Cosmetic dentistry in Brisbane — patient-focused care with Dr [Name]"] |
| Meta description | Missing | Create new | Not present in current head | [Final 150-160 char meta description with target keyword + booking CTA] |
| Services intro paragraph | 3 sentences generic | Expand | Below SERP winner depth; no dentist voice | [Final expanded paragraph incorporating captured expert voice] |
| Fake testimonial block | 3 fabricated quotes | Remove | AHPRA breach + never captured | (removed — flag: request real testimonials with patient consent) |
| FAQ block | Missing | Create new | AI Overview + PAA opportunity | [5 real Q&As drawn from PAA + Ahrefs Questions, category-level answers cited to sources] |

## Australian English Requirements

- "optimise" not "optimize", "colour" not "color", "programme" not "program", "practise" (verb) / "practice" (noun)
- Australian dental practice conventions — Medicare CDBS, HICAPS, private health rebates, NDIS
- Suburb + state naming — "Brisbane, QLD" not "Brisbane, QLD, Australia" in headers
- Time expressed in 24-hour or "am/pm" (no dots — "9am not 9 a.m.")

## Integrations

- Every draft → `ahpra-compliance-reviewer` (mandatory gate)
- Voice source captured by classifier → applied here
- Missing info flagged → surfaced in `outputs/content-audit-template.md`
- Cannibalisation check → `workflows/cannibalisation-fix-workflow.md`

## Portfolio References

Warner Lakes Dental, Coolamon Dental Centre, Timeless Smiles Dental, Hashtag Dentist, Kedron Family Dental, Macquarie Dental, Moorooka Dental Care, Aspley Elite Dental, Perth Dental Rooms, My Implant Dentist.
