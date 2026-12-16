# Example: Ecommerce Client Classification

## Input
**Client:** Club X Australia
**Website:** clubx.com.au

## Evidence Gathered
- Shopify storefront with 2,000+ products
- Product catalogue, cart, checkout flows
- Free shipping banner, promo codes
- No physical service delivery

## Classification Output

```yaml
industry: ecommerce
industry_filename: ecommerce.md
confidence: high
evidence_used:
  - shopify_storefront
  - product_catalogue_size
  - cart_checkout_present
  - no_service_area
compliance_requirements:
  - australian_consumer_law
enabled_modules:
  - technical-seo-auditor
  - content-optimizer
  - internal-linking-intelligence
  - schema-intelligence
  - seo-competitive-intelligence
  - seo-ai-search-intelligence
  - seo-conversion-intelligence
  - seo-reporting-intelligence
disabled_modules:
  - ahpra-compliance-reviewer
  - local-seo-intelligence   # unless retailer has physical stores
```
