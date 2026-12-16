# 10-Principle Thinking Framework — OSDM SEO Stack

**Cross-cutting reasoning framework. Every master run's analysis phase (Sections 2-14 of `master-run-final-output.md`) applies this framework before recommendations get committed.**

Adapted from Agrici Daniel's `claude-seo` methodology (MIT-licensed, attribution in `references/github-research.md`), tuned for OSDM's Australian dental / pest control / trades / adult e-commerce verticals.

**Why this exists:** Most SEO reasoning is pattern-matched from templates. Templates get outdated (FAQPage rich results retired May 2026, HowTo retired Sept 2023, INP replaced FID March 2024). A first-principles thinking framework survives currency drift because it questions assumptions instead of repeating them.

---

## The 4 phases, 10 principles

### Phase 1 — PERCEIVE (see what is actually there)

**P1. OBSERVE external.** What does the SERP actually show for this query, today? Page types, entities, freshness signals, SERP features present, AI Overview coverage. Don't reason from remembered SERPs; check the live one.

**P2. OBSERVE internal.** What does the client's actual page contain, right now? Full byte-level content, existing schema, current word count, actual internal link topology. Not what the CMS template implies is there. Not what the last audit said. Now.

**P3. LISTEN.** What does the client, the practitioner, the technician, or the customer actually say? Captured expert voice from `expert-voice-protocol.md`, real reviews, real GBP Q&A, real search-console query strings the page already appears for. Not what we imagine they'd say.

### Phase 2 — ANALYZE (make sense of what's there)

**P4. THINK.** Apply first-principles reasoning to what P1-P3 surfaced. Why does the SERP look like this? What is Google rewarding here? Which observed patterns are causal, which are coincidental? Don't retrofit a template.

**P5. CONNECT lateral.** What adjacent SERPs, adjacent client pages, adjacent verticals show the same pattern? A pest control content-depth threshold in Melbourne likely applies in Brisbane. A dental page-type mismatch on Warner Lakes All-on-4 might repeat on Warner Lakes Implants. Cluster-level insights beat page-level ones.

**P6. CONNECT system.** How does this page interact with the rest of the site? Cannibalisation, hub-spoke architecture, redirect chains, linking authority flow, canonical mapping. A recommendation that fixes one page but breaks three others is a regression, not an improvement.

### Phase 3 — VALIDATE (stress-test before committing)

**P7. FEEL.** Does the recommendation actually solve the user's search intent, or just optimise for a keyword? Read the recommendation as the searcher. Would they get what they wanted? Would they trust the page? Would they convert?

**P8. ACCEPT.** What constraints are non-negotiable? AHPRA rules for dental. APVMA labels + AS 3660.1 for termite work. Australian Consumer Law for pricing wording. State licensing wording for trades. Captured expert voice status. Client sign-off requirements. Recommendations that ignore constraints are theatre — accept the constraint, work inside it.

### Phase 4 — ACT (produce output)

**P9. CREATE.** Produce the recommendation in the canonical output format — 8-field structure (Finding · Evidence · Impact · Priority · Owner · Steps · Verification · Falsifiability). The 8th field, falsifiability, is the "how would we know this failed?" check that separates SEO recommendations from SEO wishlist items.

**P10. GROW.** After ship, monitor the leading indicator, not the lagging one. Rankings are lagging (30-90 day feedback loop). Leading indicators: crawl frequency, GSC impressions on target queries, dwell time trend, click-through-rate for served impressions. Design every recommendation to have a leading indicator worth tracking before the ranking moves.

---

## Applied to the 8-field output standard

Every OSDM recommendation carries these 8 fields:

| Field | Sourced from principles |
|---|---|
| **Finding** | P1 + P2 (what is actually observed) |
| **Evidence** | P1 + P2 + P3 (byte-level captured proof, not paraphrase) |
| **Impact** | P4 + P5 + P6 (first-principles + lateral + system reasoning about why it matters) |
| **Priority** | P7 + P8 (searcher benefit vs constraint compatibility) |
| **Owner** | P8 (which OSDM skill or which client role is accountable) |
| **Steps** | P9 (specific action, not "consider optimising") |
| **Verification** | P10 (leading indicator, monitored inside a defined window) |
| **Falsifiability** | P9 + P10 (explicit statement of what would prove this recommendation wrong — the "if X does not happen within Y days, the hypothesis is dead" clause) |

Recommendations lacking any of these 8 fields are INCOMPLETE and blocked at the QA gate (item 16 of `final-master-qa-checklist.md`: implementation-readiness).

---

## Currency check discipline (from `references/github-research.md`)

The framework's Phase 1 (PERCEIVE) is where currency errors get caught. Before applying any pattern from memory, check whether the source primary document has been updated:

- Google Search Central / structured data reference (schema types deprecated regularly — FAQPage rich results retired 7 May 2026; HowTo retired Sept 2023; SpecialAnnouncement, ClaimReview, VehicleListing, EstimatedSalary, LearningVideo, CourseInfo carousel retired June 2025)
- Google Core Web Vitals reference (INP replaced FID as a Core Web Vital 12 March 2024)
- Google's AI Optimization Guide (states AEO and GEO are rebranded labels for SEO; AI Overviews grounded in same ranking systems as classic Search)
- AHPRA Advertising Guidelines (updated periodically; check version date before applying wording rules)
- APVMA label directions (product-specific; check active registration status)
- Australian Standards (AS 3660.1 for termite management, others per vertical)
- ACCC / Australian Consumer Law guidance (pricing, warranties, guarantees)

Primary sources beat cached knowledge. When in doubt, fetch the primary source before recommending.

---

## Application example — Warner Lakes Dental All-on-4

**P1 OBSERVE external:** SERP top-5 for `all on 4 dental implants brisbane` mix service pages + procedure education. AI Overview present covering procedure steps + recovery. PAA has 5 questions surfaced.

**P2 OBSERVE internal:** Client page is pure commercial (H1 with superlative, pricing, CTA). No procedure info, no FAQ, no recovery timeline, no Service schema. Contains fake testimonial block.

**P3 LISTEN:** Captured dentist (per classifier v1.4) has AHPRA reg + years experience + specialisations documented. Reviews mention treatment day anxiety and cost transparency as themes.

**P4 THINK:** SERP hybrid intent (commercial + informational). Google rewards pages that answer intent + demonstrate practitioner. Client page fails both — sells but doesn't inform, mentions "us" but not the actual dentist.

**P5 CONNECT lateral:** Same intent-mismatch likely repeats on Implants page and Full Mouth Reconstruction page (WLD portfolio). Cluster-level rewrite plan needed.

**P6 CONNECT system:** /dental-implants/ competes for overlapping head term (cannibalisation). Fix All-on-4 without differentiating Implants creates worse cannibalisation.

**P7 FEEL:** Searcher wanting Brisbane All-on-4 wants: what it costs, who does it, what the day looks like, how long recovery takes, why this practice vs others. Current page answers only "what it costs" and "why us" (with breaches).

**P8 ACCEPT:** AHPRA breaches on "best" + fake testimonials — non-negotiable removals. Australian Consumer Law breach on "cheapest" — non-negotiable rewrite. Captured expert voice status is `captured` — can integrate real dentist details, cannot invent additional ones.

**P9 CREATE:** 7 specific recommendations in 8-field format (see Section 6 of the WLD worked example — `example-master-run-warner-lakes.md`).

**P10 GROW:** Leading indicators: GSC impressions on `all on 4 brisbane` variants (30-day trend), AI Overview inclusion check (weekly manual audit), CTR on served impressions (14-day rolling). Ranking movement expected 45-90 days post-ship — do not panic if not visible before day 45.

---

## When to override the framework

**Never.** The framework is not a suggestion. Every master run must apply it. If time pressure makes full application impossible, produce fewer recommendations, not thinner ones. Ten recommendations without falsifiability checks are worse than three with them.

The framework is what separates the OSDM stack from generic SEO templates that get outdated and fabricate confidence.
