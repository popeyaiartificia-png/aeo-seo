# Example: Coolamon Dental Client Classification (v4.2 client-specific routing)

## Input
**Client:** Coolamon Dental Centre
**Website:** coolamondental.com.au

## Evidence Gathered
- Homepage: general dentistry, All-On-4, cosmetic dentistry
- Location: Ellenbrook, Perth WA
- Principal: Dr Aron Lazaridis (name visible on team page)
- USP visible on site: in-house dental lab, one-location model, 1,000+ All-On-4 procedures
- GBP category: Dentist
- AHPRA-registered dentists listed
- Technology: WordPress + Salient/WPBakery + SEOPress (confirmed via prior connection)

## Classification Output

```yaml
classification:
  industry: dental
  confidence: high
  evidence_used:
    - homepage_services_list
    - gbp_category_dentist
    - team_page_ahpra_dentists
    - explicit_domain_match
  filename_map:
    content_optimizer: dental.md
    schema_intelligence: dental.md
    internal_linking_intelligence: dental.md
  client_filename: coolamon-dental-rules.md
  client_slug: coolamon-dental
  client_data_depth: detailed

compliance:
  mandatory_gates:
    - ahpra_compliance_reviewer
  additional_layers:
    - therapeutic_goods_act
    - australian_consumer_law
  enforcement: hard_gate
  scope: all_content_touching_actions

enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - ahpra-compliance-reviewer
  - dental-seo-master (plugin)

routing_notes: |
  Load order for any content task on this client:
  1. content-optimizer/industry-rules/dental.md (generic dental)
  2. content-optimizer/industry-rules/dental-clients/coolamon-dental-rules.md (specific)
  3. ahpra-compliance-reviewer (gate before publish)

  Key client-specific facts to respect (from coolamon-dental-rules.md):
  - Approved USPs: in-house lab, one location, 1,000+ All-On-4 procedures
  - Historical AHPRA breaches remediated: 60+ instances across 5 audit batches
  - Root Canal page previously had fabricated aggregateRating + patient testimonials — check schema
  - SEOPress social meta pulls have been buggy historically — verify OG/Twitter separately
  - Full-page fetches required (max_length 60,000+) — partial fetches miss findings
```

## Why this matters (v4.2 upgrade)

Before v4.2: classifier returned `industry: dental` → content-optimizer loaded generic dental.md → generic dental voice.

After v4.2: classifier ALSO returns `client_filename: coolamon-dental-rules.md` → content-optimizer loads generic dental.md AND client-specific file → Coolamon's voice, USPs, historical breach patterns, environment quirks all applied automatically.

Same command "Rewrite the All-On-4 Perth page" produces different outputs for Coolamon vs Warner Lakes vs Timeless Smiles because their client files differ.
