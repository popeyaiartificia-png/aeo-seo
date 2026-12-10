# Domain inputs, quality rubric and handover

These templates implement the handoff structure in the roadmap. They deliberately contain no invented client facts, named-person approval or completed pilot. Ronak/domain lead supplies the domain decisions; engineering implements; QA verifies independently; product accepts scope and claims.

## Feature/rule template

Copy one row set per requirement into a reviewed work item. Use its checklist ID as the stable ticket key.

| Field | Required evidence |
|---|---|
| Feature / owner / reviewer | Requirement ID; responsible domain, engineering, QA and product people |
| Problem / user outcome | Observable problem, affected user, scope and exclusions |
| Trigger / cadence | Manual event, schedule or upstream change; freshness window |
| Inputs / sources | Required values, URLs/excerpts, dates, permission, locale, licence and missing-data behavior |
| Detection / decision | Pseudocode, thresholds, exceptions and positive/negative examples |
| Model role | None or bounded task; allowed sources and exact output schema |
| Validation | Independent checks, measurable rubric and pre-agreed thresholds |
| Risk / approval | Green/amber/red reasoning; authorized approver; maximum scope |
| Action / recovery | Exact allowed mutation, before snapshot, canary, stop condition and rollback |
| Evidence / audit | Rule/prompt/model/source versions, actor, timestamps and artifacts |
| Failure behavior | Timeout, refusal, stale/conflicting evidence, partial write and failed recovery |
| Metrics | Precision/recall, latency, cost, coverage and measured outcomes kept distinct |
| Fixtures | Positive, negative, edge, adversarial and regression examples with expected output |
| Acceptance / version | Pass/fail criterion, signed review, effective date and change reason |

The existing rule catalogue is `python -m sve.cli rulebook`; fixtures are `tests/fixtures/sites.py`. Rules remain domain-review drafts until accepted. Internal confidence values are not calibrated probability claims. Preserve explicit exclusions for nonindexable pages, decorative images, canonical alternatives, limited crawl scope and schema display eligibility.

## Required input packs

1. SEO/AEO/GEO taxonomy: vertical-neutral categories, terminology, supported languages/markets and ambiguous examples.
2. Audit rules: inputs, logic, examples, confidence/severity, false positives, recommendations and validation method.
3. Prioritization: weights, business-page multipliers, effort, risk and exclusions; compare explanations against examples.
4. Content standard: audience, expertise, tone samples, prohibited claims, source rules, freshness and originality expectations.
5. AEO benchmark: representative question universe, approved platform/method, locales, sample cadence and denominators.
6. Local rules: verified NAP/hours/services, permitted sources, location-specific evidence, review-response policy and rank sample context.
7. Schema policy: page/entity mapping, visible facts, required/recommended properties, graph IDs, unsupported types and validation sources.
8. Execution policy: read-only/draft/approval/limited-auto scope, green/amber/red classes, allowlists, write windows, caps and emergency owner.
9. Prompt/skill pack: task schema, bounded role, approved evidence, structured output, abstention and injection examples; no external tool authority.
10. Evaluation set: anonymized gold labels, niche diversity, hard negatives, contradictions, extraction examples and budget/latency targets.
11. Client intake: domain authorization, business model, markets/languages, competitors, goals, conversions, CMS, access and consent.
12. Reporting: metric ownership, baseline window, change annotations, reporting cadence, attribution caveats and commercial scope.

## Publication rubric

Each draft/schema/change needs evidence for intent fit, source grounding, original value, factual accuracy, brand fit, search-policy hygiene, technical readiness, cannibalization, accessibility and approval. Failures cause revision, abstention or human review. Unsupported prices, qualifications, reviews, legal/medical/financial claims and product specifications cannot be approved by a model alone. No fabricated FAQ/reviews, doorway locations, hidden content, link manipulation or outcome guarantees.

## Gold-data scorecard

Record dataset version/hash, population and locale, inclusion/exclusion criteria, annotators, disagreements, rule/model/prompt version and thresholds **before** evaluation. Report TP/FP/FN, precision, recall and false-positive rate where labels support it. Citation scoring needs an exact manually labeled URL/mention protocol. Report missing/blocked observations separately. Track latency, input/output usage, estimated versus billed cost, refusals and successful tasks. Do not call a single canned example a representative validation dataset.

## Pilot and launch review (later)

For each of 3–5 consenting sites record written scope, client owner, template/CMS/vertical diversity, authorized accounts, baseline dates, allowed targets, pause contact, canary proposal, independent approval, before/after evidence, post-check, rollback drill, defects, retest and customer acceptance. Keep concurrent campaigns/site changes in the measurement notes. Neither local mock tests nor prepared templates count as pilot sign-off.

Suggested cadence: weekly domain/engineering/QA review of evidence, regressions and costs; daily review during active canaries; product owns go/no-go. Record decisions and risks as managed tasks/notes with owners and dates. Every handoff includes the changed requirement IDs, schema/source versions, demo, tests, remaining limitations and rollback.

Knowledge transfer records must include Ronak's walkthrough, examples accepted/rejected with reasons, developer demonstration back to the domain lead, QA reproduction and client-success explanation of metrics/limits. Use the operations acceptance UI to record actual evidence and reviewer responsibility; no signatures are prefilled.
