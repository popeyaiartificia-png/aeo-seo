# Example: Tom's Pest Control Classification (v4.2 client-specific routing)

## Input
**Client:** Tom's Pest Control Melbourne
**Website:** (Prahran VIC — 24 York Street)

## Evidence Gathered
- Address match: 24 York Street, Prahran VIC 3181 → confirmed Tom's Pest Control
- Phone: (03) 9034 5957
- Multi-city site structure: Melbourne (primary) + Brisbane + Adelaide + Perth + Canberra + Sydney
- Explicit client mention by user: "Tom's Pest Control"

## Classification Output

```yaml
industry: pest_control
industry_filename: pest-control.md
client_filename: toms-pest-control-rules.md  # v4.2 — from pest-control-seo-intelligence/industry-rules/
client_slug: toms-pest-control
client_data_depth: detailed
confidence: high
client_specific_plugin_skill: termite-cost-city-analysis  # MANDATORY for Tom's termite cost city pages

evidence_used:
  - explicit_user_mention
  - address_match
  - phone_match
  - multi_city_structure_signal

compliance_requirements:
  - apvma_label_rules
  - australian_standard_3660_1
  - australian_consumer_law
  - vic_pest_control_operator_licence  # for Melbourne section
  - equivalent_state_licences         # for interstate sections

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
  - seo-forensics-recovery-intelligence  # for cannibalisation (916 pairs known)
```

## Why this matters (v4.2)

Before v4.2: classifier returned `industry: pest_control` → content-optimizer loaded generic pest-control.md → generic pest voice.

After v4.2: classifier ALSO returns `client_filename: toms-pest-control-rules.md` → content-optimizer loads BOTH files → Tom's-specific NAP (24 York Street Prahran), 916-pair cannibalisation history, multi-city framework, termite cost city plugin skill routing, position 11.7 flagship keyword issue — ALL applied automatically.

If the same user then says "Now do Orbit's cockroach control page", the classifier flips `client_filename` to `orbit-rules.md`. Different voice, different verified claims, different plugin skill. Same command, different client, different output.

## Cross-plugin skill exclusion

For Tom's:
- ✅ `termite-cost-city-analysis` — MANDATORY for termite cost city pages
- ✅ `pest-control-seo-master` — general framework
- ✅ `pest-control-blog-writer` — blog production
- ❌ `orbit-service-page-content` — Orbit ONLY (do not apply)
- ❌ `bugfree-suburb-page` — BugFree ONLY (do not apply)
