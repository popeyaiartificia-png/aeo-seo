# Context Builder Engine

**Purpose:** Assemble the full client context bundle at the start of every SEO workflow. Reads from single-source-of-truth files in `/client-context/industries/` and `/client-context/clients/[slug]/` and produces a unified context object that any downstream skill can consume without loading fragments itself.

Before v4.4, each skill loaded its own copy of `industry-rules/dental.md` and used its own logic to figure out per-client rules. This meant:
- Different skills seeing different versions of the same industry rule
- No visibility into what other skills had recommended before
- No decision history feed into new recommendations

This engine replaces that fragmented pattern with one call at workflow start.

## When triggered

- **Mandatory**: at the start of every SEO workflow after `seo-client-classifier` completes
- **Automatic**: invoked by `seo-master` before routing to specialist skills
- **Manual**: "load context for [client]" / "show me what we know about [client]"

## Inputs

Required:
- `client.slug` — from `seo-client-classifier` output
- `industry` — from classifier
- `workflow_type` — what workflow is starting (content, technical, local, etc.)

Optional:
- `refresh_from_disk` — bypass any cached bundle (default false; use true after fact updates)
- `include_decision_history` — default true; set false when speed matters and history not needed

## Build workflow

### Step 1: Load industry context
Read `/client-context/industries/[industry].md`. Parse the YAML frontmatter + markdown body. This gives:
- Compliance gates + hard-stop claims
- Content patterns + expected word counts
- Schema patterns + forbidden properties
- Keyword patterns + seasonality
- Internal linking patterns
- AI search patterns

If the industry file is missing, HARD STOP. Do not proceed with a workflow lacking industry rules.

### Step 2: Load client-specific facts
Read `/client-context/clients/[client-slug]/client-facts.md`. Parse per the `client-context-schema.yaml` structure. This gives:
- Legal name, domains, physical addresses
- Expert voice source + name
- Services offered + excluded
- Brand voice + banned words
- SEO goals for current quarter
- Regression watches (things that must not reappear)
- Data source configuration
- CMS + access level

If client-facts.md is missing, this is a new client — return a stub context bundle and flag `client_setup_required: true`. `seo-master` should route to onboarding workflow.

### Step 3: Load decision history (if requested)
Read `/client-context/clients/[client-slug]/decision-history.md`. Parse per `decision-history-schema.yaml`. Filter for:
- Decisions within last 12 months
- Decisions with `do_not_repeat: true` (regardless of age)
- Decisions with `outcome_status: reverted` or `failed` (regardless of age)

Provide as a `decisions_to_consider` list to downstream skills. When skills are about to recommend action X for URL Y, they check this list first; if a prior decision matches with `do_not_repeat: true`, they filter it out.

### Step 4: Merge into unified context object
Assemble structure:

```yaml
context_bundle:
  client: <full client-facts>
  industry: <full industry rules>
  decision_history:
    recent: <last 12 months>
    do_not_repeat: <flagged entries>
    reverted_or_failed: <flagged entries>
  workflow:
    type: <workflow_type>
    started_at: <timestamp>
  compliance_gates_active: <list>
  regression_watches_active: <list>
  bundle_hash: <hash for cache invalidation>
```

### Step 5: Inject into workflow session
Return bundle. `seo-master` attaches to every downstream skill invocation. Skills that skip this bundle should be rejected by `seo-master`.

## Fallback rules

**Missing industry file**: HARD STOP. No workflow proceeds without industry rules loaded.

**Missing client-facts.md**: Return stub, flag `client_setup_required: true`. Route to onboarding.

**Missing decision-history.md**: Not fatal — return empty history, flag `decision_history_absent: true` for future note. Common for newly onboarded clients.

**Stale client-facts.md**: If `last_context_refresh` is older than `context_refresh_frequency_days` (default 90), flag `context_refresh_recommended: true` but do not halt.

**Per-skill industry-rules/ still present**: If a downstream skill's local `industry-rules/[industry].md` file differs from the canonical version here, the `context-consistency-check-engine.md` catches this and warns. During v4.4 transition period, canonical version wins.

## Client-specific behaviour

**Coolamon Dental**: bundle always includes 4 active regression watches (aggregateRating fabrication, 3 fabricated dentist names, canonical `/home/` drift). These get injected into every workflow so any recommendation that would reintroduce a watched pattern is blocked.

**Tom's Pest Control**: bundle includes 6-city network structure + 916 known cannibalisation pairs + Melbourne / Sydney / Perth / Adelaide / Brisbane / Canberra location-specific service area rules.

**Warner Lakes Dental**: bundle includes current-quarter goal (All-on-4 top 3 Brisbane), approved anchor plan for /all-on-4-dental-implants-warner/, FAQPage schema regression watch.

**Club X Australia**: bundle includes 4 blog persona voices (Ruby Kane, Jax Calder, Kai Sterling, Harper Quinn), Shopify metafield structure, EOFY / Christmas / Black Friday seasonal overlay.

## Output (8-field format)

- **Finding** — Bundle assembly status + counts (facts loaded, decisions loaded, watches active)
- **Evidence** — File modification timestamps, bundle hash, bundle size
- **Impact** — What downstream skills will now see (list of active gates, watches, historical decisions filtered)
- **Priority** — P0 (missing industry/facts) / P1 (stale > 90 days) / P2 (missing history)
- **Owner** — Auto (bundle assembled) / Human (client setup required, industry file missing)
- **Steps** — Next workflow step ready with context loaded
- **Verification** — Confirm bundle hash matches, all mandatory fields present
- **Falsifiability** — When to reject a bundle (missing hard-stop claims list, no compliance gates listed for a compliance-required industry)

## Cross-references

- Upstream: `seo-client-classifier` (must run first)
- Downstream: every specialist skill in the stack
- Sibling: `decision-history-recorder-engine.md` (writes to what this reads), `context-consistency-check-engine.md` (validates canonical vs local copies)
- Consumer: `seo-master` (attaches bundle to every downstream invocation)
