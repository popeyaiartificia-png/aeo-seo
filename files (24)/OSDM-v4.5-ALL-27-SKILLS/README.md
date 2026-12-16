# OSDM SEO Stack v4.5 — All 27 Skills (Individual Zips)

**Release**: v4.5 (2026-09-17)
**Skills packaged**: 27 (all stamped with v4.5 stack version)

---

## Stack version stamp

Every SKILL.md in this bundle carries this footer:

```
**Stack version**: v4.5 (2026-09-17)
**Part of**: OSDM SEO Stack — 27 skills
```

This is a deployment marker — confirms which stack revision each skill belongs to.

---

## Code-level changes in v4.5

Only 2 skills received code changes in this micro-patch:

| # | Skill | Change |
|---|---|---|
| 22 | **seo-master** v4.4 → **v4.5** | +4 canonical data schemas, +MCP tool registry, +cannibalisation investigation workflow, ranking-drop refactor |
| 26 | **technical-seo-auditor** v3.0 → **v3.1** | +Screaming Frog parser engine |

Other 25 skills: only the v4.5 stack stamp added to SKILL.md footer. No functional changes.

---

## Skills list

| # | Skill | Skill version | Stack |
|---|---|---|---|
| 1 | ahpra-compliance-reviewer | v1.1 | v4.5 |
| 2 | authority-building-intelligence | v4.0 | v4.5 |
| 3 | client-context-manager | v1.0 | v4.5 |
| 4 | content-gap-warfare-intelligence | v4.0 | v4.5 |
| 5 | content-optimizer | v4.0 | v4.5 |
| 6 | internal-linking-intelligence | v4.0 | v4.5 |
| 7 | keyword-research-intelligence | v2.0 | v4.5 |
| 8 | local-seo-intelligence | v4.0 | v4.5 |
| 9 | pest-control-seo-intelligence | v1.0 | v4.5 |
| 10 | programmatic-seo-intelligence | v4.0 | v4.5 |
| 11 | schema-intelligence | v4.0 | v4.5 |
| 12 | seo-ai-search-intelligence | v4.0 | v4.5 |
| 13 | seo-automation-workflow | v4.0 | v4.5 |
| 14 | seo-client-classifier | v1.4 | v4.5 |
| 15 | seo-competitive-intelligence | v4.0 | v4.5 |
| 16 | seo-content-production-intelligence | v1.0 | v4.5 |
| 17 | seo-conversion-intelligence | v4.0 | v4.5 |
| 18 | seo-experimentation-intelligence | v4.0 | v4.5 |
| 19 | seo-forensics-recovery-intelligence | v1.1 | v4.5 |
| 20 | seo-growth-loop-engine | v1.0 | v4.5 |
| 21 | seo-implementation-manager | v4.0 | v4.5 |
| 22 | **seo-master** | **v4.5** ← CHANGED | v4.5 |
| 23 | seo-reporting-intelligence | v4.0 | v4.5 |
| 24 | serp-domination-intelligence | v4.0 | v4.5 |
| 25 | shopify-ecommerce-seo-intelligence | v1.0 | v4.5 |
| 26 | **technical-seo-auditor** | **v3.1** ← CHANGED | v4.5 |
| 27 | topical-authority-intelligence | v4.0 | v4.5 |

---

## Installation

Extract any skill zip into your skills directory:

```
/mnt/skills/user/[skill-name]/
```

Every skill folder contains:
- `SKILL.md` (frontmatter + inline workflow logic + v4.5 stack stamp)
- Sub-folders: `engines/`, `workflows/`, `integrations/`, `data-models/`, etc. (varies by skill)

---

## Note on "updating" unchanged skills

Skills 1-21, 23-25, 27 are functionally identical to their v4.4 versions. Adding a version-bump marker to unchanged skills isn't standard practice — you're deploying the same code with a different stamp. If you want any of these skills to actually **receive new features**, that's separate scoped work per skill (each would need its own analysis and build cycle).
