# Intelligence, research and editorial workflows

This module implements local, tenant-scoped workflows for verified business knowledge, query research, editorial content, structured data, local entities, authority records and bounded model tasks. It uses the existing PostgreSQL sessions, RLS, role checks, audit log, worker and server-rendered application. No model, search-volume, ranking, review or backlink result is synthesized to fill missing provider data.

`docs/intelligence-coverage.json` maps the 47 owned checklist requirements to implementation and test evidence. `implemented_local` means that the local code path exists and has recorded checks; it does not mean a domain expert, client or live provider has accepted it. The overall release register is `docs/requirements.json`.

## Product entry points

- `/t/{tenant_id}/studio?site_id={site_id}&area=knowledge`: add source-backed facts, create new knowledge versions and approve every fact explicitly.
- `area=research`: create a query set; inspect intent, score, missing demand, clusters and evidence; review intent, split clusters and map queries to pages.
- `area=content`: build briefs, write immutable revisions, choose updated source versions, inspect metadata previews, validate, review, schedule and propose JSON-LD.
- `area=entities`: canonical business locations, authorized listing comparisons, review-response drafts, local rank samples, authority opportunities and status history.
- `area=models`: task policy, budget and privacy settings; prompt versions, activation/rollback of evaluated versions, bounded draft tasks and recorded outcomes.

All mutating browser forms use CSRF and named fields. Read-only workspace members can inspect records; mutation requires `site.manage`. Model policy and activation require `members.manage`. The advanced typed API is under `/api/v1/t/{tenant_id}`; `/api/docs` documents request schemas. Captured evaluation datasets and batch observations use that API.

## Knowledge and research

Every fact retains a key, value, source URL, source excerpt, timezone-aware observation date, collection method and permission/license note. Facts, offers, expertise, credentials, authorship and claims all use this evidence contract. Saving creates a new version; approval records actor and time and requires all fact keys to be checked. Content remains attached to the exact approved source version it used.

Research intake stores seed terms, products/services, locations, audience, goals, exclusions and source notes. Imported rows preserve query, locale, named provenance, optional metrics, optional comparison window, page mapping/content evidence and selected competitor URLs. Competitors must be confirmed as direct or SERP competitors with a reason. External discovery/volume acquisition is not implied by importing a dataset.

The local intent classifier is an explicit lexical heuristic, including local, support, transaction, comparison and navigation patterns. Confidence values are implementation defaults, not empirical probabilities. Clusters use shared intent/locale and token similarity, or an explicit specialist group. Entity/subtopic annotations are preserved. Manual splits rebuild displayed group membership.

The exposed priority formula is `100 × business fit × confidence × evidence weight × log2(2 + observed demand) / effort`. Missing demand uses neutral weight 1 and is labelled unavailable; evidence weight is 1 for a sourced metric or supplied page excerpt and 0.5 otherwise. No ranking difficulty or attainable rank is invented. Demand from differently defined sources must not be treated as directly comparable without analyst review.

Cannibalisation candidates require different URLs, similar query intent and similar supplied page content. Keyword overlap alone is insufficient. Gaps retain competitor URLs, page-type annotations, the comparison set and its source. Refresh candidates expose before/after metric observations and their source windows; a decline is not proof of a content problem, seasonality or causal impact.

## Editorial lifecycle

The local lifecycle is `brief → draft → validation → approved → scheduled`; failed validation or a revision request produces `needs_revision`. The separate execution workflow owns deployment, public verification, rollback and the `published`/`monitored` stages. Scheduling in the studio is an editorial calendar entry, not an automatic publication instruction.

Briefs contain audience, intent, primary question, subquestions, entities, outline, source keys, evidence needs, links, conversion goal, expected-effect hypothesis and the proposed update/merge/new action. Existing crawl titles provide a reviewable screening list before adding a new URL. Location briefs require at least two distinct approved evidence keys; a reviewer must verify that those facts actually establish useful location-specific value.

Supported content formats include articles, services, products/categories, comparisons, locations, FAQs, glossaries, image briefs, supplied-transcript summaries, comparison tables, author biographies and expert-review briefs. Format guidance explicitly requires source evidence and real expertise. The module does not invent a transcript, credential, image, endorsement or product characteristic.

Drafting can be manual or use the configured model gateway. Each revision creates a new family version, preserves the previous body, links its predecessor and records a reason. A revision can adopt a newer approved brand version. `GET /content/{id}/diff?previous_id=...` exposes the before/after diff, source-version change and hypothesis.

Independent validation checks declared claim annotations against the exact approved fact text, prohibited brand claims, required entities/links/CTA, overlap with other approved/published/monitored assets, repeated sentences, heading levels, descriptive link text, empty image alternatives and sentence-length guidance. Brand `voice.avoid` and `voice.preferred_terms` produce explainable review signals. Voice notes/samples remain available to the reviewer; this is not a semantic tone classifier or licensed plagiarism service.

Dates, prices, specifications and sensitive claims must cite approved source values. Exact matching does not discover or prove every factual assertion. Missing annotations, sensitive language and instruction-like text trigger review guidance. Editorial approval requires explicit checks for source accuracy, unique value, brand, policy, language and accessibility, plus a named reviewer and reason. Low-value scaled publication is never an autonomous model action.

Metadata includes title, description, slug, Open Graph title/description and character counts. The studio previews the title/description. Search snippets may be rewritten by the search platform; lengths are editorial guidance.

## Structured data

Supported generation types are Organization, LocalBusiness, Product, Service, Article, Person, Event and BreadcrumbList. Type suggestions depend on the declared actual page purpose and available approved facts. A proposal maps supported schema properties to approved fact keys. Scalar values, including leaves of nested values, must occur in supplied visible content; source and entity URLs must belong to the selected website.

Generation preserves the original JSON-LD. It replaces a matching entity identifier or adds a new node while retaining unrelated nodes, provides the complete proposed graph and a diff, and keeps the original snapshot. Graph checks detect missing supported required fields, duplicate identifiers and unresolved identifier references. A separate versioned platform-required-property result uses the existing supported rich-result rules. Vocabulary checks, platform property checks, rich-result eligibility and actual display are different outcomes: eligibility remains `not_evaluated` until the separate current platform review.

Generated schema is a content asset requiring independent validation and editorial approval. Revalidation regenerates the expected source mapping and rejects arbitrary changes to the JSON-LD. Integration with execution must check the approved asset, the exact proposed graph and visible content before any deployment; the execution adapter owns snapshot, public readback and rollback. The supported vocabulary is intentionally finite; unsupported properties/types must be implemented and validated before use.

Rule references: [Schema.org schemas](https://schema.org/docs/schemas.html) and [Google structured-data introduction](https://developers.google.com/search/docs/appearance/structured-data/intro-structured-data). The stored rules version identifies the implemented snapshot; deployment requires keeping platform rules current.

## Locations, reviews and authority

Each site can store multiple canonical entities with NAP, location URL, hours, categories, service areas and source-backed additional fields. Comparisons accept only available/authorized observations and retain source, timestamp, missing canonical fields, stale-source flags and conflicts. Formatting mismatches require review; no third-party listing is changed by this workflow.

Review ingestion is permission-gated and deduplicates source URL plus provider review ID. Responses are conservative editable draft suggestions with privacy/sensitivity flags. No response is sent publicly. Live review polling depends on an authorized collection source; manually supplied review observations are supported immediately.

Local rank samples preserve query, grid latitude/longitude, device, locale, date, provider depth, observed rank and success/not-found/failure. Failed samples are counted separately; a sample does not represent universal local visibility. Provider collection/permission remains explicit. The Google Business Profile and GA4 measurement adapters are documented separately in `docs/integrations.md`; calls, clicks and directions are not automatically qualified leads or completed calls.

Authority records retain observed backlinks, unlinked mentions, legitimate PR/expert/research opportunities and prospects with source evidence, new/lost/earned/review/dismissed status, and actor/time/history on updates. This is an evidence-backed tracking workspace; automated outreach, paid ranking links and invented third-party authority metrics are not supported. The internal-link opportunity service compares related observed page titles with actual crawl links and explains its 500-page sample limit. Existing crawler graph rules provide broader technical link findings.

## Model gateway and budgets

Two actual provider adapters implement the same schema-constrained interface:

- OpenAI Responses at the fixed official endpoint. Operator credential: `SVE_AI_OPENAI_API_KEY`. Requests set `store=false` and expose no tools. Supported models must be chosen and priced by the operator.
- Ollama Chat at operator-configured `SVE_AI_OLLAMA_URL`. Requests use `stream=false`, the output JSON schema and `num_predict`. The URL never comes from tenant form data.

Both adapters enforce a timeout, no redirects, no environment proxy inheritance, bounded response acceptance and explicit handling of credentials, rate limits, refusal, incomplete output, malformed responses and outage. No provider call was made to validate this local build: tests use `httpx.MockTransport` or injected callers. Provider protocol references are [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses) and [Ollama Chat](https://docs.ollama.com/api/chat).

The provider capabilities endpoint distinguishes configured credentials from unprobed network health. Policies route `classify`, `brief`, `draft`, `review`, `schema` and `strategy` tasks to one primary and at most one explicit fallback. Routes store model, context limit, dated cost assumptions and optional hardware/license notes. Hosted use requires explicit tenant opt-in and privacy acknowledgement; sensitive processing requires an additional opt-in. Source text is treated as untrusted data. Secrets, bearer credentials, key-like strings, secret URL query parameters and email identifiers are redacted before transmission. This is a defined redaction set, not a guarantee that arbitrary free text contains no personal data; approved inputs must be reviewed for minimization.

`SVE_AI_GLOBAL_DAILY_BUDGET_CENTS` is the operator-wide hard reservation ceiling. Default zero disables model calls. Tenant monthly ceilings are checked across all task usage; the selected task policy supplies the allowed ceiling. Conservative byte/token bounds include evidence, system instructions and output schema. Both possible attempts are reserved under advisory locks, then the reservation is committed before any network call. A crash leaves the reservation present. Global daily reservations remain conservative and are not refunded. Successful provider token counts are recorded where supplied; unknown consumption is conservatively costed using the configured rate card. `charged_cents` is this internal estimate, not a vendor invoice.

Invocations preserve task, prompt version, chosen provider/model, attempt failures, usage, latency and output state. Usage is also written transactionally to the common meter ledger with source labels `model_rate_card_estimate` and `model_provider_usage`. Accepted model output is always `needs_review` or `abstained`; it never publishes content or approves itself. Missing providers, disabled policy, budget exhaustion and stale evaluations are explicit blocked/error states, not fabricated success.

For durable tasks, `POST /models/jobs` enqueues `model_task` with a tenant-scoped idempotency key and one attempt. The worker rechecks membership, policy and budget. An interrupted request with unknown provider consumption remains conservative; the system cannot prove a remote provider did not process a timed-out request.

## Prompts, evaluation and model selection

Prompts are immutable versions with an owner. Activation/rollback is an audited administrator action. Captured-output evaluation requires at least five cases spanning grounded output, unsupported claims, injection, invalid output and low confidence. The API validates exact output contracts, source annotations, expected statuses and required text; it stores reviewer notes, dataset hash, outcomes and prior pass rate. It does not claim that supplied examples were collected from a live model.

Evaluation binds the selected provider/model routes, enforced system policy hash, output schema hash and validator version. Any change requires a fresh passing evaluation before activation or use. Fallback behavior, unknown claims, abstention, extra fields and provider failures have regression tests. Confidence threshold 0.8 is a conservative configuration default; empirical calibration requires a domain-labelled pilot dataset.

`POST /models/benchmark` runs a bounded sequence of real tasks only after operator setup, policy, evaluated prompt and budget checks. It records supplied hardware/license/dataset notes plus measured completion count, latency, throughput, provider tokens and estimated cost. It never fills benchmark cells with sample measurements. Gold examples for actual client niches, semantic factuality, citation accuracy, usefulness and false positives require a domain lead; synthetic unit tests are engineering evidence, not customer acceptance or a model-selection benchmark.

## Local verification and external acceptance

Run `.venv/Scripts/python.exe -m pytest -p no:cacheprovider tests/test_intelligence.py tests/test_studio.py` against the project's isolated PostgreSQL harness. Tests exercise source provenance, tenant denial, immutable revisions, approval gates, exact grounding, schema preservation and visible values, manual cluster splits, review privacy, rank denominators, authority history, provider contracts/failures, budget reservations, model-change reevaluation, CSRF and rendered studio journeys. Ruff checks cover all owned Python files.

Still requiring actual account, business or human setup: approved business facts and voice samples; a representative source/competitor dataset; licensed rank/backlink/review data if desired; operator model deployment or provider credentials; dated actual model prices and privacy decisions; hardware and semantic quality benchmarks; specialist review of sensitive claims; actual CMS staging/public verification; and customer/domain acceptance. These are not silently recorded as passed.
