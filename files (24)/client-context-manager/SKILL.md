---
name: client-context-manager
description: Central client context layer for the OSDM SEO stack. Assembles unified client context (industry rules, brand voice, expert voice, service list, compliance flags, decision history) from a single source of truth so every downstream skill loads the same client facts. Replaces the duplicated `industry-rules/` folders that previously lived inside 5+ skills. Also records the client's decision history — what was tried, what worked, what was rejected — so future recommendations don't repeat past mistakes. Use as the mandatory second step after `seo-client-classifier`, before any content, technical, or reporting workflow runs.
---

# Client Context Manager v1.0

Central memory layer for the OSDM SEO agency stack.

## Why This Exists

Prior to v4.4, every skill that needed client-specific behaviour had its own `industry-rules/` or `client-rules/` folder — `content-optimizer/industry-rules/dental.md`, `internal-linking-intelligence/industry-rules/dental.md`, `authority-building-intelligence/industry-rules/dental.md`, and so on. Five copies of the same industry file, each drifting independently. When AHPRA guidance updated, the wrong version could be loaded silently.

Additionally, the stack had no formal record of **decision history** — what content approach was tried in April, what schema was rolled back in June, what internal linking pattern was tested and abandoned in August. Without that record, the same recommendation could be re-proposed months later, wasting client time and eroding trust.

Client Context Manager fixes both problems:

1. **Single source of truth** for industry rules — every skill reads from `client-context/industries/` here, not its own copy
2. **Decision history** captured per client with what/when/why/outcome, queryable by any downstream skill

## Folder Structure

```
client-context-manager/
├── SKILL.md
├── data-models/
│   ├── decision-history-schema.yaml
│   ├── client-context-schema.yaml
│   └── industry-context-schema.yaml
├── engines/
│   ├── context-builder-engine.md
│   ├── decision-history-recorder-engine.md
│   └── context-consistency-check-engine.md
└── client-context/
    ├── industries/            ← single source, all skills read from here
    │   ├── dental.md
    │   ├── pest-control.md
    │   ├── ecommerce.md
    │   ├── local-business.md
    │   ├── healthcare.md
    │   ├── trades.md
    │   └── saas.md
    └── clients/               ← per-client durable facts + decision history
        ├── warner-lakes-dental/
        │   ├── client-facts.md
        │   └── decision-history.md
        ├── coolamon-dental/
        ├── toms-pest-control/
        └── ...
```

## What Belongs Here vs Elsewhere

**Belongs here** (durable, cross-skill):
- Industry compliance rules (AHPRA, APVMA, TGA, AS 3660.1, ACL)
- Client business facts (services, locations, expert voice, USPs)
- Historical decisions (what was tried, what worked, what was rejected + why)
- Approved anchor plans (link building templates)
- Brand voice + banned words per client

**Does NOT belong here** (transient / task-specific):
- Current campaign metrics (belongs in reporting-intelligence)
- Ranking data (belongs in AWR / Ahrefs MCP)
- Draft content (belongs in content-optimizer outputs)
- Live keyword research (belongs in keyword-research-intelligence)

## How Skills Consume This

Every SEO skill that previously loaded `industry-rules/dental.md` from its own folder now reads:

```
/mnt/skills/user/client-context-manager/client-context/industries/dental.md
```

And every skill that needs per-client context reads:

```
/mnt/skills/user/client-context-manager/client-context/clients/[client-slug]/client-facts.md
/mnt/skills/user/client-context-manager/client-context/clients/[client-slug]/decision-history.md
```

Skills invoke `context-builder-engine.md` at start of workflow to assemble the full context bundle.

## Mandatory Workflow Position

`seo-client-classifier` (identifies industry + expert voice)
        ↓
**`client-context-manager` (loads full context bundle)** ← YOU ARE HERE
        ↓
`seo-master` (routes to appropriate skills with context injected)
        ↓
Specialist skills (content, technical, local, etc.)

Any skill that runs without going through this second step operates on stale or fragmented context. `seo-master` should reject workflow starts that skipped the context bundle load.

## Migration from v4.3

v4.3 stack has duplicate `industry-rules/` folders in:
- `authority-building-intelligence/industry-rules/`
- `content-gap-warfare-intelligence/industry-rules/`
- `content-optimizer/industry-rules/`
- `internal-linking-intelligence/industry-rules/`
- `topical-authority-intelligence/industry-rules/`
- `pest-control-seo-intelligence/industry-rules/`
- `authority-building-intelligence/industry-rules/`

Migration approach (non-breaking):
1. v4.4 installs `client-context-manager` with consolidated `client-context/industries/` files
2. v4.4 keeps existing per-skill `industry-rules/` files intact (backward compatible)
3. Each skill's SKILL.md updated to check `client-context-manager` first, fall back to local copy
4. v4.5 removes per-skill duplicates once transition confirmed

This means v4.4 is safe to install without breaking any v4.3 workflow.

## Engines

- **`context-builder-engine.md`** — Assembles full client context bundle at workflow start
- **`decision-history-recorder-engine.md`** — Appends new decision entries after implementation
- **`context-consistency-check-engine.md`** — Detects when per-skill industry-rules copies drift from the canonical version here

## Data Models

- **`decision-history-schema.yaml`** — Structure for recording every strategic decision
- **`client-context-schema.yaml`** — Full client context bundle shape
- **`industry-context-schema.yaml`** — Industry rules bundle shape

## Cross-references

- Upstream: `seo-client-classifier` (must run first)
- Downstream: every SEO skill in the stack
- Sibling: `seo-master` (orchestrator that enforces context load before routing)

## What This Is NOT

- Not a real-time database — this is durable, edited when facts change, not per-request
- Not a replacement for Claude Projects memory — Claude Projects memory captures cross-session facts; this captures agency-standardised client operational context
- Not a CRM — client contact details, invoices, deliverable schedules stay in the agency's existing systems

## Version

v1.0 — released 16 September 2026 as part of OSDM v4.4.

---

**Stack version**: v4.5 (2026-09-17)  
**Part of**: OSDM SEO Stack — 27 skills
