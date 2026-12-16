# Keyword Cannibalisation Investigation Workflow

**Owner**: seo-master
**Version**: 1.0 (v4.5)
**Type**: Orchestration workflow (routes across 4 skills)
**Trigger phrases**: "find cannibalisation", "which pages are competing for [keyword]", "same keyword ranking multiple URLs", "cannibalisation audit", "which page should rank for X"

---

## Purpose

Keyword cannibalisation exists when two or more URLs on the same domain compete for the same keyword in the same intent bucket. It suppresses rankings, splits link equity, confuses Google's page-to-query matching, and creates unstable SERP presence.

v4.4 stack has cannibalisation-handling **engines in 5 skills** (keyword-research, forensics, content-optimizer, internal-linking, technical-seo-auditor) but **no unified investigation workflow**. This workflow orchestrates those engines end-to-end so a single user command produces a complete cannibalisation report with prioritised remediation.

---

## Preconditions

Before this workflow runs, `seo-master` preflight must have:

- Resolved `client_slug`
- Loaded `client-context-manager/client-context/clients/[client_slug].yaml`
- Confirmed data sources are current (GSC last 90 days, AWR last 30 days, Ahrefs last 30 days)

Skip conditions:

- Site has <10 indexed pages → cannibalisation risk near zero, workflow exits with "insufficient corpus"
- Client is single-page site → exits with N/A
- If regression watch on this client includes recent cannibalisation fix, workflow logs re-check and continues

---

## Steps

### Step 1: Ingest keyword-URL pairs from all sources

Call `reporting-intelligence.data-collection-engine`:
- Pull GSC last 90 days: every keyword → every URL that received impressions
- Pull AWR rank data: every tracked keyword → every URL that entered top 100
- Pull Ahrefs organic keywords: every URL → keywords ranking top 100

Merge into unified pair list conforming to `keyword-performance-schema.yaml`.

Expected volume for typical dental client: 500-2000 unique keyword-URL pairs. For Tom's Pest Control (6 cities × 30+ services): 5000-15000 pairs. For Club X: 20000+ pairs.

### Step 2: Detect cannibalisation candidates

Call `keyword-research-intelligence.cannibalisation-detection-engine`:

Group by keyword. Flag any keyword with 2+ URLs where:
- Both URLs rank top 50 in same 90-day window, OR
- Both URLs received impressions in same 30-day window, OR
- URLs share >60% keyword overlap in top 20 rankings

Output: cannibalisation candidate list with severity score per pair.

### Step 3: Classify each candidate

Call `content-optimizer.keyword-cannibalisation-classifier-engine`:

For each candidate keyword-URL cluster, classify into one of:

- **True cannibalisation**: URLs target same primary intent (both service pages for "dental implants Brisbane")
- **Intent divergence**: URLs target same keyword but different intent buckets (service page vs blog post about the same topic) — often fine, sometimes worth consolidating
- **Location split**: URLs target same service, different suburbs (Toms Pest Control Melbourne vs Toms Pest Control Sydney for "termite treatment") — usually fine if suburb-modified, watch if bare keyword ranks split
- **Legitimate variant**: URLs target semantic siblings but Google conflates them (Google sometimes returns collection page for product-intent query) — SERP structure decides fix
- **Redirect residual**: One URL is an old page ranking on residual signals; needs 301
- **False positive**: Anchor mismatch (e.g. GSC "brisbane" vs "brisbane cbd" grouped by fuzzy match)

Each classification carries evidence: SERP feature analysis, intent match score, click-through split.

### Step 4: Priority scoring

Call `seo-growth-loop-engine.opportunity-prioritisation-engine`:

For each true cannibalisation cluster, score priority using:
- **Search volume** of the affected keyword (higher = higher priority)
- **Combined current CTR loss** vs benchmark at best available position (larger gap = higher priority)
- **Commercial value** score of the keyword (from `keyword-performance-schema`)
- **Client goal alignment** (from client-context — is this keyword tied to current-quarter goal?)
- **Fix effort estimate** (consolidate + 301 = low; content rewrite = medium; site restructure = high)

Output: ranked list, priority 1 to N.

### Step 5: Recommend remediation per cluster

Call `content-optimizer.cannibalisation-resolution-engine` + `internal-linking-intelligence.cannibalisation-link-remediation-engine`:

Per cluster, recommend one of:

- **Consolidate + 301**: Merge weaker URL's unique content into stronger URL, 301 the weaker. Best when both URLs target identical intent and one has clear authority signals.
- **Differentiate intent**: Rewrite one URL to target adjacent intent (e.g. blog rewrites to serve informational queries, service page owns commercial). Best when both URLs have earned traffic and neither should die.
- **Canonicalise**: Add `rel="canonical"` from weaker to stronger. Best when consolidation isn't possible (e.g. weaker URL is legally required, or serves distinct audience segment).
- **De-optimise weaker URL**: Adjust title, H1, on-page keyword density on weaker URL to reduce its ranking pull on the shared keyword. Best when both URLs must remain and target different primary keywords, but Google keeps ranking wrong one.
- **Internal link restructure**: Rebalance internal links to boost stronger URL, reduce anchor text signals to weaker URL. Complements any of the above.

Each recommendation includes: exact edits, target URLs, owner (content team | dev team | client approval), expected timeline, and success criteria.

### Step 6: Compliance check

Call `client-context-manager.context-consistency-check-engine`:

Before finalising recommendations, verify:
- **AHPRA gate (dental clients)**: Consolidation must not reintroduce previously-removed banned wording. Content changes go through `ahpra-compliance-reviewer`.
- **APVMA gate (pest control clients)**: Pesticide claims on merged pages must retain APVMA numbers.
- **TGA gate (cosmetic dental)**: TGA warnings preserved on consolidated URLs.
- **Regression watches**: Consolidation must not undo previously-fixed regression items.

Fail closed: any compliance flag → recommendation is downgraded to "review required" and routed to compliance owner before implementation.

### Step 7: Log + emit

Call `client-context-manager.decision-history-recorder-engine`:

Log the investigation as a decision record:
- Investigation ID, timestamp, scope, findings count
- Each cluster's classification + chosen remediation
- Owner assignments and target completion date
- Cross-references to any regression watches or client goal items affected

Emit final report conforming to standard 8-field structure (Finding, Evidence, Impact, Priority, Owner, Steps, Verification, Falsifiability) per cluster.

### Step 8: Open growth cycles for approved remediations

Call `seo-growth-loop-engine.growth-cycle-engine`:

For each remediation approved by client (or client-approval pre-authorised), open a growth cycle:
- Cycle type: `cannibalisation_resolution`
- Baseline: current position + CTR + clicks for affected keyword-URL pairs
- Success criteria: single URL ranking top 10, others out of top 20 within 60 days, or agreed variant
- Regression watch: added — do not let old page start ranking again post-fix

---

## Output Contract

Returns:
- `cannibalisation_report` document (client-facing) with executive summary, cluster-by-cluster findings, remediation table, timeline
- `decision_id` for tracking in decision history
- `open_cycles` list of growth cycles opened
- `owner_task_list` for `seo-implementation-manager` handoff

---

## Falsifiability Rules

- Never flag cannibalisation from a single data source; require GSC + AWR OR GSC + Ahrefs agreement
- Never recommend consolidation without SERP evidence that Google treats both URLs as candidates for the same query
- Never issue a 301 recommendation without confirming the weaker URL has no significant unique backlinks that would be lost
- Never bypass compliance gate — every content change routes through the applicable compliance layer
- Never claim cannibalisation is "fixed" until the growth cycle's success criteria are measured post-implementation

---

## Client Cases Handled

- **Tom's Pest Control Melbourne**: 916 known cannibalisation pairs across 6 cities (documented in workflows/recent-work) — expected large output volume
- **Coolamon Dental Centre**: Small footprint (~30 URLs) — cannibalisation risk lower, but historical regression on `/home/` canonical drift means workflow must check the canonical residual case
- **Club X**: Large ecommerce — product vs collection cannibalisation common; workflow expected to run in staged batches (per brand or category)
- **Warner Lakes Dental**: All-on-4 page priority — workflow must not recommend anything that would disrupt current ranking recovery on `all on 4 dental implants brisbane`

---

## Cross-References

- **Input schema**: `seo-master/data-models/keyword-performance-schema.yaml`, `page-performance-schema.yaml`
- **Downstream schemas**: `client-context-manager/data-models/decision-history-schema.yaml`, `seo-growth-loop-engine/data-models/growth-cycle-schema.yaml`
- **Called engines**:
  - `reporting-intelligence.data-collection-engine`
  - `keyword-research-intelligence.cannibalisation-detection-engine`
  - `content-optimizer.keyword-cannibalisation-classifier-engine`
  - `content-optimizer.cannibalisation-resolution-engine`
  - `internal-linking-intelligence.cannibalisation-link-remediation-engine`
  - `seo-growth-loop-engine.opportunity-prioritisation-engine`
  - `client-context-manager.context-consistency-check-engine`
  - `client-context-manager.decision-history-recorder-engine`
  - `seo-growth-loop-engine.growth-cycle-engine`
- **Related workflows**:
  - `seo-growth-loop-engine/workflows/ranking-recovery-workflow.md`
  - `seo-forensics-recovery-intelligence/workflows/cannibalisation-investigation-workflow.md` (skill-level, this workflow orchestrates it)
- **Compliance gates**: `ahpra-compliance-reviewer/SKILL.md`, `client-context-manager/client-context/industries/`

---

## Known Limitations

- Cannot detect cannibalisation on unindexed pages (they don't appear in GSC data)
- SERP feature classification (e.g. AI Overview citations) depends on AWR SERP data currency
- Consolidation recommendations always require client approval — workflow does not auto-execute 301s
- Compliance approval loops can extend workflow completion time from hours to days for dental clients
