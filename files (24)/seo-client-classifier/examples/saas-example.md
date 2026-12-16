# Example: SaaS Client Classification

## Input
**Client:** ProjectFlow (invoicing SaaS for tradies)
**Website:** projectflow.io

## Evidence Gathered
- Pricing page with 3 subscription tiers
- Free trial CTA on homepage
- Login and Sign-up flows
- Feature pages: dashboard, integrations, API

## Classification Output

```yaml
industry: saas
industry_filename: saas.md
confidence: high
evidence_used:
  - pricing_page_subscription_tiers
  - free_trial_cta
  - login_signup_flows
  - feature_pages_dashboard_api
compliance_requirements: []
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - seo-competitive-intelligence
  - seo-ai-search-intelligence
  - topical-authority-intelligence
  - seo-conversion-intelligence
  - seo-reporting-intelligence
disabled_modules:
  - ahpra-compliance-reviewer
  - local-seo-intelligence   # unless SaaS has geo-targeted acquisition
```

## Note

If SaaS has a geo-acquisition strategy (e.g. targeting "invoicing software Sydney"), also enable `local-seo-intelligence` using `saas-local.md` industry rule.
