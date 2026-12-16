# SEO Client Classifier v1.3

Entry-point skill for the OSDM agency SEO system. Every SEO task starts here.

## What's new in v1.3

**Expanded triggers for dental and pest_control** based on real OSDM client service lists.

- **Dental**: 69 triggers (was 20 in v1.2, 7 in v1.1). Now covers general, cosmetic, implants, orthodontics, restorative, endodontics, periodontics, prosthodontics, oral surgery, paediatric, sedation, sleep, TMJ.
- **Pest control**: 86 triggers (was 15 in v1.2, misclassified in v1.1). Now covers all residential (termite, cockroach, ant, spider, rodent, bed bug, borer, mosquito, wasp, silverfish, moth, flea, mite, possum, fox, bird), all commercial verticals (HACCP, aged care, hospital, food industry, factories, warehouses, government, strata, construction, farming, real estate, tenders), plus end-of-lease and pre-purchase inspection.
- Added `food-safety-standards` to pest control compliance layers (for HACCP verticals).
- Added notes block on pest_control industry for commercial-vertical disclosure and AS 3660.1 termite requirements.

## What's new in v1.2

- Fixed the pest-control silent-failure bug from v1.1 (pest control was misclassified as local_business).
- Added `pest_control`, `trades`, `saas` industries.
- Added explicit `industry_filename` output so specialist skills load the correct industry-rules file.
- New compliance layers: APVMA, TGA, ACL, state licensing.

## Supported industries

dental · healthcare · pest_control · ecommerce · trades · local_business · saas · other

## Trigger coverage summary

| Industry | Triggers | Compliance |
|---|---|---|
| dental | 69 | AHPRA + National Law |
| pest_control | 86 | APVMA + AS 3660.1 + Consumer Law + food safety |
| trades | 19 | Consumer Law + state licensing |
| local_business | 19 | Australian Consumer Law |
| healthcare | 18 | AHPRA + Therapeutic Goods |
| ecommerce | 14 | Australian Consumer Law |
| saas | 12 | none |
| other | 0 | none — ask user |

## Files

- `SKILL.md` — skill entry with YAML frontmatter
- `client-industry-rules.yaml` — 8 industries with triggers, modules, filename map
- `compliance-routing.yaml` — AHPRA, APVMA, Therapeutic Goods Act, Consumer Law, state licensing rules
- `output-schema.yaml` — required and optional output fields
- `examples/` — one worked example per industry

## Version history

- v1.0 — initial classifier (dental only)
- v1.1 — evidence priority rules, memory-only prevention
- v1.2 — pest_control / trades / saas added, filename mapping, expanded compliance
- **v1.3** — dental (7→69) and pest_control (15→86) triggers expanded to match real OSDM client services
