# Example: Pest Control Client Classification

## Input
**Client:** Orbit Pest Control Melbourne
**Website:** orbitpestcontrol.com.au

## Evidence Gathered
- Homepage headline: "Melbourne's trusted pest control specialists"
- Service pages: termite control, rodent control, cockroach control, ant control, spider control
- Technicians described as APVMA-registered
- Google Business Profile category: Pest Control Service
- Service area: Melbourne metropolitan + surrounding suburbs

## Classification Output

```yaml
industry: pest_control
industry_filename: pest-control.md
client_filename: orbit-rules.md         # v4.2 — loaded from pest-control-seo-intelligence/industry-rules/
client_slug: orbit
client_data_depth: detailed
confidence: high
evidence_used:
  - homepage_service_list
  - gbp_category
  - apvma_registration_mention
  - service_area_pages
compliance_requirements:
  - apvma_label_rules
  - australian_standard_3660_1
  - australian_consumer_law
client_specific_plugin_skill: orbit-service-page-content  # MANDATORY for Orbit service pages

enabled_modules:
  - technical-seo-auditor
  - local-seo-intelligence
  - programmatic-seo-intelligence
  - seo-competitive-intelligence
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - seo-ai-search-intelligence
  - seo-reporting-intelligence
disabled_modules:
  - ahpra-compliance-reviewer   # NOT healthcare — do not run AHPRA review
```

## Key Rules Applied

1. Pest control is a **separate industry**, not local business. The v1.1 bug was classifying it as `local_business`, which meant specialist skills never loaded their `pest-control.md` industry rules.
2. AHPRA does NOT apply — pest control is not a regulated health profession.
3. APVMA label rules DO apply to any chemical/product efficacy claims.
4. Programmatic SEO is enabled because pest control clients typically have 30–50+ suburb pages.

## Downstream Effect

When `seo-master` routes this classification to specialist skills, each will load:
- `content-optimizer/industry-rules/pest-control.md`
- `local-seo-intelligence/industry-rules/pest-control.md`
- `seo-competitive-intelligence/industry-rules/pest-control.md`
- etc.

Not `local-business.md`.
