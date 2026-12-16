# Example: Healthcare Client Classification (non-dental)

## Input
**Client:** Melbourne Physio & Rehab
**Website:** melbournephysioclinic.com.au

## Evidence Gathered
- Homepage: "AHPRA-registered physiotherapists"
- Services: sports injury rehab, post-surgical rehab, chronic pain management
- GBP category: Physiotherapist
- Team page: 4 physios with AHPRA registration numbers

## Classification Output

```yaml
industry: healthcare
industry_filename: healthcare.md
confidence: high
evidence_used:
  - homepage_ahpra_registered_mention
  - gbp_category_physiotherapist
  - team_ahpra_numbers
compliance_requirements:
  - ahpra
  - national_law_advertising
  - therapeutic_goods_act  # only if content mentions therapeutic goods
  - australian_consumer_law
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - local-seo-intelligence
  - seo-competitive-intelligence
  - seo-ai-search-intelligence
  - ahpra-compliance-reviewer   # required — this is a regulated profession
  - seo-reporting-intelligence
disabled_modules: []
```
