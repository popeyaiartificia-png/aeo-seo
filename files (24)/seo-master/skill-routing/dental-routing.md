# Dental / Healthcare Routing

When `seo-client-classifier` returns industry = `dental` or `healthcare`, the master orchestrator loads this routing.

## Mandatory Compliance Layer

**`ahpra-compliance-reviewer` is a HARD GATE** on every content-touching action:
- No dental / healthcare content ships without AHPRA clearance
- Applies to: content-optimizer output, implementation-manager approval step, experimentation variants, programmatic-seo (which is generally NOT recommended for dental — AHPRA typically blocks suburb-farming)

## Skill Bundle

| Layer | Skill | Notes |
|---|---|---|
| Entry | seo-client-classifier | Confirms industry, loads `industry-rules/dental.md` in specialists |
| Compliance | ahpra-compliance-reviewer | Hard gate — every content variant clears before publish |
| Foundation | technical-seo-auditor | Higher CWV thresholds (patients on mobile in-clinic) |
| Foundation | keyword-research-intelligence | AHPRA-safe title/meta wording — no "best/leading/expert" |
| Foundation | content-optimizer | Dental industry-rules + AHPRA gate on every output |
| Foundation | internal-linking-intelligence | Money-page support for booking pages |
| Foundation | schema-intelligence | Dentist / MedicalBusiness types, review markup safety (Google 2019 rule) |
| Local | local-seo-intelligence | GBP + service pages, medical specialty categories |
| AI | seo-ai-search-intelligence | YMYL sensitivity, E-E-A-T signals dominate AI Overview citations |
| Authority | authority-building-intelligence | AHPRA-safe expert positioning — no unsupported claim language |
| Authority | topical-authority-intelligence | Condition-explainer → treatment cluster architecture |
| Tactical | serp-domination-intelligence | Per-keyword campaigns for booking-driving terms |
| Conversion | seo-conversion-intelligence | Booking-first flow, AHPRA-safe CTAs (no "act now" pressure) |
| Lifecycle | seo-experimentation-intelligence | Every variant clears AHPRA BEFORE test deployment |
| Lifecycle | seo-implementation-manager | AHPRA-approval step in every content ticket |
| Lifecycle | seo-reporting-intelligence | Dental reporting industry-rules, new-patient acquisition angle |
| Lifecycle | seo-forensics-recovery-intelligence | YMYL core update sensitivity — E-E-A-T recovery focus |
| Wrapper | seo-automation-workflow | Dental industry-routing, AHPRA gate in sprint QA |

## Not Recommended for Dental

- `programmatic-seo-intelligence` — AHPRA gate blocks the suburb-farming pattern used in pest control / local services. Individual location pages are fine when hand-crafted through content-optimizer + AHPRA reviewer, not template-generated.

## Client Portfolio References

Warner Lakes Dental, Coolamon Dental Centre, Timeless Smiles Dental, Hashtag Dentist, Kedron Family Dental, Macquarie Dental, Moorooka Dental Care, Aspley Elite Dental, Perth Dental Rooms, My Implant Dentist.
