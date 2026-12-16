# SaaS Industry Rules — Content Optimizer

Loaded when `seo-client-classifier` returns industry = `saas`. Every content edit, brief, or rewrite passes through these rules.

## Expert Voice Requirement

Content reflects either a **subject matter expert** (product specialist, category lead, brand founder) OR the brand voice — depending on classifier v1.4's `expert_voice.required_source_type`.

If `expert_voice.status = pending_client_input` → HARD STOP.

### Naturally Incorporate (when captured)

- Real product capabilities from official documentation
- Real integration lists
- Real pricing model (subscription tiers, freemium boundaries, trial length)
- Real use cases from client's case studies
- Real technical / regulatory context relevant to the SaaS category

### Voice Markers to Avoid

- Invented customer counts ("trusted by 10,000+ teams")
- Fabricated ARR / MRR / usage metrics
- Made-up case study outcomes
- Invented integrations
- "Enterprise-ready" claims without actual enterprise features

## Consumer Law + Privacy Compliance

Every SaaS content output checks:

- Data handling claims match Privacy Act 1988 + client's actual practice
- Free-trial terms are truthful (real length, real conversion terms)
- Cancellation wording matches ACL + client's actual terms
- Uptime / SLA claims are backed by real SLA
- Security claims (SOC2, ISO27001, etc.) reference real certifications only

## No-Invention Rules

Never invent:

- Customer count, ARR, MAU
- Case study outcomes
- Integration lists
- Uptime statistics
- Security certifications
- Awards, media mentions, analyst rankings (Gartner, Forrester)
- Employee count or company scale

If missing → flag as `MISSING — CLIENT INPUT REQUIRED`.

## 7-Verdict System

Every section — Keep / Edit / Expand / Shorten / Rewrite / Remove / Create new + reason.

## Content Structure — Implementation-Ready Format

Every output ships with per-section table (Section | Current Status | Verdict | Reason | Final Content).

## Australian English

- "optimise", "colour"
- Australian pricing display (AUD, GST-inclusive where retail-adjacent)

## Portfolio References

No active OSDM SaaS clients yet — pattern documented for future onboarding.
