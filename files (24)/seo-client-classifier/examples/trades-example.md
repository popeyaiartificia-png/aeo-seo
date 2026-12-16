# Example: Trades Client Classification

## Input
**Client:** Melbourne Master Plumbing
**Website:** melbournemasterplumbing.com.au

## Evidence Gathered
- Homepage: "Licensed plumbers Melbourne wide"
- Services: emergency plumbing, hot water repair, blocked drains, gas fitting
- VBA licence number displayed in footer
- Service area: 40+ Melbourne suburbs

## Classification Output

```yaml
industry: trades
industry_filename: trades.md
confidence: high
evidence_used:
  - homepage_licensed_plumbers_mention
  - vba_licence_number_footer
  - service_page_list
  - suburb_pages_present
compliance_requirements:
  - australian_consumer_law
  - state_licensing_checks
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - local-seo-intelligence
  - seo-competitive-intelligence
  - programmatic-seo-intelligence   # for the 40+ suburb pages
  - seo-ai-search-intelligence
  - seo-reporting-intelligence
disabled_modules:
  - ahpra-compliance-reviewer   # NOT healthcare
```
