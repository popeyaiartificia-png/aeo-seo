# Healthcare (non-dental) Routing

When `seo-client-classifier` returns industry = `healthcare` (physio, chiro, psych, dietitian, GP, medical specialists), the master orchestrator loads this routing.

## Mandatory Compliance Layer

**AHPRA + TGA gates** on every content-touching action:

- **AHPRA:** advertising restrictions on health services (same rules as dental)
- **TGA:** therapeutic goods advertising restrictions where products/devices are mentioned
- **`ahpra-compliance-reviewer` is a HARD GATE** — same enforcement as dental

## Skill Bundle

Identical routing to dental — see `dental-routing.md`. Differences:

- Schema uses `MedicalBusiness`, `MedicalClinic`, `Physician`, `MedicalSpecialty` types (not `Dentist`)
- Practitioner-registration and specialist college affiliations are the E-E-A-T signals (RACGP, ACRRM, AAPP, APS, APPI, etc. depending on discipline)
- TGA layer stacks on top of AHPRA when devices, medicines, or therapeutic claims are involved

## Not Recommended for Healthcare

Same as dental — `programmatic-seo-intelligence` suburb-farming pattern typically blocked at AHPRA gate.

## Client Portfolio References

Currently no active healthcare (non-dental) clients in the OSDM portfolio — pattern documented for future onboarding.
