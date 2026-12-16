# Context Consistency Check Engine

**Purpose:** Detect drift between the canonical industry rules in `/client-context/industries/` and the legacy per-skill copies in `[skill]/industry-rules/[industry].md` that still exist during the v4.4 transition period. Warn agency operators when a copy has drifted so it can be reconciled before v4.5 removes duplicates.

Without this check, the v4.4 backwards-compatible design (keeping per-skill copies alongside canonical) risks silent divergence — a skill loading its stale local copy while operators believe the canonical version is authoritative.

## When triggered

- **Scheduled**: weekly sweep across all skill folders (via `seo-automation-workflow`)
- **Automatic**: after any edit to `/client-context/industries/*` files
- **Automatic**: after any edit to `[skill]/industry-rules/*` files
- **Manual**: "check industry rule consistency" / "which skills have drifted rules"

## Inputs

Required: none (auto-discovers files).

Optional:
- `industry_filter` — check only specific industry (e.g. dental)
- `skill_filter` — check only specific skill

## Check workflow

### Step 1: Enumerate canonical files
List all files in `/client-context/industries/`. For each, compute a content hash.

### Step 2: Enumerate legacy per-skill copies
Scan all skill folders for `industry-rules/*.md` or `client-rules/*.md`. For each, note:
- Skill name
- Industry
- File path
- Content hash
- Last modified timestamp

### Step 3: Compare
For each (skill, industry) pair, check whether the per-skill copy differs from canonical.

Drift categories:
- **Identical**: hashes match — no action needed
- **Trivial drift**: whitespace or formatting differences only — auto-reconcilable
- **Substantive drift**: content differences — needs human review
- **Legacy-only content**: per-skill copy has content missing from canonical (may indicate valid skill-specific override or a canonical gap)
- **Canonical-only content**: canonical has content missing from per-skill copy (skill hasn't picked up recent update)

### Step 4: Classify drift by risk
Per-skill copy drift is HIGHER RISK when:
- The drifted content affects compliance rules (AHPRA/APVMA/TGA)
- The drifted content affects hard-stop claims
- The skill is in an active workflow

Per-skill copy drift is LOWER RISK when:
- Drifted content is stylistic (voice notes)
- Drifted content is aspirational (goals, not gates)

### Step 5: Report + recommend

For each drift found:
- Report path + skill + industry + drift type + risk tier
- Recommend action:
  - **Update per-skill copy to canonical**: safest default
  - **Update canonical from per-skill**: if per-skill has legitimate industry-relevant content that should be shared with other skills
  - **Keep both**: only if the drift represents a legitimate skill-specific override that must persist

Never auto-reconcile without confirmation.

## Special case: recent v4.4 install

Immediately after v4.4 install, the initial state is:
- Canonical files exist in `/client-context/industries/`
- Per-skill copies still exist unchanged from v4.3

Running this engine on that state will surface drift wherever the canonical files consolidated multiple per-skill versions or fixed drift that existed in v4.3. Expected — this is the migration surface. Agency operator reviews each and confirms which version wins per industry.

## Migration report format

When run in migration mode (first run post-v4.4 install), output structured report:

```
CANONICAL vs LEGACY DRIFT REPORT

Industry: dental
  Canonical: /client-context/industries/dental.md (SHA256: abc123..., last modified: 2026-09-16)

  Legacy copies:
  - authority-building-intelligence/industry-rules/dental.md (SHA256: def456..., DRIFT: trivial)
  - content-gap-warfare-intelligence/industry-rules/dental.md (SHA256: def456..., DRIFT: trivial)
  - content-optimizer/industry-rules/dental.md (SHA256: ghi789..., DRIFT: substantive)
    Substantive additions in legacy: 15 lines under "expert voice examples per practice"
    Recommended: merge additions into canonical, then delete legacy
  - internal-linking-intelligence/industry-rules/dental.md (SHA256: jkl012..., DRIFT: trivial)
  - topical-authority-intelligence/industry-rules/dental.md (SHA256: def456..., DRIFT: trivial)

  Action:
  - 4 files can be auto-reconciled to canonical after review
  - 1 file (content-optimizer) needs merge before reconciliation
```

## Client-rules directory (dental-clients/)

Separately, the `content-optimizer/industry-rules/dental-clients/` folder contains 15 per-client rule files (warner-lakes-dental-rules.md, coolamon-dental-rules.md, etc.). These are NOT industry rules — they belong per-client under `/client-context/clients/[slug]/client-facts.md`.

During v4.4 install, the engine notes these as "belongs under client-context, not industry-rules" and recommends migration to the appropriate `clients/[slug]/` folder.

## Falsifiability rules

- Don't flag drift where legacy files are marked with front-matter `override: true` and a documented reason — legitimate skill-specific overrides may exist and should not be forced into canonical
- Don't flag drift where the canonical file is currently marked `draft: true` — canonical is being edited, drift is expected
- Don't flag missing legacy copies as drift — some skills legitimately don't need certain industry rules

## Output (8-field format)

- **Finding** — Drift report: [N] canonical files, [M] legacy copies, [X] with substantive drift, [Y] with trivial drift
- **Evidence** — Per-file hashes, last-modified timestamps, drift diff snippets
- **Impact** — Which workflows currently load stale rules and what's affected (compliance vs stylistic)
- **Priority** — P0 (compliance rule drift active) / P1 (substantive drift) / P2 (trivial drift only)
- **Owner** — Agency operator (review before any reconciliation) / Auto (trivial whitespace, after approval)
- **Steps** — Per-drift reconciliation recommendation with action
- **Verification** — Re-hash after reconciliation, confirm identical
- **Falsifiability** — Legitimate overrides (front-matter override:true), draft canonical files, missing-legacy-not-drift

## Cross-references

- Upstream: `context-builder-engine.md` (reads canonical files this engine validates)
- Upstream: `decision-history-recorder-engine.md`
- Sibling: `seo-master/registry/skill-trigger-map.yaml` (declares canonical file paths)
- Scheduled by: `seo-automation-workflow/engines/quality-control-engine.md`
