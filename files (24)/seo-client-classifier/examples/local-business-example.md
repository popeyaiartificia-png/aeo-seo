# Example: Local Business Client Classification

## Input
**Client:** Auto Mover Australia
**Website:** automover.com.au

## Evidence Gathered
- Interstate car transport service
- Route pages (Sydney to Adelaide, Melbourne to Brisbane, etc.)
- Quote form, phone contact
- Not a trade, not healthcare, not pest control

## Classification Output

```yaml
industry: local_business
industry_filename: local-business.md
confidence: high
evidence_used:
  - service_route_pages
  - quote_form
  - business_type_not_matching_specialised_industries
compliance_requirements:
  - australian_consumer_law
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - local-seo-intelligence
  - seo-competitive-intelligence
  - seo-ai-search-intelligence
  - seo-reporting-intelligence
disabled_modules:
  - ahpra-compliance-reviewer
```

## Note
Local business is the correct fallback for commercial service businesses that don't fit the specialised industries (pest_control, trades, healthcare, dental). Before assigning `local_business`, check whether the client actually fits `pest_control` or `trades` first — those have different rule sets.
