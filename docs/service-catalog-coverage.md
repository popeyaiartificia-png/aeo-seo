# Service catalog coverage

Generated from `docs/catalog-coverage.json` by `scripts/build_catalog_coverage.py`; `scripts/check_requirements.py` fails if any
implementation symbol or test function below does not exist. Every bullet of
`artificia-aeo-seo-expanded-service-catalog.png` is listed.

**150 bullets:** Working 126, Partial 5, Missing 0, Awaiting external 19

| Status | Meaning |
|---|---|
| Working | Implemented and verified locally (fixtures or sandbox) |
| Partial | Part of the bullet works; the note says exactly what is missing |
| Missing | Not built |
| Awaiting external | Code verified with fixtures; live use needs the named credential or account |

## AI Visibility (AEO / GEO)

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Brand setup: names, aliases, domains and category | Working | `sve/integrations.py:create_benchmark`<br>`sve/intelligence.py:save_brand` | `test_collect_every_engine_through_governed_import` | AI visibility > Create another benchmark |  |
| Prompt and question research by region and language | Working | `sve/integrations.py:add_query`<br>`sve/intelligence.py:classify_intent` | `test_research_does_not_invent_demand_or_infer_cannibalisation_from_keywords` | AI visibility > Add a representative query |  |
| Automated AI answer runs across ChatGPT, Perplexity, Gemini, Claude and Copilot | Partial | `sve/answer_engines.py:call_engine`<br>`sve/answer_engines.py:schedule_collection` | `test_collect_every_engine_through_governed_import` | All features > Ask AI engines | ChatGPT/Perplexity/Gemini/Claude run through official APIs with tenant keys (live runs need keys). Copilot has no public API: manual authorized import only. |
| Google AI Overviews and AI Mode tracking | Awaiting external | `sve/answer_engines.py:build_request` | `test_collect_every_engine_through_governed_import` | All features > Ask AI engines | Via DataForSEO SERP; needs a DataForSEO account. |
| Mention rate, citation rate, share of voice and mention position | Working | `sve/integrations.py:summarize_observations`<br>`sve/measurement_ui.py:visibility_story` | `test_mentions_citations_references_and_recommendations_are_distinct` | AI visibility (trend + detailed results) |  |
| Sentiment and recommendation tracking | Working | `sve/integrations.py:assess_mentions`<br>`sve/integrations.py:review_brand_assessment` | `test_assessment_candidates_and_mention_position` | AI visibility > Detailed results | Lexical candidates plus human review. |
| Citation sources: your site, competitors and third parties | Working | `sve/measurement_ui.py:visibility_story` | `test_citation_page_evidence_discloses_lexical_signal_without_claiming_accuracy` | AI visibility > Who the answers cite |  |
| Competitor AI visibility comparisons | Working | `sve/integrations.py:summarize_observations` | `test_mentions_citations_references_and_recommendations_are_distinct` | AI visibility > Mention rate by round |  |
| Repeat runs, variance tracking and visibility history | Working | `sve/answer_engines.py:schedule_collection`<br>`sve/measurement_ui.py:visibility_story` | `test_collect_every_engine_through_governed_import` | AI visibility trend |  |
| AEO readiness audits: answer structure and crawler access | Working | `sve/readiness.py:observe_page`<br>`sve/rules.py:ai_crawlers_blocked` | `test_page_readiness_keeps_evidence_separate_from_semantic_acceptance` | Website > page evidence |  |
| Crawler access reports for GPTBot, ClaudeBot, PerplexityBot and Google-Extended | Working | `sve/bot_probes.py:run_probe`<br>`sve/rules.py:ai_crawlers_blocked` | `test_comparison_records_status_noindex_canonical_and_simulation_limits` | Website > Bot access |  |
| llms.txt generator and checker | Working | `sve/aeo.py:validate_llms_txt`<br>`sve/aeo.py:generate_llms_txt` | `test_llms_txt_validation_and_generation` | All features > llms.txt |  |
| Entity profiles: organizations, people, sameAs and Wikidata | Working | `sve/aeo.py:wikidata_observation`<br>`sve/aeo.py:same_as_gaps` | `test_wikidata_observation_and_same_as_gaps` | All features > Wikidata |  |
| Bring-your-own model key | Working | `sve/integrations.py:create_connection` | `test_engine_connections_need_model_and_never_accept_endpoints` | All features > Connect a service |  |

## Technical SEO Audits

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| On-page: titles, descriptions, headings, canonicals, robots, meta tags, OG/Twitter, structured data, deprecated tags, inline CSS | Working | `sve/rules.py:missing_title`<br>`sve/rules.py:canonical_conflict`<br>`sve/rules.py:social_preview`<br>`sve/rules.py:inline_css` | `test_precision_recall` | Audits > Findings |  |
| Content: word count, top words, keyword density, text-to-HTML ratio, content length | Working | `sve/parse.py:content_stats`<br>`sve/rules.py:thin_content` | `test_page_signals_and_content_stats` | Website > page evidence |  |
| Links: internal/external, broken, orphan pages, redirect chains, unsafe cross-origin links, social links | Working | `sve/rules.py:broken_links`<br>`sve/rules.py:orphans`<br>`sve/rules.py:redirect_chains`<br>`sve/rules.py:unsafe_blank` | `test_precision_recall` | Audits > Findings |  |
| Indexing: robots.txt, XML sitemaps, 404 handling, hreflang, index coverage, Google and Bing previews | Working | `sve/rules.py:sitemap_noindex`<br>`sve/rules.py:not_found_handling`<br>`sve/rules.py:hreflang_invalid`<br>`sve/tools.py:search_previews`<br>`sve/integrations.py:inspect_url` | `test_precision_recall`<br>`test_bing_metrics_inspection_and_indexnow` | Audits > Findings; Website > previews | Index coverage needs a Search Console connection for live data. |
| Performance: load time, TTFB, size, requests, DOM, defer, compression, HTTP/2, image formats, lazy loading, CWV via PageSpeed | Working | `sve/rules.py:slow_response`<br>`sve/rules.py:dom_size`<br>`sve/rules.py:no_compression`<br>`sve/rules.py:no_lazy_images` | `test_perf005_slow_response_rule`<br>`test_crux_field_data_is_separate_from_lab` | Audits > Findings | PageSpeed Core Web Vitals need a PageSpeed key. |
| Security: HTTPS, SSL, HSTS, CSP, Referrer-Policy, mixed content, insecure forms, server signatures, plaintext emails, SPF, safe browsing | Working | `sve/rules.py:no_hsts`<br>`sve/rules.py:security_headers`<br>`sve/rules.py:mixed_content`<br>`sve/rules.py:insecure_forms`<br>`sve/tools.py:email_auth_check`<br>`sve/tools.py:safe_browsing` | `test_precision_recall` | Audits > Findings; Tools | Safe-browsing lookup needs a Google key. |
| Rendering: comparison of raw HTML and JavaScript-rendered output | Working | `sve/rendering.py:render_page`<br>`sve/rules.py:js_dependent` | `test_real_renderer_compares_raw_and_inline_javascript` | Website > page evidence | Needs the Playwright browser installed. |
| Images: alt text, format, size and lazy loading | Working | `sve/rules.py:images_missing_alt`<br>`sve/rules.py:main_image_lazy`<br>`sve/rules.py:large_without_srcset`<br>`sve/assets.py:inspect_images` | `test_precision_recall` | Audits > Findings | IMG-002 and IMG-003 added in this pass. |
| Issue prioritization, history, regression tracking and fix verification | Working | `sve/findings.py:score`<br>`sve/findings.py:resolution_observed`<br>`sve/web.py:findings_page` | `test_recurrence_resolution_and_regression`<br>`test_overview_and_findings_redesign` | Overview > Waiting for fix verification; Findings evidence panel > Verify fix |  |
| Bulk, sitemap and raw HTML input, plus recurring audits | Working | `sve/crawler.py:discover_sitemaps`<br>`sve/tenancy.py:update_schedule` | `test_schedule_changes_replace_pending_jobs` | Website > schedule |  |

## Keyword & Content Strategy

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Seed topic intake, keyword research and intent classification | Working | `sve/intelligence.py:create_research`<br>`sve/intelligence.py:classify_intent` | `test_research_does_not_invent_demand_or_infer_cannibalisation_from_keywords` | Content > Research |  |
| Topic clusters, entities, content gap analysis and opportunity scoring | Working | `sve/intelligence.py:analyse_research` | `test_gap_and_refresh_carry_sample_and_window_limits` | Content > Research |  |
| Keyword cannibalisation detection | Working | `sve/intelligence.py:analyse_research` | `test_research_requires_content_evidence_for_overlap` | Content > Research |  |
| Competitor discovery | Awaiting external | `sve/search_data.py:competitors` | `test_keywords_serp_competitors_and_backlinks` | All features > Find competitors | DataForSEO key. |
| Content briefs, evidence-based drafts and editorial workflows | Working | `sve/intelligence.py:create_brief`<br>`sve/intelligence.py:revise_content` | `test_content_success_still_requires_human_review` | Content |  |
| Fact and source checking, brand and tone checks, readability | Working | `sve/intelligence.py:validate_content` | `test_content_detects_unsupported_claims_and_brand_violations` | Content |  |
| Originality and duplicate content review | Working | `sve/intelligence.py:validate_content`<br>`sve/rules.py:near_duplicates` | `test_content_duplicate_check_requires_editorial_action` | Content |  |
| Web-wide plagiarism checking | Awaiting external | `sve/search_data.py:plagiarism_check` | `test_plagiarism_requires_operator_key` | All features > Plagiarism | Copyscape key. |
| Content refresh and content decay analysis | Working | `sve/search_data.py:content_decay` | `test_content_decay_from_search_console_points` | All features > Pages losing traffic | Uses Search Console data. |
| SEO metadata generation | Working | `sve/intelligence.py:metadata`<br>`sve/cms_automation.py:render` | `test_render_and_rule_validation` | All features > Bulk titles |  |

## Measurement & Reporting

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Search Console, GA4, PageSpeed and Google Business Profile connections | Awaiting external | `sve/integrations.py:oauth_start`<br>`sve/integrations.py:fetch_metrics`<br>`sve/integrations.py:business_profile_snapshot` | `test_gsc_adapter_request_and_source_dimensions`<br>`test_ga4_contract_keeps_quota_and_thresholding_metadata` | Reports > Connections | Verified with fixtures; live use needs a Google OAuth client and property access. |
| Impressions, clicks, CTR, position, baselines and metric definitions | Working | `sve/integrations.py:aggregate_metrics`<br>`sve/integrations.py:save_baseline` | `test_gsc_adapter_request_and_source_dimensions` | Reports |  |
| Data freshness, data gaps and anomaly alerts | Working | `sve/catalog_extras.py:connector_health`<br>`sve/integrations.py:check_alerts` | `test_missing_pagespeed_data_is_not_invented` | All features > Analytics health |  |
| Branded multilingual PDF reports, CSV and JSON exports, scheduled reports | Working | `sve/reports.py:render_pdf`<br>`sve/integrations.py:report_csv`<br>`sve/integrations.py:schedule_report` | `test_branding_pdf_and_share_links` | Reports |  |
| White-label reports with custom domains and logos | Working | `sve/reports.py:save_branding`<br>`sve/reports.py:verify_report_domain` | `test_branding_pdf_and_share_links` | All features > White-label | Custom domain needs a DNS record. |
| Public, private and password-protected report links | Working | `sve/reports.py:create_share`<br>`sve/reports.py:shared_report_unlock` | `test_branding_pdf_and_share_links` | All features > Share a report |  |
| Alerts via in-app, webhook, email, Slack, Teams, Discord, Telegram, SMS and WhatsApp | Working | `sve/channels.py:dispatch`<br>`sve/channels.py:send` | `test_channel_send_payloads`<br>`test_dispatch_and_outbox_delivery_with_retry` | All features > Alert channels | SMS and WhatsApp need Twilio; outbound sends are disabled locally. |
| Bing Webmaster Tools and IndexNow | Working | `sve/integrations.py:bing_submit_urls`<br>`sve/aeo.py:indexnow_submit` | `test_bing_metrics_inspection_and_indexnow` | All features > Bing / IndexNow | Live submission needs a Bing key; external writes are off locally. |

## Schema & Structured Data

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Schema selection: Organization, LocalBusiness, Product, Service, Article, Breadcrumb, Person, FAQ | Working | `sve/intelligence.py:schema_candidates`<br>`sve/intelligence.py:generate_schema` | `test_schema_uses_verified_mapping_and_visible_text` | Content > Schema |  |
| JSON-LD generation, graph validation and checks against visible content | Working | `sve/intelligence.py:validate_schema_graph`<br>`sve/rules.py:jsonld_missing_props` | `test_schema_graph_rejects_duplicates_and_unresolved_entities` | Content > Schema |  |
| WordPress schema deployment and rollback | Working | `sve/execution.py:execute_change`<br>`sve/execution.py:rollback_change` | `test_mismatch_restores_snapshot_and_pauses_site` | Delivery > Change approvals | Verified with WordPress fixtures; live publishing disabled. |
| FAQ schema generator and JSON Schema tool | Working | `sve/tools.py:faq_schema`<br>`sve/tools.py:json_to_schema` | `test_generators` | Tools |  |

## Local SEO

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Location modeling, NAP consistency and local landing pages | Working | `sve/intelligence.py:save_entity`<br>`sve/intelligence.py:compare_entity` | `test_entity_comparison_retains_conflicting_source` | Content > Locations |  |
| Google Business Profile reporting | Awaiting external | `sve/integrations.py:business_profile_snapshot` | `test_gsc_adapter_request_and_source_dimensions` | Reports > Connections | GBP API access approval required. |
| Local pack and rank tracking | Awaiting external | `sve/search_data.py:local_rank_grid` | `test_local_grid_geometry_and_ranks` | All features > Local rank grid | DataForSEO key. |
| Review and response drafts | Working | `sve/intelligence.py:review_response` | `test_review_response_never_publishes_or_repeats_sensitive_details` | Content | Drafts only; never published. |
| Local citation and directory monitoring | Working | `sve/search_data.py:check_listing` | `test_unlinked_mentions_and_listing_checks` | All features > Directory listing check |  |
| Call and lead attribution | Working | `sve/execution.py:attribute_lead` | `test_lead_policy_capture_attribution_and_suppression_journey` | Delivery > Leads |  |

## Off-Page SEO & Authority

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Backlink discovery and authority tracking | Awaiting external | `sve/search_data.py:backlinks`<br>`sve/intelligence.py:save_authority` | `test_keywords_serp_competitors_and_backlinks` | All features > Backlinks | DataForSEO key. |
| Live link and citation verification | Working | `sve/integrations.py:verify_citations` | `test_citation_page_evidence_discloses_lexical_signal_without_claiming_accuracy` | AI visibility > Check citation URL accessibility |  |
| Domain authority, DA/PA and domain rating lookups through licensed providers | Awaiting external | `sve/search_data.py:authority_metrics` | `test_keywords_serp_competitors_and_backlinks` | All features > Authority scores | Moz, Ahrefs or DataForSEO keys. |
| Digital PR and unlinked mention discovery | Awaiting external | `sve/search_data.py:unlinked_mentions` | `test_unlinked_mentions_and_listing_checks` | All features > Unlinked mentions | DataForSEO key. |

## Metadata & CMS Automation

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Bulk title, description and URL templates with product, category and brand variables | Working | `sve/cms_automation.py:render`<br>`sve/cms_automation.py:preview_rule` | `test_render_and_rule_validation` | All features > Bulk titles |  |
| Automatic metadata for new products, multilingual and multistore | Working | `sve/cms_automation.py:handle_metadata_rule_batch`<br>`sve/cms_automation.py:save_rule` | `test_metadata_batch_rejects_stale_preview_and_replays` | All features > Bulk titles |  |
| Automatic image alt text, image titles and link titles | Working | `sve/cms_automation.py:proposed_payload` | `test_preview_and_apply_create_governed_proposals` | All features > Bulk titles |  |
| Friendly URLs, redirect mapping and migration planning | Working | `sve/cms_automation.py:plan_migration`<br>`sve/cms_automation.py:verify_migration` | `test_migration_plan_and_verification` | All features > Site migration |  |
| WordPress post, page and JSON-LD updates with previews, diffs, canary rollout and rollback | Working | `sve/execution.py:preview_change`<br>`sve/execution.py:exact_diff`<br>`sve/execution.py:rollback_change` | `test_canary_and_daily_budget_are_enforced`<br>`test_signup_to_verified_wordpress_change_and_dashboard` | Delivery > Change approvals | Verified against WordPress fixtures; live writes disabled during verification. |
| PrestaShop, custom PHP, Shopify and Webflow adapters | Partial | `sve/cms_automation.py:plan_platform_metadata`<br>`sve/cms_automation.py:php_overrides`<br>`sve/cms_automation.py:export_file` | `test_platform_exports_and_php_overrides` | All features > Shopify / Webflow / PrestaShop | Read adapters, import files and a PHP override include; direct writes to these platforms stay off until a rollback contract is validated. |

## Leads & Agency Services

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Free website audit for lead capture | Working | `sve/catalog_extras.py:free_audit_form`<br>`sve/catalog_extras.py:free_audit_submit` | `test_free_audit_page_respects_lead_policy` | /free-audit/<workspace>; All features > Free audit page | Public page added in this pass. |
| Lead scoring, provenance and CRM handoff | Working | `sve/execution.py:lead_score`<br>`sve/execution.py:route_lead` | `test_verified_lead_audit_and_crm_controls_queue_without_network` | Delivery > Leads | CRM delivery is queued, not sent, locally. |
| Controlled outreach with human review | Working | `sve/execution.py:queue_outreach` | `test_verified_lead_audit_and_crm_controls_queue_without_network` | Delivery > Leads | Outreach disabled during verification. |
| Proposals, tasks, client approvals and managed delivery queues | Working | `sve/execution.py:create_task`<br>`sve/execution.py:approve_change` | `test_managed_task_journey_and_csrf` | Delivery |  |
| Plans, billing and usage metering | Awaiting external | `sve/execution_api.py:checkout`<br>`sve/execution_api.py:usage` | `test_billing_ui_requires_configuration_explicit_intent_and_safe_provider_url` | Delivery > Operations; All features > Billing | Stripe keys; billing disabled locally. |
| Multi-client workspaces and roles | Working | `sve/tenancy.py:create_tenant`<br>`sve/tenancy.py:add_member` | `test_role_permissions_enforced_server_side` | Masthead website switcher; Settings |  |
| REST API and API keys | Working | `sve/catalog_extras.py:create_api_key`<br>`sve/catalog_extras.py:resolve_api_key`<br>`sve/deps.py:api_user` | `test_api_key_scope_tenant_binding_and_revocation` | All features > API keys; /api/docs | Workspace keys added in this pass. |

## Free SEO Tools

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Meta tag analyzer and generator, Open Graph and Twitter card generators | Working | `sve/tools.py:meta_tags`<br>`sve/tools.py:page_analyzer` | `test_generators` | /tools |  |
| robots.txt and .htaccess generators, redirect checker, HTTP header checker, index checker | Working | `sve/tools.py:robots_txt`<br>`sve/tools.py:htaccess_redirects`<br>`sve/tools.py:http_check`<br>`sve/tools.py:indexability` | `test_indexability_reports_engine_specific_directives` | /tools |  |
| Keyword density and suggestions, SERP checker, UTM builder and page size checker | Partial | `sve/tools.py:keyword_density`<br>`sve/tools.py:keyword_suggestions`<br>`sve/tools.py:utm_builder`<br>`sve/search_data.py:serp_check` | `test_new_tools_and_observation_plan` | /tools | Suggestions are pattern-based with no search volume; the SERP checker needs DataForSEO. |
| WHOIS, DNS, IP and reverse IP, SSL checker, hosting checker, domain age and uptime | Working | `sve/tools.py:rdap_domain`<br>`sve/tools.py:dns_lookup`<br>`sve/tools.py:reverse_dns`<br>`sve/tools.py:tls_check`<br>`sve/tools.py:ip_hosting`<br>`sve/tools.py:availability` | `test_network_tools_use_guarded_fetcher` | /tools |  |
| Minifiers, JSON validator, slug converter, word counter, reading time, case converter | Working | `sve/tools.py:minify`<br>`sve/tools.py:json_validator`<br>`sve/tools.py:slugify`<br>`sve/tools.py:word_counter`<br>`sve/tools.py:case_converter` | `test_text_and_converters` | /tools |  |
| YouTube tag, title, description, hashtag tools, channel and video statistics | Awaiting external | `sve/tools.py:youtube_metadata_draft`<br>`sve/tools.py:youtube_video`<br>`sve/tools.py:youtube_channel` | `test_youtube_needs_operator_key` | /tools | Statistics need SVE_YOUTUBE_API_KEY; drafts work offline. |

## Search Visibility Packages

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Autonomous Search Visibility: self-serve SaaS | Working | `sve/execution.py:SERVICE_PLANS`<br>`sve/tenancy.py:PLANS` | `test_progress_renders_named_usage_and_preferences_without_json_serialization` | /pricing; Delivery > Operations |  |
| Managed Search Visibility: CMS automation, off-page and agency delivery with SLAs | Working | `sve/execution.py:task_sla`<br>`sve/execution.py:SERVICE_PLANS` | `test_managed_task_journey_and_csrf` | Delivery > Managed tasks |  |

## Onboarding & Ownership

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Onboard sites with markets, goals, CMS and crawl limits | Working | `sve/tenancy.py:create_site`<br>`sve/web.py:site_create` | `test_crawl_settings_validate_no_go_paths_and_preserve_existing_policy` | Add website |  |
| Verify site ownership by file, meta tag or DNS TXT | Working | `sve/tenancy.py:verify_site` | `test_signup_to_verified_wordpress_change_and_dashboard` | Website > Verify ownership |  |
| Scope ownership to authorized domains and subdomains, with expiry and revocation | Working | `sve/crawler.py:scope_hosts`<br>`sve/tenancy.py:verify_site` | `test_site_registration_rejects_internal_hosts` | Website settings |  |

## Technical SEO & Evidence

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Discover pages through sitemap and internal links; normalize URLs | Working | `sve/crawler.py:discover_sitemaps`<br>`sve/net.py:normalize_url` | `test_normalize` | Audit run |  |
| Group audits by website and discover new sitemap URLs on a schedule | Working | `sve/jobs.py:handle_schedule_crawl` | `test_schedule_changes_replace_pending_jobs` | Website > schedule |  |
| Explore per-finding evidence: URL, timestamp, headers, excerpts, method and confidence | Working | `sve/web.py:findings_page`<br>`sve/web.py:page_evidence` | `test_finding_evidence_contract`<br>`test_overview_and_findings_redesign` | Audits > Findings evidence panel | Redesigned as a searchable list with an evidence panel. |
| Summarize audit findings and suggest targeted improvements | Working | `sve/findings.py:scorecard`<br>`sve/web.py:portfolio` | `test_scorecard_denominators` | Overview > Needs attention |  |
| Inspect image dimensions, filenames, srcset and loading priority | Working | `sve/parse.py:extract`<br>`sve/assets.py:inspect_images`<br>`sve/rules.py:large_without_srcset` | `test_precision_recall` | Findings IMG-002 / IMG-003 | srcset, sizes and fetchpriority evidence added. |
| Check image-specific robots directives in meta tags and headers | Working | `sve/rules.py:no_image_index` | `test_every_rule_has_a_golden_case` | Findings |  |
| Verify Google index coverage with Search Console URL Inspection | Awaiting external | `sve/integrations.py:inspect_url` | `test_bing_metrics_inspection_and_indexnow` | All features > Is my page on Google? | Search Console connection. |
| Separate Lighthouse lab results from CrUX real-user data | Working | `sve/integrations.py:fetch_metrics` | `test_crux_field_data_is_separate_from_lab` | Reports |  |
| Preview search snippets for Yandex and Yahoo | Working | `sve/tools.py:search_previews` | `test_generators` | Website > previews |  |
| Warn about blank, duplicate or overlong metadata | Working | `sve/rules.py:duplicate_titles`<br>`sve/rules.py:title_length`<br>`sve/rules.py:long_description` | `test_precision_recall` | Findings |  |

## AI Visibility & Citation Evidence

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Import authorized AI answers and label interface, model and search mode | Working | `sve/integrations.py:import_observation` | `test_collect_every_engine_through_governed_import` | AI visibility > Record an answer |  |
| Version prompt cohorts and preserve raw answers for repeatable benchmarks | Working | `sve/integrations.py:approve_benchmark` | `test_collect_every_engine_through_governed_import` | AI visibility > Benchmarks |  |
| Show successful and planned observation counts alongside visibility metrics | Working | `sve/integrations.py:observation_plan` | `test_new_tools_and_observation_plan` | AI visibility > coverage strip | Added in this pass. |
| Track citation-source frequency and inspect supporting answer evidence | Working | `sve/measurement_ui.py:visibility_story` | `test_demo_seed_builds_a_labelled_workspace` | AI visibility > Who the answers cite > Source answers | Drill-down added in this pass. |
| Compare AI access policies with authorized site or CDN crawler logs | Working | `sve/aeo.py:analyse_crawler_logs` | `test_crawler_log_comparison_with_robots` | All features > AI crawler log check |  |

## Content & Editorial Workflow

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Maintain versioned, source-backed brand, product, location and audience facts | Working | `sve/intelligence.py:save_brand`<br>`sve/intelligence.py:validate_source` | `test_source_requires_provenance` | Content > Brand facts |  |
| Record fact owners, validity windows, citations and prohibited claims | Working | `sve/intelligence.py:save_brand` | `test_source_requires_provenance` | Content > Brand facts |  |
| Import sourced queries and flag uncertain search-intent classifications | Working | `sve/intelligence.py:classify_intent` | `test_unlicensed_keyword_metrics_are_rejected` | Content > Research |  |
| Suggest internal links using page and topic evidence | Working | `sve/intelligence.py:internal_link_opportunities` | `test_studio_research_mapping_and_local_tracking_forms` | Content |  |
| Build briefs by page type and validate draft coverage against the brief | Working | `sve/intelligence.py:build_brief`<br>`sve/intelligence.py:validate_content` | `test_content_success_still_requires_human_review` | Content |  |
| Compare draft revisions and bind approval to the reviewed version | Working | `sve/intelligence.py:content_diff` | `test_publish_requires_draft_preview_and_independent_approval` | Content |  |
| Rewrite original content using approved facts and explicit sources | Working | `sve/intelligence.py:revise_content` | `test_content_detects_unsupported_claims_and_brand_violations` | Content | Model calls need a model key; spending disabled locally. |
| Review draft accessibility and flag unsupported or conflicting claims | Working | `sve/intelligence.py:validate_content` | `test_content_detects_unsupported_claims_and_brand_violations` | Content |  |

## CMS, Media & Localization

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Configure saved metadata rules by language and shop, with scheduled batches | Working | `sve/cms_automation.py:save_rule` | `test_render_and_rule_validation` | All features > Bulk titles |  |
| Filter metadata updates by product or category and preserve existing fields | Working | `sve/cms_automation.py:validate_rule`<br>`sve/execution.py:matches` | `test_metadata_checks_and_matches` | All features > Bulk titles |  |
| Set sitewide fallback metadata and page-specific PHP overrides | Working | `sve/cms_automation.py:php_overrides` | `test_platform_exports_and_php_overrides` | All features > Platforms |  |
| Use SKU, supplier, attribute, price and parent category variables | Working | `sve/cms_automation.py:resource_variables` | `test_render_and_rule_validation` | All features > Bulk titles |  |
| Preview URL migrations and validate canonicals, sitemap entries and links | Working | `sve/cms_automation.py:plan_migration` | `test_migration_plan_and_verification` | All features > Site migration |  |
| Apply mapped image metadata to thumbnails, featured images, ACF and WooCommerce | Partial | `sve/cms_automation.py:proposed_payload`<br>`sve/execution.py:MEDIA_FIELDS` | `test_preview_and_apply_create_governed_proposals` | All features > Bulk titles | WordPress media and WooCommerce product images are covered; ACF fields are not mapped. |
| Per-image overrides, exclusions and decorative images with empty alt | Working | `sve/cms_automation.py:validate_rule` | `test_render_and_rule_validation` | All features > Bulk titles |  |
| Manage image loading while preserving responsive variants and critical-image priority | Working | `sve/rules.py:main_image_lazy`<br>`sve/rules.py:large_without_srcset` | `test_precision_recall` | Findings IMG-002 / IMG-003 | Detection and guidance; changes go through approvals. |
| Verify live WordPress output and reconcile uncertain writes before rollback | Working | `sve/execution.py:_postchecks`<br>`sve/execution.py:_rollback` | `test_worker_recovery_after_write_marker_needs_reconciliation` | Delivery > Change approvals |  |

## Local Search

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Track geo-specific queries by device and location, including local rank grids | Awaiting external | `sve/search_data.py:local_rank_grid`<br>`sve/intelligence_api.py:local_rank` | `test_local_grid_geometry_and_ranks` | All features > Local rank grid | DataForSEO key. |
| Flag inconsistencies against approved business details and propose corrections | Working | `sve/intelligence.py:compare_entity` | `test_entity_comparison_retains_conflicting_source` | Content > Locations |  |
| Distinguish GBP action clicks from measured calls and leads | Working | `sve/integrations.py:GBP_METRICS`<br>`sve/execution.py:attribute_lead` | `test_lead_policy_capture_attribution_and_suppression_journey` | Reports |  |

## Measurement & Delivery

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Report GA4 key events, conversions and revenue with attribution windows | Awaiting external | `sve/catalog_extras.py:ga4_attribution`<br>`sve/integrations.py:fetch_metrics`<br>`sve/integrations.py:build_report` | `test_ga4_attribution_settings_flow_into_reports` | All features > Analytics health; Reports | GA4 Data and Admin API calls and report output pass with fixtures. Live verification needs an authorized GA4 property. |
| Monitor connector health and backfill missing analytics periods | Working | `sve/catalog_extras.py:connector_health`<br>`sve/catalog_extras.py:backfill` | `test_hub_and_every_feature_page_render` | All features > Analytics health | Added in this pass; renders, gap logic not unit-tested. |
| Preserve provider dimensions, coverage and metric definitions in exports | Working | `sve/integrations.py:METRIC_DICTIONARY`<br>`sve/integrations.py:report_csv` | `test_gsc_adapter_request_and_source_dimensions` | Reports |  |
| Use baseline snapshots to compare equivalent periods and audit runs | Working | `sve/integrations.py:compare_baseline`<br>`sve/findings.py:diff_runs` | `test_recurrence_resolution_and_regression` | Reports |  |
| Include charts and sources in multilingual branded PDF reports | Working | `sve/reports.py:render_pdf` | `test_branding_pdf_and_share_links` | Reports |  |
| Send verified regression, expiry, collection failure and budget alerts | Working | `sve/integrations.py:check_alerts`<br>`sve/channels.py:dispatch` | `test_dispatch_and_outbox_delivery_with_retry` | Alert channels |  |
| Track delivery receipts and support browser push and Google Chat | Awaiting external | `sve/catalog_extras.py:push_to_tenant`<br>`sve/catalog_extras.py:encrypt_push`<br>`sve/channels.py:send` | `test_push_encryption_round_trip_and_vapid`<br>`test_devices_page_is_the_only_script_page` | Account menu > Browser alerts | Push needs SVE_VAPID_PRIVATE_KEY; the page shows 'Awaiting setup' until then. Google Chat works. |

## Authority & Social Content

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Import backlink reports and export verified placement results | Working | `sve/intelligence.py:save_authority` | `test_studio_research_mapping_and_local_tracking_forms` | Content > Authority |  |
| Inspect anchors, destinations, link attributes and final URLs | Working | `sve/intelligence.py:save_authority`<br>`sve/search_data.py:backlinks` | `test_keywords_serp_competitors_and_backlinks` | All features > Backlinks |  |
| Track evidence for legitimate link and digital PR outreach | Working | `sve/intelligence.py:save_authority` | `test_studio_research_mapping_and_local_tracking_forms` | Content > Authority |  |
| Embed an authorized social timeline with responsive layouts and source links | Working | `sve/catalog_extras.py:create_feed`<br>`sve/catalog_extras.py:embed_feed` | `test_feed_parsing_filters_and_embed_csp` | All features > Social timeline | RSS, Atom and JSON feeds; added in this pass. |
| Filter social items, control media display and cache approved feeds | Working | `sve/catalog_extras.py:configure_feed`<br>`sve/catalog_extras.py:visible_items` | `test_feed_parsing_filters_and_embed_csp` | All features > Social timeline |  |

## Agency Workspace & Client Delivery

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Record lead consent, deduplicate submissions and explain qualification scores | Working | `sve/execution.py:capture_lead`<br>`sve/execution.py:lead_score` | `test_lead_form_cannot_omit_consent_or_bypass_verification` | Delivery > Leads |  |
| Track CRM delivery and rejected lead handoffs | Working | `sve/execution.py:route_lead`<br>`sve/execution.py:process_delivery` | `test_verified_lead_audit_and_crm_controls_queue_without_network` | Delivery > Leads |  |
| Manage account and report emails with delivery, bounce and suppression tracking | Working | `sve/execution.py:_deliver_email`<br>`sve/execution.py:suppress_lead` | `test_lead_policy_capture_attribution_and_suppression_journey` | Delivery | Email sending disabled locally. |
| Assign owners and deadlines, and record completion evidence | Working | `sve/execution.py:create_task`<br>`sve/execution.py:update_task` | `test_managed_task_journey_and_csrf` | Delivery > Managed tasks |  |
| Show onboarding progress and verified improvements | Working | `sve/web.py:portfolio`<br>`sve/findings.py:resolution_observed` | `test_progress_renders_named_usage_and_preferences_without_json_serialization` | Overview; Delivery > Progress |  |
| Manage subscription entitlements, invoices, coupons and refunds | Awaiting external | `sve/catalog_extras.py:invoices`<br>`sve/catalog_extras.py:request_refund`<br>`sve/catalog_extras.py:decide_refund`<br>`sve/execution_api.py:checkout` | `test_refund_gating_and_partner_attribution` | All features > Billing | Promotion codes at Stripe checkout; refund submission needs billing plus SVE_BILLING_REFUNDS_ENABLED (both off). |
| Manage MFA, workspace access, audit history, retention and client data export | Working | `sve/auth.py:start_totp`<br>`sve/audit.py:verify_chain`<br>`sve/tenancy.py:export_tenant` | `test_mfa_login_flow`<br>`test_tenant_export_removes_nested_credentials_and_auth_hashes_without_mutating_records` | Account; Settings; Activity |  |

## Additional SEO & URL Tools

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Open Graph checker and search-snippet preview tools | Working | `sve/tools.py:page_analyzer`<br>`sve/tools.py:search_previews` | `test_network_tools_use_guarded_fetcher` | /tools |  |
| Bulk URL opener, URL rewriting helper, URL parser and URL encoder/decoder | Working | `sve/tools.py:bulk_urls`<br>`sve/tools.py:url_rewrite`<br>`sve/tools.py:url_parser`<br>`sve/tools.py:url_codec` | `test_new_tools_and_observation_plan` | /tools | Bulk opener added in this pass. |
| Site availability checker, ping, HTTP/2 and compression checks | Working | `sve/tools.py:availability`<br>`sve/tools.py:tls_check`<br>`sve/tools.py:http_check` | `test_network_tools_use_guarded_fetcher` | /tools |  |
| Internationalized domain conversion and user-agent parsing | Working | `sve/tools.py:idn_converter`<br>`sve/tools.py:user_agent_parser` | `test_text_and_converters` | /tools |  |
| WordPress theme detector and page text extractor | Working | `sve/tools.py:wordpress_theme`<br>`sve/tools.py:page_text` | `test_network_tools_use_guarded_fetcher` | /tools |  |

## Additional Text & Code Tools

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| QR code generator and Base64 encoder/decoder | Working | `sve/tools.py:qr_code`<br>`sve/tools.py:base64_tool` | `test_text_and_converters` | /tools |  |
| Binary, color and timestamp converters, UUID generation | Working | `sve/tools.py:binary_tool`<br>`sve/tools.py:color_converter`<br>`sve/tools.py:timestamp_converter`<br>`sve/tools.py:uuid_generator` | `test_text_and_converters` | /tools |  |
| Duplicate-line removal, cleanup, replacement, comparison and reversal | Working | `sve/tools.py:text_tools`<br>`sve/tools.py:text_compare` | `test_text_and_converters` | /tools |  |
| Text-to-hashtags and JSON-to-JSON-Schema generation | Working | `sve/tools.py:text_to_hashtags`<br>`sve/tools.py:json_to_schema` | `test_generators` | /tools |  |

## Additional YouTube Research Tools

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Explore trending videos and search for channels | Awaiting external | `sve/tools.py:youtube_search` | `test_youtube_needs_operator_key` | /tools | SVE_YOUTUBE_API_KEY. |
| Look up YouTube channel IDs and generate embed code | Awaiting external | `sve/tools.py:youtube_channel`<br>`sve/tools.py:youtube_embed`<br>`sve/tools.py:youtube_id` | `test_generators`<br>`test_youtube_channel_lookup_and_offline_id` | /tools | Embed code and direct channel ID extraction work offline. Handle and username lookup require SVE_YOUTUBE_API_KEY. |
| Check video region restrictions | Awaiting external | `sve/tools.py:youtube_video` | `test_youtube_needs_operator_key` | /tools | SVE_YOUTUBE_API_KEY. |

## Additional Platform Options

| Item | Status | Implementation | Test | In the app | Note |
|---|---|---|---|---|---|
| Responsive and installable web app with localization and right-to-left layouts | Partial | `sve/catalog_extras.py:manifest`<br>`sve/catalog_extras.py:service_worker`<br>`sve/i18n.py:translate` | `test_shell_localisation_and_rtl`<br>`test_devices_page_is_the_only_script_page` | Account menu > Language | Installable, RTL-aware shell; only navigation and shell strings are translated (en, es, fr, ar). Page bodies stay in English. |
| Opt-in public directory and original marketing pages | Working | `sve/catalog_extras.py:save_directory`<br>`sve/catalog_extras.py:directory`<br>`sve/catalog_extras.py:pricing` | `test_directory_opt_in_and_pricing` | /directory, /pricing; All features > Public directory |  |
| File conversion, image optimization and OCR for user-owned files | Working | `sve/catalog_extras.py:convert_table`<br>`sve/catalog_extras.py:optimize_image`<br>`sve/catalog_extras.py:ocr_image` | `test_file_tools`<br>`test_ocr_returns_extracted_text_without_network`<br>`test_ocr_reports_awaiting_setup_without_tesseract` | All features > Files | OCR uses local Tesseract and installed language data. Set SVE_TESSERACT_PATH for a custom install. |
| Subscription administration and optional partner or affiliate management | Working | `sve/catalog_extras.py:set_partner_code`<br>`sve/catalog_extras.py:partner_report`<br>`sve/catalog_extras.py:attribute_referral` | `test_refund_gating_and_partner_attribution` | All features > Billing |  |
