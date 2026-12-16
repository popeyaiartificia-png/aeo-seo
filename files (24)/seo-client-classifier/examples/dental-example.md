# Example: Dental Client Classification

## Input
**Client:** Warner Lakes Dental
**Website:** warnerlakesdental.com.au

## Evidence Gathered
- Homepage: general dentistry, dental implants, All-on-4 Brisbane
- Services: implants, veneers, Invisalign, teeth whitening, root canal
- GBP category: Dentist
- AHPRA-registered dentists listed on team page

## Classification Output

```yaml
industry: dental
industry_filename: dental.md
client_filename: warner-lakes-dental-rules.md  # NEW v4.2 — specific client rules
confidence: high
evidence_used:
  - homepage_services_list
  - gbp_category_dentist
  - team_page_ahpra_dentists
compliance_requirements:
  - ahpra
  - national_law_advertising
  - australian_consumer_law
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - local-seo-intelligence
  - seo-competitive-intelligence
  - seo-ai-search-intelligence
  - ahpra-compliance-reviewer   # MANDATORY for dental
  - seo-reporting-intelligence
disabled_modules: []
```

## Key Rules Applied

- AHPRA review is a **hard gate** — no dental content may be published without passing this reviewer.
- Testimonials, before/after photos, "best/leading/expert" language, guarantees, and specific outcome claims must all pass compliance.
