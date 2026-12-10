# ruff: noqa: E501 - catalog data rows read best on one line
"""Source of docs/catalog-coverage.json: every bullet of artificia-aeo-seo-expanded-service-catalog.png with status,
implementing symbols, tests and where to find it in the app. Run, then `scripts/check_requirements.py` validates references."""
import json
import sys
from collections import Counter
from pathlib import Path

W, P, M, X = "working", "partial", "missing", "awaiting_external"
T = "tests/"
S: list = []


def sec(name, rows):
    S.append((name, rows))


sec("AI Visibility (AEO / GEO)", [
    ("Brand setup: names, aliases, domains and category", W, ["sve/integrations.py:create_benchmark", "sve/intelligence.py:save_brand"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "AI visibility > Create another benchmark", ""),
    ("Prompt and question research by region and language", W, ["sve/integrations.py:add_query", "sve/intelligence.py:classify_intent"],
     [T + "test_intelligence.py:test_research_does_not_invent_demand_or_infer_cannibalisation_from_keywords"], "AI visibility > Add a representative query", ""),
    ("Automated AI answer runs across ChatGPT, Perplexity, Gemini, Claude and Copilot", P,
     ["sve/answer_engines.py:call_engine", "sve/answer_engines.py:schedule_collection"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "All features > Ask AI engines",
     "ChatGPT/Perplexity/Gemini/Claude run through official APIs with tenant keys (live runs need keys). Copilot has no public API: "
     "manual authorized import only."),
    ("Google AI Overviews and AI Mode tracking", X, ["sve/answer_engines.py:build_request"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "All features > Ask AI engines", "Via DataForSEO SERP; needs a DataForSEO account."),
    ("Mention rate, citation rate, share of voice and mention position", W, ["sve/integrations.py:summarize_observations", "sve/measurement_ui.py:visibility_story"],
     [T + "test_integrations.py:test_mentions_citations_references_and_recommendations_are_distinct"], "AI visibility (trend + detailed results)", ""),
    ("Sentiment and recommendation tracking", W, ["sve/integrations.py:assess_mentions", "sve/integrations.py:review_brand_assessment"],
     [T + "test_answer_engines.py:test_assessment_candidates_and_mention_position"], "AI visibility > Detailed results", "Lexical candidates plus human review."),
    ("Citation sources: your site, competitors and third parties", W, ["sve/measurement_ui.py:visibility_story"],
     [T + "test_integrations.py:test_citation_page_evidence_discloses_lexical_signal_without_claiming_accuracy"], "AI visibility > Who the answers cite", ""),
    ("Competitor AI visibility comparisons", W, ["sve/integrations.py:summarize_observations"],
     [T + "test_integrations.py:test_mentions_citations_references_and_recommendations_are_distinct"], "AI visibility > Mention rate by round", ""),
    ("Repeat runs, variance tracking and visibility history", W, ["sve/answer_engines.py:schedule_collection", "sve/measurement_ui.py:visibility_story"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "AI visibility trend", ""),
    ("AEO readiness audits: answer structure and crawler access", W, ["sve/readiness.py:observe_page", "sve/rules.py:ai_crawlers_blocked"],
     [T + "test_readiness.py:test_page_readiness_keeps_evidence_separate_from_semantic_acceptance"], "Website > page evidence", ""),
    ("Crawler access reports for GPTBot, ClaudeBot, PerplexityBot and Google-Extended", W, ["sve/bot_probes.py:run_probe", "sve/rules.py:ai_crawlers_blocked"],
     [T + "test_bot_probes.py:test_comparison_records_status_noindex_canonical_and_simulation_limits"], "Website > Bot access", ""),
    ("llms.txt generator and checker", W, ["sve/aeo.py:validate_llms_txt", "sve/aeo.py:generate_llms_txt"],
     [T + "test_aeo.py:test_llms_txt_validation_and_generation"], "All features > llms.txt", ""),
    ("Entity profiles: organizations, people, sameAs and Wikidata", W, ["sve/aeo.py:wikidata_observation", "sve/aeo.py:same_as_gaps"],
     [T + "test_aeo.py:test_wikidata_observation_and_same_as_gaps"], "All features > Wikidata", ""),
    ("Bring-your-own model key", W, ["sve/integrations.py:create_connection"],
     [T + "test_answer_engines.py:test_engine_connections_need_model_and_never_accept_endpoints"], "All features > Connect a service", ""),
])
sec("Technical SEO Audits", [
    ("On-page: titles, descriptions, headings, canonicals, robots, meta tags, OG/Twitter, structured data, deprecated tags, inline CSS", W,
     ["sve/rules.py:missing_title", "sve/rules.py:canonical_conflict", "sve/rules.py:social_preview", "sve/rules.py:inline_css"],
     [T + "test_rules_golden.py:test_precision_recall"], "Audits > Findings", ""),
    ("Content: word count, top words, keyword density, text-to-HTML ratio, content length", W, ["sve/parse.py:content_stats", "sve/rules.py:thin_content"],
     [T + "test_net_robots_parse.py:test_page_signals_and_content_stats"], "Website > page evidence", ""),
    ("Links: internal/external, broken, orphan pages, redirect chains, unsafe cross-origin links, social links", W,
     ["sve/rules.py:broken_links", "sve/rules.py:orphans", "sve/rules.py:redirect_chains", "sve/rules.py:unsafe_blank"],
     [T + "test_rules_golden.py:test_precision_recall"], "Audits > Findings", ""),
    ("Indexing: robots.txt, XML sitemaps, 404 handling, hreflang, index coverage, Google and Bing previews", W,
     ["sve/rules.py:sitemap_noindex", "sve/rules.py:not_found_handling", "sve/rules.py:hreflang_invalid", "sve/tools.py:search_previews",
      "sve/integrations.py:inspect_url"],
     [T + "test_rules_golden.py:test_precision_recall", T + "test_delivery_reports.py:test_bing_metrics_inspection_and_indexnow"],
     "Audits > Findings; Website > previews", "Index coverage needs a Search Console connection for live data."),
    ("Performance: load time, TTFB, size, requests, DOM, defer, compression, HTTP/2, image formats, lazy loading, CWV via PageSpeed", W,
     ["sve/rules.py:slow_response", "sve/rules.py:dom_size", "sve/rules.py:no_compression", "sve/rules.py:no_lazy_images"],
     [T + "test_net_robots_parse.py:test_perf005_slow_response_rule", T + "test_delivery_reports.py:test_crux_field_data_is_separate_from_lab"],
     "Audits > Findings", "PageSpeed Core Web Vitals need a PageSpeed key."),
    ("Security: HTTPS, SSL, HSTS, CSP, Referrer-Policy, mixed content, insecure forms, server signatures, plaintext emails, SPF, safe browsing", W,
     ["sve/rules.py:no_hsts", "sve/rules.py:security_headers", "sve/rules.py:mixed_content", "sve/rules.py:insecure_forms",
      "sve/tools.py:email_auth_check", "sve/tools.py:safe_browsing"],
     [T + "test_rules_golden.py:test_precision_recall"], "Audits > Findings; Tools", "Safe-browsing lookup needs a Google key."),
    ("Rendering: comparison of raw HTML and JavaScript-rendered output", W, ["sve/rendering.py:render_page", "sve/rules.py:js_dependent"],
     [T + "test_browser.py:test_real_renderer_compares_raw_and_inline_javascript"], "Website > page evidence", "Needs the Playwright browser installed."),
    ("Images: alt text, format, size and lazy loading", W,
     ["sve/rules.py:images_missing_alt", "sve/rules.py:main_image_lazy", "sve/rules.py:large_without_srcset", "sve/assets.py:inspect_images"],
     [T + "test_rules_golden.py:test_precision_recall"], "Audits > Findings", "IMG-002 and IMG-003 added in this pass."),
    ("Issue prioritization, history, regression tracking and fix verification", W,
     ["sve/findings.py:score", "sve/findings.py:resolution_observed", "sve/web.py:findings_page"],
     [T + "test_rules_golden.py:test_recurrence_resolution_and_regression", T + "test_catalog_extras.py:test_overview_and_findings_redesign"],
     "Overview > Waiting for fix verification; Findings evidence panel > Verify fix", ""),
    ("Bulk, sitemap and raw HTML input, plus recurring audits", W, ["sve/crawler.py:discover_sitemaps", "sve/tenancy.py:update_schedule"],
     [T + "test_core_regressions.py:test_schedule_changes_replace_pending_jobs"], "Website > schedule", ""),
])
sec("Keyword & Content Strategy", [
    ("Seed topic intake, keyword research and intent classification", W, ["sve/intelligence.py:create_research", "sve/intelligence.py:classify_intent"],
     [T + "test_intelligence.py:test_research_does_not_invent_demand_or_infer_cannibalisation_from_keywords"], "Content > Research", ""),
    ("Topic clusters, entities, content gap analysis and opportunity scoring", W, ["sve/intelligence.py:analyse_research"],
     [T + "test_intelligence.py:test_gap_and_refresh_carry_sample_and_window_limits"], "Content > Research", ""),
    ("Keyword cannibalisation detection", W, ["sve/intelligence.py:analyse_research"],
     [T + "test_intelligence.py:test_research_requires_content_evidence_for_overlap"], "Content > Research", ""),
    ("Competitor discovery", X, ["sve/search_data.py:competitors"], [T + "test_search_data.py:test_keywords_serp_competitors_and_backlinks"],
     "All features > Find competitors", "DataForSEO key."),
    ("Content briefs, evidence-based drafts and editorial workflows", W, ["sve/intelligence.py:create_brief", "sve/intelligence.py:revise_content"],
     [T + "test_intelligence.py:test_content_success_still_requires_human_review"], "Content", ""),
    ("Fact and source checking, brand and tone checks, readability", W, ["sve/intelligence.py:validate_content"],
     [T + "test_intelligence.py:test_content_detects_unsupported_claims_and_brand_violations"], "Content", ""),
    ("Originality and duplicate content review", W, ["sve/intelligence.py:validate_content", "sve/rules.py:near_duplicates"],
     [T + "test_intelligence.py:test_content_duplicate_check_requires_editorial_action"], "Content", ""),
    ("Web-wide plagiarism checking", X, ["sve/search_data.py:plagiarism_check"], [T + "test_search_data.py:test_plagiarism_requires_operator_key"],
     "All features > Plagiarism", "Copyscape key."),
    ("Content refresh and content decay analysis", W, ["sve/search_data.py:content_decay"],
     [T + "test_search_data.py:test_content_decay_from_search_console_points"], "All features > Pages losing traffic", "Uses Search Console data."),
    ("SEO metadata generation", W, ["sve/intelligence.py:metadata", "sve/cms_automation.py:render"],
     [T + "test_cms_automation.py:test_render_and_rule_validation"], "All features > Bulk titles", ""),
])
sec("Measurement & Reporting", [
    ("Search Console, GA4, PageSpeed and Google Business Profile connections", X,
     ["sve/integrations.py:oauth_start", "sve/integrations.py:fetch_metrics", "sve/integrations.py:business_profile_snapshot"],
     [T + "test_integrations.py:test_gsc_adapter_request_and_source_dimensions", T + "test_integrations.py:test_ga4_contract_keeps_quota_and_thresholding_metadata"],
     "Reports > Connections", "Verified with fixtures; live use needs a Google OAuth client and property access."),
    ("Impressions, clicks, CTR, position, baselines and metric definitions", W, ["sve/integrations.py:aggregate_metrics", "sve/integrations.py:save_baseline"],
     [T + "test_integrations.py:test_gsc_adapter_request_and_source_dimensions"], "Reports", ""),
    ("Data freshness, data gaps and anomaly alerts", W, ["sve/catalog_extras.py:connector_health", "sve/integrations.py:check_alerts"],
     [T + "test_integrations.py:test_missing_pagespeed_data_is_not_invented"], "All features > Analytics health", ""),
    ("Branded multilingual PDF reports, CSV and JSON exports, scheduled reports", W,
     ["sve/reports.py:render_pdf", "sve/integrations.py:report_csv", "sve/integrations.py:schedule_report"],
     [T + "test_delivery_reports.py:test_branding_pdf_and_share_links"], "Reports", ""),
    ("White-label reports with custom domains and logos", W, ["sve/reports.py:save_branding", "sve/reports.py:verify_report_domain"],
     [T + "test_delivery_reports.py:test_branding_pdf_and_share_links"], "All features > White-label", "Custom domain needs a DNS record."),
    ("Public, private and password-protected report links", W, ["sve/reports.py:create_share", "sve/reports.py:shared_report_unlock"],
     [T + "test_delivery_reports.py:test_branding_pdf_and_share_links"], "All features > Share a report", ""),
    ("Alerts via in-app, webhook, email, Slack, Teams, Discord, Telegram, SMS and WhatsApp", W, ["sve/channels.py:dispatch", "sve/channels.py:send"],
     [T + "test_delivery_reports.py:test_channel_send_payloads", T + "test_delivery_reports.py:test_dispatch_and_outbox_delivery_with_retry"],
     "All features > Alert channels", "SMS and WhatsApp need Twilio; outbound sends are disabled locally."),
    ("Bing Webmaster Tools and IndexNow", W, ["sve/integrations.py:bing_submit_urls", "sve/aeo.py:indexnow_submit"],
     [T + "test_delivery_reports.py:test_bing_metrics_inspection_and_indexnow"], "All features > Bing / IndexNow",
     "Live submission needs a Bing key; external writes are off locally."),
])
sec("Schema & Structured Data", [
    ("Schema selection: Organization, LocalBusiness, Product, Service, Article, Breadcrumb, Person, FAQ", W,
     ["sve/intelligence.py:schema_candidates", "sve/intelligence.py:generate_schema"],
     [T + "test_intelligence.py:test_schema_uses_verified_mapping_and_visible_text"], "Content > Schema", ""),
    ("JSON-LD generation, graph validation and checks against visible content", W,
     ["sve/intelligence.py:validate_schema_graph", "sve/rules.py:jsonld_missing_props"],
     [T + "test_intelligence.py:test_schema_graph_rejects_duplicates_and_unresolved_entities"], "Content > Schema", ""),
    ("WordPress schema deployment and rollback", W, ["sve/execution.py:execute_change", "sve/execution.py:rollback_change"],
     [T + "test_execution.py:test_mismatch_restores_snapshot_and_pauses_site"], "Delivery > Change approvals",
     "Verified with WordPress fixtures; live publishing disabled."),
    ("FAQ schema generator and JSON Schema tool", W, ["sve/tools.py:faq_schema", "sve/tools.py:json_to_schema"],
     [T + "test_tools.py:test_generators"], "Tools", ""),
])
sec("Local SEO", [
    ("Location modeling, NAP consistency and local landing pages", W, ["sve/intelligence.py:save_entity", "sve/intelligence.py:compare_entity"],
     [T + "test_intelligence.py:test_entity_comparison_retains_conflicting_source"], "Content > Locations", ""),
    ("Google Business Profile reporting", X, ["sve/integrations.py:business_profile_snapshot"],
     [T + "test_integrations.py:test_gsc_adapter_request_and_source_dimensions"], "Reports > Connections", "GBP API access approval required."),
    ("Local pack and rank tracking", X, ["sve/search_data.py:local_rank_grid"], [T + "test_search_data.py:test_local_grid_geometry_and_ranks"],
     "All features > Local rank grid", "DataForSEO key."),
    ("Review and response drafts", W, ["sve/intelligence.py:review_response"],
     [T + "test_intelligence.py:test_review_response_never_publishes_or_repeats_sensitive_details"], "Content", "Drafts only; never published."),
    ("Local citation and directory monitoring", W, ["sve/search_data.py:check_listing"],
     [T + "test_search_data.py:test_unlinked_mentions_and_listing_checks"], "All features > Directory listing check", ""),
    ("Call and lead attribution", W, ["sve/execution.py:attribute_lead"],
     [T + "test_workspaces.py:test_lead_policy_capture_attribution_and_suppression_journey"], "Delivery > Leads", ""),
])
sec("Off-Page SEO & Authority", [
    ("Backlink discovery and authority tracking", X, ["sve/search_data.py:backlinks", "sve/intelligence.py:save_authority"],
     [T + "test_search_data.py:test_keywords_serp_competitors_and_backlinks"], "All features > Backlinks", "DataForSEO key."),
    ("Live link and citation verification", W, ["sve/integrations.py:verify_citations"],
     [T + "test_integrations.py:test_citation_page_evidence_discloses_lexical_signal_without_claiming_accuracy"],
     "AI visibility > Check citation URL accessibility", ""),
    ("Domain authority, DA/PA and domain rating lookups through licensed providers", X, ["sve/search_data.py:authority_metrics"],
     [T + "test_search_data.py:test_keywords_serp_competitors_and_backlinks"], "All features > Authority scores", "Moz, Ahrefs or DataForSEO keys."),
    ("Digital PR and unlinked mention discovery", X, ["sve/search_data.py:unlinked_mentions"],
     [T + "test_search_data.py:test_unlinked_mentions_and_listing_checks"], "All features > Unlinked mentions", "DataForSEO key."),
])
sec("Metadata & CMS Automation", [
    ("Bulk title, description and URL templates with product, category and brand variables", W,
     ["sve/cms_automation.py:render", "sve/cms_automation.py:preview_rule"], [T + "test_cms_automation.py:test_render_and_rule_validation"],
     "All features > Bulk titles", ""),
    ("Automatic metadata for new products, multilingual and multistore", W,
     ["sve/cms_automation.py:handle_metadata_rule_batch", "sve/cms_automation.py:save_rule"],
     [T + "test_execution.py:test_metadata_batch_rejects_stale_preview_and_replays"], "All features > Bulk titles", ""),
    ("Automatic image alt text, image titles and link titles", W, ["sve/cms_automation.py:proposed_payload"],
     [T + "test_cms_automation.py:test_preview_and_apply_create_governed_proposals"], "All features > Bulk titles", ""),
    ("Friendly URLs, redirect mapping and migration planning", W, ["sve/cms_automation.py:plan_migration", "sve/cms_automation.py:verify_migration"],
     [T + "test_cms_automation.py:test_migration_plan_and_verification"], "All features > Site migration", ""),
    ("WordPress post, page and JSON-LD updates with previews, diffs, canary rollout and rollback", W,
     ["sve/execution.py:preview_change", "sve/execution.py:exact_diff", "sve/execution.py:rollback_change"],
     [T + "test_execution.py:test_canary_and_daily_budget_are_enforced", T + "test_end_to_end.py:test_signup_to_verified_wordpress_change_and_dashboard"],
     "Delivery > Change approvals", "Verified against WordPress fixtures; live writes disabled during verification."),
    ("PrestaShop, custom PHP, Shopify and Webflow adapters", P,
     ["sve/cms_automation.py:plan_platform_metadata", "sve/cms_automation.py:php_overrides", "sve/cms_automation.py:export_file"],
     [T + "test_cms_automation.py:test_platform_exports_and_php_overrides"], "All features > Shopify / Webflow / PrestaShop",
     "Read adapters, import files and a PHP override include; direct writes to these platforms stay off until a rollback contract is validated."),
])
sec("Leads & Agency Services", [
    ("Free website audit for lead capture", W, ["sve/catalog_extras.py:free_audit_form", "sve/catalog_extras.py:free_audit_submit"],
     [T + "test_catalog_extras.py:test_free_audit_page_respects_lead_policy"], "/free-audit/<workspace>; All features > Free audit page",
     "Public page added in this pass."),
    ("Lead scoring, provenance and CRM handoff", W, ["sve/execution.py:lead_score", "sve/execution.py:route_lead"],
     [T + "test_workspaces.py:test_verified_lead_audit_and_crm_controls_queue_without_network"], "Delivery > Leads", "CRM delivery is queued, not sent, locally."),
    ("Controlled outreach with human review", W, ["sve/execution.py:queue_outreach"],
     [T + "test_workspaces.py:test_verified_lead_audit_and_crm_controls_queue_without_network"], "Delivery > Leads", "Outreach disabled during verification."),
    ("Proposals, tasks, client approvals and managed delivery queues", W, ["sve/execution.py:create_task", "sve/execution.py:approve_change"],
     [T + "test_workspaces.py:test_managed_task_journey_and_csrf"], "Delivery", ""),
    ("Plans, billing and usage metering", X, ["sve/execution_api.py:checkout", "sve/execution_api.py:usage"],
     [T + "test_workspaces.py:test_billing_ui_requires_configuration_explicit_intent_and_safe_provider_url"],
     "Delivery > Operations; All features > Billing", "Stripe keys; billing disabled locally."),
    ("Multi-client workspaces and roles", W, ["sve/tenancy.py:create_tenant", "sve/tenancy.py:add_member"],
     [T + "test_security.py:test_role_permissions_enforced_server_side"], "Masthead website switcher; Settings", ""),
    ("REST API and API keys", W, ["sve/catalog_extras.py:create_api_key", "sve/catalog_extras.py:resolve_api_key", "sve/deps.py:api_user"],
     [T + "test_catalog_extras.py:test_api_key_scope_tenant_binding_and_revocation"], "All features > API keys; /api/docs", "Workspace keys added in this pass."),
])
sec("Free SEO Tools", [
    ("Meta tag analyzer and generator, Open Graph and Twitter card generators", W, ["sve/tools.py:meta_tags", "sve/tools.py:page_analyzer"],
     [T + "test_tools.py:test_generators"], "/tools", ""),
    ("robots.txt and .htaccess generators, redirect checker, HTTP header checker, index checker", W,
     ["sve/tools.py:robots_txt", "sve/tools.py:htaccess_redirects", "sve/tools.py:http_check", "sve/tools.py:indexability"],
     [T + "test_tools.py:test_indexability_reports_engine_specific_directives"], "/tools", ""),
    ("Keyword density and suggestions, SERP checker, UTM builder and page size checker", P,
     ["sve/tools.py:keyword_density", "sve/tools.py:keyword_suggestions", "sve/tools.py:utm_builder", "sve/search_data.py:serp_check"],
     [T + "test_catalog_extras.py:test_new_tools_and_observation_plan"], "/tools",
     "Suggestions are pattern-based with no search volume; the SERP checker needs DataForSEO."),
    ("WHOIS, DNS, IP and reverse IP, SSL checker, hosting checker, domain age and uptime", W,
     ["sve/tools.py:rdap_domain", "sve/tools.py:dns_lookup", "sve/tools.py:reverse_dns", "sve/tools.py:tls_check", "sve/tools.py:ip_hosting",
      "sve/tools.py:availability"],
     [T + "test_tools.py:test_network_tools_use_guarded_fetcher"], "/tools", ""),
    ("Minifiers, JSON validator, slug converter, word counter, reading time, case converter", W,
     ["sve/tools.py:minify", "sve/tools.py:json_validator", "sve/tools.py:slugify", "sve/tools.py:word_counter", "sve/tools.py:case_converter"],
     [T + "test_tools.py:test_text_and_converters"], "/tools", ""),
    ("YouTube tag, title, description, hashtag tools, channel and video statistics", X,
     ["sve/tools.py:youtube_metadata_draft", "sve/tools.py:youtube_video", "sve/tools.py:youtube_channel"],
     [T + "test_tools.py:test_youtube_needs_operator_key"], "/tools", "Statistics need SVE_YOUTUBE_API_KEY; drafts work offline."),
])
sec("Search Visibility Packages", [
    ("Autonomous Search Visibility: self-serve SaaS", W, ["sve/execution.py:SERVICE_PLANS", "sve/tenancy.py:PLANS"],
     [T + "test_workspaces.py:test_progress_renders_named_usage_and_preferences_without_json_serialization"], "/pricing; Delivery > Operations", ""),
    ("Managed Search Visibility: CMS automation, off-page and agency delivery with SLAs", W, ["sve/execution.py:task_sla", "sve/execution.py:SERVICE_PLANS"],
     [T + "test_workspaces.py:test_managed_task_journey_and_csrf"], "Delivery > Managed tasks", ""),
])
sec("Onboarding & Ownership", [
    ("Onboard sites with markets, goals, CMS and crawl limits", W, ["sve/tenancy.py:create_site", "sve/web.py:site_create"],
     [T + "test_workspaces.py:test_crawl_settings_validate_no_go_paths_and_preserve_existing_policy"], "Add website", ""),
    ("Verify site ownership by file, meta tag or DNS TXT", W, ["sve/tenancy.py:verify_site"],
     [T + "test_end_to_end.py:test_signup_to_verified_wordpress_change_and_dashboard"], "Website > Verify ownership", ""),
    ("Scope ownership to authorized domains and subdomains, with expiry and revocation", W, ["sve/crawler.py:scope_hosts", "sve/tenancy.py:verify_site"],
     [T + "test_security.py:test_site_registration_rejects_internal_hosts"], "Website settings", ""),
])
sec("Technical SEO & Evidence", [
    ("Discover pages through sitemap and internal links; normalize URLs", W, ["sve/crawler.py:discover_sitemaps", "sve/net.py:normalize_url"],
     [T + "test_net_robots_parse.py:test_normalize"], "Audit run", ""),
    ("Group audits by website and discover new sitemap URLs on a schedule", W, ["sve/jobs.py:handle_schedule_crawl"],
     [T + "test_core_regressions.py:test_schedule_changes_replace_pending_jobs"], "Website > schedule", ""),
    ("Explore per-finding evidence: URL, timestamp, headers, excerpts, method and confidence", W, ["sve/web.py:findings_page", "sve/web.py:page_evidence"],
     [T + "test_rules_golden.py:test_finding_evidence_contract", T + "test_catalog_extras.py:test_overview_and_findings_redesign"],
     "Audits > Findings evidence panel", "Redesigned as a searchable list with an evidence panel."),
    ("Summarize audit findings and suggest targeted improvements", W, ["sve/findings.py:scorecard", "sve/web.py:portfolio"],
     [T + "test_rules_golden.py:test_scorecard_denominators"], "Overview > Needs attention", ""),
    ("Inspect image dimensions, filenames, srcset and loading priority", W,
     ["sve/parse.py:extract", "sve/assets.py:inspect_images", "sve/rules.py:large_without_srcset"],
     [T + "test_rules_golden.py:test_precision_recall"], "Findings IMG-002 / IMG-003", "srcset, sizes and fetchpriority evidence added."),
    ("Check image-specific robots directives in meta tags and headers", W, ["sve/rules.py:no_image_index"],
     [T + "test_rules_golden.py:test_every_rule_has_a_golden_case"], "Findings", ""),
    ("Verify Google index coverage with Search Console URL Inspection", X, ["sve/integrations.py:inspect_url"],
     [T + "test_delivery_reports.py:test_bing_metrics_inspection_and_indexnow"], "All features > Is my page on Google?", "Search Console connection."),
    ("Separate Lighthouse lab results from CrUX real-user data", W, ["sve/integrations.py:fetch_metrics"],
     [T + "test_delivery_reports.py:test_crux_field_data_is_separate_from_lab"], "Reports", ""),
    ("Preview search snippets for Yandex and Yahoo", W, ["sve/tools.py:search_previews"], [T + "test_tools.py:test_generators"], "Website > previews", ""),
    ("Warn about blank, duplicate or overlong metadata", W,
     ["sve/rules.py:duplicate_titles", "sve/rules.py:title_length", "sve/rules.py:long_description"],
     [T + "test_rules_golden.py:test_precision_recall"], "Findings", ""),
])
sec("AI Visibility & Citation Evidence", [
    ("Import authorized AI answers and label interface, model and search mode", W, ["sve/integrations.py:import_observation"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "AI visibility > Record an answer", ""),
    ("Version prompt cohorts and preserve raw answers for repeatable benchmarks", W, ["sve/integrations.py:approve_benchmark"],
     [T + "test_answer_engines.py:test_collect_every_engine_through_governed_import"], "AI visibility > Benchmarks", ""),
    ("Show successful and planned observation counts alongside visibility metrics", W, ["sve/integrations.py:observation_plan"],
     [T + "test_catalog_extras.py:test_new_tools_and_observation_plan"], "AI visibility > coverage strip", "Added in this pass."),
    ("Track citation-source frequency and inspect supporting answer evidence", W, ["sve/measurement_ui.py:visibility_story"],
     [T + "test_demo.py:test_demo_seed_builds_a_labelled_workspace"], "AI visibility > Who the answers cite > Source answers", "Drill-down added in this pass."),
    ("Compare AI access policies with authorized site or CDN crawler logs", W, ["sve/aeo.py:analyse_crawler_logs"],
     [T + "test_aeo.py:test_crawler_log_comparison_with_robots"], "All features > AI crawler log check", ""),
])
sec("Content & Editorial Workflow", [
    ("Maintain versioned, source-backed brand, product, location and audience facts", W, ["sve/intelligence.py:save_brand", "sve/intelligence.py:validate_source"],
     [T + "test_intelligence.py:test_source_requires_provenance"], "Content > Brand facts", ""),
    ("Record fact owners, validity windows, citations and prohibited claims", W, ["sve/intelligence.py:save_brand"],
     [T + "test_intelligence.py:test_source_requires_provenance"], "Content > Brand facts", ""),
    ("Import sourced queries and flag uncertain search-intent classifications", W, ["sve/intelligence.py:classify_intent"],
     [T + "test_intelligence.py:test_unlicensed_keyword_metrics_are_rejected"], "Content > Research", ""),
    ("Suggest internal links using page and topic evidence", W, ["sve/intelligence.py:internal_link_opportunities"],
     [T + "test_studio.py:test_studio_research_mapping_and_local_tracking_forms"], "Content", ""),
    ("Build briefs by page type and validate draft coverage against the brief", W, ["sve/intelligence.py:build_brief", "sve/intelligence.py:validate_content"],
     [T + "test_intelligence.py:test_content_success_still_requires_human_review"], "Content", ""),
    ("Compare draft revisions and bind approval to the reviewed version", W, ["sve/intelligence.py:content_diff"],
     [T + "test_execution.py:test_publish_requires_draft_preview_and_independent_approval"], "Content", ""),
    ("Rewrite original content using approved facts and explicit sources", W, ["sve/intelligence.py:revise_content"],
     [T + "test_intelligence.py:test_content_detects_unsupported_claims_and_brand_violations"], "Content", "Model calls need a model key; spending disabled locally."),
    ("Review draft accessibility and flag unsupported or conflicting claims", W, ["sve/intelligence.py:validate_content"],
     [T + "test_intelligence.py:test_content_detects_unsupported_claims_and_brand_violations"], "Content", ""),
])
sec("CMS, Media & Localization", [
    ("Configure saved metadata rules by language and shop, with scheduled batches", W, ["sve/cms_automation.py:save_rule"],
     [T + "test_cms_automation.py:test_render_and_rule_validation"], "All features > Bulk titles", ""),
    ("Filter metadata updates by product or category and preserve existing fields", W, ["sve/cms_automation.py:validate_rule", "sve/execution.py:matches"],
     [T + "test_cms_automation.py:test_metadata_checks_and_matches"], "All features > Bulk titles", ""),
    ("Set sitewide fallback metadata and page-specific PHP overrides", W, ["sve/cms_automation.py:php_overrides"],
     [T + "test_cms_automation.py:test_platform_exports_and_php_overrides"], "All features > Platforms", ""),
    ("Use SKU, supplier, attribute, price and parent category variables", W, ["sve/cms_automation.py:resource_variables"],
     [T + "test_cms_automation.py:test_render_and_rule_validation"], "All features > Bulk titles", ""),
    ("Preview URL migrations and validate canonicals, sitemap entries and links", W, ["sve/cms_automation.py:plan_migration"],
     [T + "test_cms_automation.py:test_migration_plan_and_verification"], "All features > Site migration", ""),
    ("Apply mapped image metadata to thumbnails, featured images, ACF and WooCommerce", P,
     ["sve/cms_automation.py:proposed_payload", "sve/execution.py:MEDIA_FIELDS"],
     [T + "test_cms_automation.py:test_preview_and_apply_create_governed_proposals"], "All features > Bulk titles",
     "WordPress media and WooCommerce product images are covered; ACF fields are not mapped."),
    ("Per-image overrides, exclusions and decorative images with empty alt", W, ["sve/cms_automation.py:validate_rule"],
     [T + "test_cms_automation.py:test_render_and_rule_validation"], "All features > Bulk titles", ""),
    ("Manage image loading while preserving responsive variants and critical-image priority", W,
     ["sve/rules.py:main_image_lazy", "sve/rules.py:large_without_srcset"], [T + "test_rules_golden.py:test_precision_recall"],
     "Findings IMG-002 / IMG-003", "Detection and guidance; changes go through approvals."),
    ("Verify live WordPress output and reconcile uncertain writes before rollback", W, ["sve/execution.py:_postchecks", "sve/execution.py:_rollback"],
     [T + "test_execution.py:test_worker_recovery_after_write_marker_needs_reconciliation"], "Delivery > Change approvals", ""),
])
sec("Local Search", [
    ("Track geo-specific queries by device and location, including local rank grids", X,
     ["sve/search_data.py:local_rank_grid", "sve/intelligence_api.py:local_rank"], [T + "test_search_data.py:test_local_grid_geometry_and_ranks"],
     "All features > Local rank grid", "DataForSEO key."),
    ("Flag inconsistencies against approved business details and propose corrections", W, ["sve/intelligence.py:compare_entity"],
     [T + "test_intelligence.py:test_entity_comparison_retains_conflicting_source"], "Content > Locations", ""),
    ("Distinguish GBP action clicks from measured calls and leads", W, ["sve/integrations.py:GBP_METRICS", "sve/execution.py:attribute_lead"],
     [T + "test_workspaces.py:test_lead_policy_capture_attribution_and_suppression_journey"], "Reports", ""),
])
sec("Measurement & Delivery", [
    ("Report GA4 key events, conversions and revenue with attribution windows", X,
     ["sve/catalog_extras.py:ga4_attribution", "sve/integrations.py:fetch_metrics", "sve/integrations.py:build_report"],
     [T + "test_integrations.py:test_ga4_attribution_settings_flow_into_reports"], "All features > Analytics health; Reports",
     "GA4 Data and Admin API calls and report output pass with fixtures. Live verification needs an authorized GA4 property."),
    ("Monitor connector health and backfill missing analytics periods", W, ["sve/catalog_extras.py:connector_health", "sve/catalog_extras.py:backfill"],
     [T + "test_features_web.py:test_hub_and_every_feature_page_render"], "All features > Analytics health", "Added in this pass; renders, gap logic not unit-tested."),
    ("Preserve provider dimensions, coverage and metric definitions in exports", W, ["sve/integrations.py:METRIC_DICTIONARY", "sve/integrations.py:report_csv"],
     [T + "test_integrations.py:test_gsc_adapter_request_and_source_dimensions"], "Reports", ""),
    ("Use baseline snapshots to compare equivalent periods and audit runs", W, ["sve/integrations.py:compare_baseline", "sve/findings.py:diff_runs"],
     [T + "test_rules_golden.py:test_recurrence_resolution_and_regression"], "Reports", ""),
    ("Include charts and sources in multilingual branded PDF reports", W, ["sve/reports.py:render_pdf"],
     [T + "test_delivery_reports.py:test_branding_pdf_and_share_links"], "Reports", ""),
    ("Send verified regression, expiry, collection failure and budget alerts", W, ["sve/integrations.py:check_alerts", "sve/channels.py:dispatch"],
     [T + "test_delivery_reports.py:test_dispatch_and_outbox_delivery_with_retry"], "Alert channels", ""),
    ("Track delivery receipts and support browser push and Google Chat", X,
     ["sve/catalog_extras.py:push_to_tenant", "sve/catalog_extras.py:encrypt_push", "sve/channels.py:send"],
     [T + "test_catalog_extras.py:test_push_encryption_round_trip_and_vapid", T + "test_catalog_extras.py:test_devices_page_is_the_only_script_page"],
     "Account menu > Browser alerts", "Push needs SVE_VAPID_PRIVATE_KEY; the page shows 'Awaiting setup' until then. Google Chat works."),
])
sec("Authority & Social Content", [
    ("Import backlink reports and export verified placement results", W, ["sve/intelligence.py:save_authority"],
     [T + "test_studio.py:test_studio_research_mapping_and_local_tracking_forms"], "Content > Authority", ""),
    ("Inspect anchors, destinations, link attributes and final URLs", W, ["sve/intelligence.py:save_authority", "sve/search_data.py:backlinks"],
     [T + "test_search_data.py:test_keywords_serp_competitors_and_backlinks"], "All features > Backlinks", ""),
    ("Track evidence for legitimate link and digital PR outreach", W, ["sve/intelligence.py:save_authority"],
     [T + "test_studio.py:test_studio_research_mapping_and_local_tracking_forms"], "Content > Authority", ""),
    ("Embed an authorized social timeline with responsive layouts and source links", W, ["sve/catalog_extras.py:create_feed", "sve/catalog_extras.py:embed_feed"],
     [T + "test_catalog_extras.py:test_feed_parsing_filters_and_embed_csp"], "All features > Social timeline", "RSS, Atom and JSON feeds; added in this pass."),
    ("Filter social items, control media display and cache approved feeds", W, ["sve/catalog_extras.py:configure_feed", "sve/catalog_extras.py:visible_items"],
     [T + "test_catalog_extras.py:test_feed_parsing_filters_and_embed_csp"], "All features > Social timeline", ""),
])
sec("Agency Workspace & Client Delivery", [
    ("Record lead consent, deduplicate submissions and explain qualification scores", W, ["sve/execution.py:capture_lead", "sve/execution.py:lead_score"],
     [T + "test_workspaces.py:test_lead_form_cannot_omit_consent_or_bypass_verification"], "Delivery > Leads", ""),
    ("Track CRM delivery and rejected lead handoffs", W, ["sve/execution.py:route_lead", "sve/execution.py:process_delivery"],
     [T + "test_workspaces.py:test_verified_lead_audit_and_crm_controls_queue_without_network"], "Delivery > Leads", ""),
    ("Manage account and report emails with delivery, bounce and suppression tracking", W, ["sve/execution.py:_deliver_email", "sve/execution.py:suppress_lead"],
     [T + "test_workspaces.py:test_lead_policy_capture_attribution_and_suppression_journey"], "Delivery", "Email sending disabled locally."),
    ("Assign owners and deadlines, and record completion evidence", W, ["sve/execution.py:create_task", "sve/execution.py:update_task"],
     [T + "test_workspaces.py:test_managed_task_journey_and_csrf"], "Delivery > Managed tasks", ""),
    ("Show onboarding progress and verified improvements", W, ["sve/web.py:portfolio", "sve/findings.py:resolution_observed"],
     [T + "test_workspaces.py:test_progress_renders_named_usage_and_preferences_without_json_serialization"], "Overview; Delivery > Progress", ""),
    ("Manage subscription entitlements, invoices, coupons and refunds", X,
     ["sve/catalog_extras.py:invoices", "sve/catalog_extras.py:request_refund", "sve/catalog_extras.py:decide_refund", "sve/execution_api.py:checkout"],
     [T + "test_catalog_extras.py:test_refund_gating_and_partner_attribution"], "All features > Billing",
     "Promotion codes at Stripe checkout; refund submission needs billing plus SVE_BILLING_REFUNDS_ENABLED (both off)."),
    ("Manage MFA, workspace access, audit history, retention and client data export", W,
     ["sve/auth.py:start_totp", "sve/audit.py:verify_chain", "sve/tenancy.py:export_tenant"],
     [T + "test_security.py:test_mfa_login_flow", T + "test_export.py:test_tenant_export_removes_nested_credentials_and_auth_hashes_without_mutating_records"],
     "Account; Settings; Activity", ""),
])
sec("Additional SEO & URL Tools", [
    ("Open Graph checker and search-snippet preview tools", W, ["sve/tools.py:page_analyzer", "sve/tools.py:search_previews"],
     [T + "test_tools.py:test_network_tools_use_guarded_fetcher"], "/tools", ""),
    ("Bulk URL opener, URL rewriting helper, URL parser and URL encoder/decoder", W,
     ["sve/tools.py:bulk_urls", "sve/tools.py:url_rewrite", "sve/tools.py:url_parser", "sve/tools.py:url_codec"],
     [T + "test_catalog_extras.py:test_new_tools_and_observation_plan"], "/tools", "Bulk opener added in this pass."),
    ("Site availability checker, ping, HTTP/2 and compression checks", W, ["sve/tools.py:availability", "sve/tools.py:tls_check", "sve/tools.py:http_check"],
     [T + "test_tools.py:test_network_tools_use_guarded_fetcher"], "/tools", ""),
    ("Internationalized domain conversion and user-agent parsing", W, ["sve/tools.py:idn_converter", "sve/tools.py:user_agent_parser"],
     [T + "test_tools.py:test_text_and_converters"], "/tools", ""),
    ("WordPress theme detector and page text extractor", W, ["sve/tools.py:wordpress_theme", "sve/tools.py:page_text"],
     [T + "test_tools.py:test_network_tools_use_guarded_fetcher"], "/tools", ""),
])
sec("Additional Text & Code Tools", [
    ("QR code generator and Base64 encoder/decoder", W, ["sve/tools.py:qr_code", "sve/tools.py:base64_tool"], [T + "test_tools.py:test_text_and_converters"], "/tools", ""),
    ("Binary, color and timestamp converters, UUID generation", W,
     ["sve/tools.py:binary_tool", "sve/tools.py:color_converter", "sve/tools.py:timestamp_converter", "sve/tools.py:uuid_generator"],
     [T + "test_tools.py:test_text_and_converters"], "/tools", ""),
    ("Duplicate-line removal, cleanup, replacement, comparison and reversal", W, ["sve/tools.py:text_tools", "sve/tools.py:text_compare"],
     [T + "test_tools.py:test_text_and_converters"], "/tools", ""),
    ("Text-to-hashtags and JSON-to-JSON-Schema generation", W, ["sve/tools.py:text_to_hashtags", "sve/tools.py:json_to_schema"],
     [T + "test_tools.py:test_generators"], "/tools", ""),
])
sec("Additional YouTube Research Tools", [
    ("Explore trending videos and search for channels", X, ["sve/tools.py:youtube_search"], [T + "test_tools.py:test_youtube_needs_operator_key"],
     "/tools", "SVE_YOUTUBE_API_KEY."),
    ("Look up YouTube channel IDs and generate embed code", X, ["sve/tools.py:youtube_channel", "sve/tools.py:youtube_embed", "sve/tools.py:youtube_id"],
     [T + "test_tools.py:test_generators", T + "test_tools.py:test_youtube_channel_lookup_and_offline_id"], "/tools",
     "Embed code and direct channel ID extraction work offline. Handle and username lookup require SVE_YOUTUBE_API_KEY."),
    ("Check video region restrictions", X, ["sve/tools.py:youtube_video"], [T + "test_tools.py:test_youtube_needs_operator_key"], "/tools", "SVE_YOUTUBE_API_KEY."),
])
sec("Additional Platform Options", [
    ("Responsive and installable web app with localization and right-to-left layouts", P,
     ["sve/catalog_extras.py:manifest", "sve/catalog_extras.py:service_worker", "sve/i18n.py:translate"],
     [T + "test_catalog_extras.py:test_shell_localisation_and_rtl", T + "test_catalog_extras.py:test_devices_page_is_the_only_script_page"],
     "Account menu > Language",
     "Installable, RTL-aware shell; only navigation and shell strings are translated (en, es, fr, ar). Page bodies stay in English."),
    ("Opt-in public directory and original marketing pages", W,
     ["sve/catalog_extras.py:save_directory", "sve/catalog_extras.py:directory", "sve/catalog_extras.py:pricing"],
     [T + "test_catalog_extras.py:test_directory_opt_in_and_pricing"], "/directory, /pricing; All features > Public directory", ""),
    ("File conversion, image optimization and OCR for user-owned files", W,
     ["sve/catalog_extras.py:convert_table", "sve/catalog_extras.py:optimize_image", "sve/catalog_extras.py:ocr_image"],
     [T + "test_catalog_extras.py:test_file_tools", T + "test_catalog_extras.py:test_ocr_returns_extracted_text_without_network",
      T + "test_catalog_extras.py:test_ocr_reports_awaiting_setup_without_tesseract"],
     "All features > Files", "OCR uses local Tesseract and installed language data. Set SVE_TESSERACT_PATH for a custom install."),
    ("Subscription administration and optional partner or affiliate management", W,
     ["sve/catalog_extras.py:set_partner_code", "sve/catalog_extras.py:partner_report", "sve/catalog_extras.py:attribute_referral"],
     [T + "test_catalog_extras.py:test_refund_gating_and_partner_attribution"], "All features > Billing", ""),
])

STATUSES = {"working": "Implemented and verified locally (fixtures or sandbox)",
            "partial": "Part of the bullet works; the note says exactly what is missing",
            "missing": "Not built",
            "awaiting_external": "Code verified with fixtures; live use needs the named credential or account"}


def build() -> dict:
    items = [{"section": name, "item": item, "status": st, "implementation": impl, "tests": tests, "where_in_app": ui, "note": note}
             for name, rows in S for item, st, impl, tests, ui, note in rows]
    return {"source": "artificia-aeo-seo-expanded-service-catalog.png", "statuses": STATUSES, "items": items}


LABEL = {"working": "Working", "partial": "Partial", "missing": "Missing", "awaiting_external": "Awaiting external"}


def markdown(doc: dict) -> str:
    c = Counter(i["status"] for i in doc["items"])
    out = ["# Service catalog coverage", "",
           "Generated from `docs/catalog-coverage.json` by `scripts/build_catalog_coverage.py`; `scripts/check_requirements.py` fails if any",
           "implementation symbol or test function below does not exist. Every bullet of",
           "`artificia-aeo-seo-expanded-service-catalog.png` is listed.", "",
           f"**{len(doc['items'])} bullets:** " + ", ".join(f"{LABEL[k]} {c.get(k, 0)}" for k in LABEL), "",
           "| Status | Meaning |", "|---|---|"] + [f"| {LABEL[k]} | {v} |" for k, v in doc["statuses"].items()]
    section = None
    for i in doc["items"]:
        if i["section"] != section:
            section = i["section"]
            out += ["", f"## {section}", "", "| Item | Status | Implementation | Test | In the app | Note |", "|---|---|---|---|---|---|"]
        cells = [i["item"], LABEL[i["status"]], "<br>".join(f"`{r}`" for r in i["implementation"]),
                 "<br>".join(f"`{r.split(':')[1]}`" for r in i["tests"]), i["where_in_app"], i["note"]]
        out.append("| " + " | ".join(x.replace("|", "/") for x in cells) + " |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/catalog-coverage.json")
    doc = build()
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out.with_name("service-catalog-coverage.md").write_text(markdown(doc), encoding="utf-8")
    print(len(doc["items"]), dict(Counter(i["status"] for i in doc["items"])))
