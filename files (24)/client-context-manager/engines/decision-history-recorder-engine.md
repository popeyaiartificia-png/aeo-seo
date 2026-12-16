# Decision History Recorder Engine

**Purpose:** Append new decision entries to a client's decision history after implementation. This is the "write" side of the decision history layer — `context-builder-engine.md` reads what this writes.

Without this engine, the same losing recommendation gets proposed month after month because no skill remembers what was tried. With this engine, every strategic action is recorded with proposal + rationale + outcome, and future recommendations can filter out `do_not_repeat` patterns automatically.

## When triggered

- **Automatic**: after `seo-implementation-manager` marks a change as deployed AND `deployment-verification-orchestrator-engine` returns PASS
- **Automatic**: after `ranking-response-monitor-engine.md` reports outcome at T+30 or T+90 (writes outcome fields back to the original entry)
- **Manual**: "record decision for [client]" / "log that we tried [X] and it [worked/failed]"
- **Rejection capture**: when client rejects a recommendation — record as `decision_type: rejected_recommendation` so it doesn't come back

## Two write modes

### Mode A: New decision entry (creation)
Called when a decision is first approved + implemented.

Required fields on creation:
- `id` (auto-generated: `[client-slug]-YYYY-MM-DD-NNN`)
- `date`
- `client_slug`
- `decision_type`
- `description`
- `full_context`
- `proposed_by`
- `approved_by`
- `approval_date`
- `implemented_date`
- `alternatives_considered` (at least one)
- `affected_urls`
- `affected_keywords`

Outcome fields are left null on creation — they get populated later in Mode B.

### Mode B: Outcome update (amendment)
Called by `ranking-response-monitor-engine.md` at T+30 and T+90 checkpoints, and by any human review that measures result.

Fields updated:
- `outcome_measured_date`
- `outcome_status`
- `outcome_evidence`
- `outcome_notes`
- `learnings`
- `do_not_repeat` (set true if outcome was failed/reverted AND cause is generalisable)
- `do_not_repeat_scope`

## Write workflow

### Step 1: Locate the decision-history.md file
Path: `/client-context/clients/[client-slug]/decision-history.md`

If missing (new client), create it with a header block and start entries.

### Step 2: Generate unique id (Mode A only)
Format: `[client-slug]-YYYY-MM-DD-NNN` where NNN is a zero-padded sequence for that day. Scan existing entries same-day; increment.

### Step 3: Assemble entry per schema
Fill all required fields per `decision-history-schema.yaml`. Reject write if any required field is missing.

### Step 4: Append to file (Mode A) or update in place (Mode B)
For Mode A: append YAML block at bottom of file with clear separator.
For Mode B: locate entry by id, update outcome fields, preserve everything else. Never rewrite creation fields.

### Step 5: Cross-link related decisions
If new entry is related to a prior decision (same URL, same keyword cluster, follow-up experiment), add id references to `related_decisions` on both entries.

## Mandatory `do_not_repeat` rules

Auto-set `do_not_repeat: true` when:

- **AHPRA breach discovered**: any decision that produced content later flagged for AHPRA breach → mark type + language as do_not_repeat, scope: `this_industry`
- **APVMA breach**: same for pest content
- **Fabricated data discovered**: any content that turned out to include fabricated names, statistics, credentials → mark `this_client_all_pages`, describe the fabrication pattern
- **Cannibalisation caused**: any new page or link that provably caused ranking drop on another page → mark scope: `this_client_this_service`
- **Client rejection**: any recommendation the client explicitly rejects → scope: `this_client_all_pages` unless client says "not for this campaign but revisit later"
- **Ranking regression sustained**: change that caused >5 position drop for >30 days without recovery → do_not_repeat true, scope: `this_client_this_service`

## Anti-patterns (what NOT to record)

- **Every keyword edit** — decision history is for strategic decisions, not micro-edits. Small copy tweaks stay in change log, not decision history.
- **Automated crawl fixes** — routine technical fixes (fixing a broken canonical, adding an alt attribute) are not decisions worth recording. Save for judgement calls.
- **Recommendations not implemented** — only implemented (or explicitly rejected) actions get recorded. Draft recommendations that never shipped stay in workflow output, not decision history.

The bar for "worth recording" is: **would future you, in 6 months, want to see this before proposing something similar?** If yes, record. If not, skip.

## Learning propagation

When Mode B (outcome update) marks `outcome_status: working` with strong evidence:
- Extract the pattern into `/client-context/clients/[slug]/learnings/`
- Increment a counter in the industry file's `things_that_worked` section (if applicable to the industry, not just this client)

When Mode B marks `outcome_status: failed`:
- Set `do_not_repeat: true` with appropriate scope
- Extract failure pattern into learnings so `context-builder-engine.md` surfaces the warning to future workflows

## Client-specific examples

**Coolamon Dental (schema fabrication case)**: original 2025 decision "add aggregateRating to Root Canal page" → outcome: AHPRA/consumer-law breach discovered → mode B update sets `do_not_repeat: true`, scope: `this_industry`, learnings: "Never add aggregateRating without verifiable review count matching GBP. Fabrication is a known pattern in this industry."

**Tom's Pest Control (cannibalisation case)**: original 2026 decision "create Melbourne CBD termite page in addition to Melbourne termite page" → outcome: 916 cannibalisation pairs across network → mode B update sets `do_not_repeat: true`, scope: `this_client_all_pages`, learnings: "Sub-city location pages within same metro cannibalise the parent city page for this industry structure."

**Warner Lakes Dental (title drift case)**: original 2026 decision "rewrite title tag for All-on-4 page from `All-On-4 Dental Implants Warner | Warner Lakes Dental` to `All On 4 Dental Implants Brisbane - Free Consult`" → outcome: dropped from #14 to #22 in 2 weeks → mode B update sets `do_not_repeat: true`, scope: `this_client_this_service`, learnings: "Location-brand titles outperform generic-city titles for this practice's positioning."

## Output (8-field format)

- **Finding** — Entry recorded [id] for [client] / Outcome updated for entry [id]
- **Evidence** — File modification confirmed, entry hash, decision id
- **Impact** — Future recommendations that will now be filtered (list of do_not_repeat patterns activated)
- **Priority** — P0 (compliance breach recorded, high-priority learning) / P1 (routine strategic decision) / P2 (outcome update)
- **Owner** — Auto for creation triggered by implementation-manager; human review for compliance breach entries
- **Steps** — Confirm cross-links added, propagate learnings to industry file if applicable
- **Verification** — Re-read entry via `context-builder-engine.md` to confirm write persisted
- **Falsifiability** — When to skip recording (routine micro-edit, automated fix, draft never shipped)

## Cross-references

- Upstream: `seo-implementation-manager/engines/deployment-verification-orchestrator-engine.md` (triggers Mode A on PASS)
- Upstream: `seo-forensics-recovery-intelligence/engines/ranking-response-monitor-engine.md` (triggers Mode B at T+30/T+90)
- Downstream: `context-builder-engine.md` (reads what this writes)
- Sibling: `context-consistency-check-engine.md`
