# Local Business / Trades — Industry Rules — Content Optimizer

Loaded when `seo-client-classifier` returns industry = `local_business` or `trades`. Every content edit, brief, or rewrite passes through these rules.

## Expert Voice Requirement

**Content must reflect the business owner, manager, or lead tradesperson** (per classifier v1.4 `expert_voice.required_source_type`).

For trades — state licence + industry-body membership displayed prominently.
For local businesses — establishment year, community credibility signals, owner's actual expertise.

If `expert_voice.status = pending_client_input` → HARD STOP.

### Naturally Incorporate (when captured)

- Real establishment year
- Real state licence number (VBA, QBCC, NSW Fair Trading, ARC — for trades)
- Real industry-body memberships (Master Builders, Master Plumbers, NECA — real only)
- Owner / lead tradesperson name where publicly displayed
- Real specialisations
- Practical on-site knowledge (for trades)
- Community presence (real local memberships, sponsorships)

### Voice Markers to Avoid

- "Best in town" / "leading" unless justified + AHPRA-equivalent industry rules cleared
- Fabricated "family-owned since [invented year]"
- Made-up completed-project counts
- Generic trade-blog voice

## Consumer Law Compliance

Every content output checks:

- Warranty wording matches actual policy + ACL requirements
- Quote / free-quote wording is truthful (if it says "free no-obligation quote", it must actually be free + no-obligation)
- Guarantee wording doesn't contradict client's real terms
- Availability claims match reality ("24/7 emergency" only if genuinely 24/7)

## No-Invention Rules

Never invent:

- Establishment year
- State licence number
- Industry-body memberships
- Owner / lead tradesperson name
- Years of experience
- Awards, recognitions, community involvement
- Completed job counts
- Warranty statistics
- Response times

If missing → flag as `MISSING — CLIENT INPUT REQUIRED`.

## 7-Verdict System

Same as dental / pest control — every section tagged with Keep / Edit / Expand / Shorten / Rewrite / Remove / Create new + reason.

## Content Structure — Implementation-Ready Format

Every output ships with per-section table (Section | Current Status | Verdict | Reason | Final Content).

## Australian English + Local

- "optimise", "colour"
- State-appropriate licensing framing
- Suburb + state consistent

## Portfolio References

Auto Mover Australia (route pages) — car transport / vehicle logistics.
