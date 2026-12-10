# Integrations and measurement

This module implements local connection management, metric collection contracts, an approved benchmark observation ledger and source-backed reporting. Live provider acceptance follows account setup; local tests use actual HTTP request/response contracts with mock transport and a real PostgreSQL database. No measurements are invented when a source is missing.

## Provider capabilities

| Provider | Implemented adapter | Authentication | Bounds and limitations |
| --- | --- | --- | --- |
| Google Search Console | Search Analytics query, pagination, date/page/query/country/device dimensions and filters | Read-only OAuth scope or provisioned access token | 25,000 rows/request; 100,000-row cap per run. Returns top rows and may omit anonymized queries. Final-data mode; scheduled requests end three days before today. |
| GA4 Data API | `properties.runReport`, pagination, session/key-event/revenue metrics, page/channel/country/language/device/event dimensions and filters | Analytics read-only OAuth scope or provisioned token | 100,000-row cap; property quotas, thresholding metadata and attribution limits are retained. Key events do not imply qualified leads. |
| Google Business Profile | Official Business Information location read and Performance daily time series; calls, directions, website clicks, impressions, messaging and bookings | OAuth `business.manage` (Google's required scope), read-only adapter | Approved project and location permissions required. No listing mutations, review/Q&A automation or unsupported fields are claimed. Call clicks are not completed calls or qualified leads. |
| PageSpeed Insights | URL/mobile-or-desktop Lighthouse performance, LCP and CLS observations | API key | One URL/device per job. Lab values are labeled separately from any field data. Absent values remain absent. |
| WordPress | Authenticated page/post edit-context snapshots | Application password over HTTPS | Credential user and declared scopes constrain access. Write policy, snapshots and rollback are handled by the execution module. |
| Signed webhook | Durable incoming event receipt, signature/timestamp checking and deduplication | Tenant API bearer token plus connection signing secret | 1 MB; five-minute timestamp window; event IDs cannot be reused with changed bodies. CRM outbound delivery is handled by the execution module. |

Current pricing, provider quotas and contractual terms depend on the connected account; the capability matrix does not assert unverified prices. API clients can inspect `/api/v1/t/{tenant_id}/capabilities`.

Official contracts reviewed for this implementation:

- [Search Analytics query](https://developers.google.com/webmaster-tools/v1/searchanalytics/query)
- [GA4 runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport)
- [PageSpeed runPagespeed](https://developers.google.com/speed/docs/insights/v5/reference/pagespeedapi/runpagespeed)
- [WordPress pages](https://developer.wordpress.org/rest-api/reference/pages/)
- [Google web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)
- [Business Profile location read](https://developers.google.com/my-business/reference/businessinformation/rest/v1/locations/get)
- [Business Profile daily performance](https://developers.google.com/my-business/reference/performance/rest/v1/locations/fetchMultiDailyMetricsTimeSeries)
- [Business Profile metric definitions](https://developers.google.com/my-business/reference/performance/rest/v1/DailyMetric)
- [Google API key handling](https://docs.cloud.google.com/docs/authentication/api-keys-best-practices) (PageSpeed uses the key header, keeping credentials out of request URLs)

## Browser workflows

Open `/t/{tenant_id}/measurements?site_id=...&area=connections|visibility|reports`. The normal workflows use named, CSRF-protected server-rendered forms; the JSON API is optional. Connection forms cover configuration, Google authorization, credential replacement/disconnect, backfill, recurring sync and failure/freshness history. Visibility forms cover benchmark brands/access review, exact queries, approval, answer capture, evidence review and comparable summaries. Report forms support immutable baselines, annotations, PDF/CSV/JSON downloads, recurring report artifacts, thresholded traffic checks and acknowledgement.

Metric drill-down filters by connection, exact page/query, country, language and period, with matching row counts and source timestamps. AI summaries filter by benchmark, platform, query, country, language and period. Main report downloads include the full selected period and explicitly remain separate from the filtered detail panel. Viewers can read; site managers write; reviewer-capable roles assess evidence and acknowledge alerts. Every write validates tenant/site ownership and CSRF.

## Credentials and OAuth

`connections.credentials_enc` is encrypted with Fernet. The plaintext envelope includes the tenant ID; copying ciphertext to another tenant fails. Set `SVE_CONNECTION_KEY` to a generated Fernet key in the deployment secret manager. If unset, the local implementation derives a separate encryption key from `SVE_SECRET_KEY`; changing that secret will make existing credentials unreadable. Back up and rotate encryption keys through an operator-controlled migration. Credentials are omitted from public connection responses and reporting artifacts.

Google OAuth additionally needs `SVE_GOOGLE_CLIENT_ID`, `SVE_GOOGLE_CLIENT_SECRET` and `SVE_GOOGLE_REDIRECT_URI`. The redirect URI must exactly match the registered Google client and point to `/oauth/google/callback` on the deployed application. The local API offers `/connections/{id}/oauth/start` and `/oauth/complete`: start creates a random expiring state and PKCE verifier bound to user, tenant and connection; complete consumes it once and exchanges the authorization code. The authenticated browser callback verifies tenant membership before reading its state row. Configure reverse-proxy/application access logging to redact OAuth callback query strings. Revoked or expired access is not silently treated as success. Access tokens are refreshed through the Google token endpoint when a refresh token exists. Disconnect clears local credentials immediately and attempts Google revocation; if provider revocation cannot be confirmed, the displayed message tells the user to revoke access in the Google account.

All adapter requests require public HTTPS port 443. DNS is validated once and pinned to the connection address with Host and TLS SNI retained. Host-specific connection pools prevent cross-host TLS reuse at a shared IP. Redirects never receive credentials. Decoded responses are capped at 10 MB. Read requests and explicitly safe report POST requests receive bounded retry/backoff; arbitrary writes do not auto-retry. A shared in-process per-host limiter allows two requests/second for GSC/GA4, one/second for GBP and other hosts, and five/second for OAuth; its request queue is bounded to 30 seconds. Provider 429/backoff and quota metadata remain visible. Multi-worker production capacity must divide these local budgets against the actual account/project quotas.

## Metric jobs and reports

`POST /connections/{id}/sync` accepts an explicit date range and idempotency key. It creates a durable sync record and queues `integration_sync`. The worker rechecks that the requesting user still has permission and that the connection has not been revoked. Every `metric_points` row contains the originating connection/run, provider source, exact dimensions, filters, reporting period, retrieval time, unit and limitations.

`POST /connections/{id}/schedule` enables GSC/GA4/GBP recurring sync with a 1-90 day cadence and 1-366 day lookback; interval zero disables it. A version token invalidates stale queued schedules when cadence changes. Backfills are bounded to 367 calendar days per requested window and to the provider row caps.

Read `/sites/{id}/metrics` to drill into page, query, country, language, metric and connection. Aggregates remain separated by connection, dimension set and filter definition. CTR is total clicks divided by impressions; position is impression-weighted. Overlapping date windows for identical dimensions are excluded from totals and disclosed, rather than double-counted.

For local attribution, GA4 requests can use `sessionSourceMedium`, `sessionSource`, `sessionMedium` and `sessionCampaignName` with configured key events. These fields can preserve configured UTM campaign attribution; the application does not install tags, call tracking or infer that SEO caused a lead. GBP call/direction/website action values remain separate from GA4 conversions. `GET /connections/{id}/business-profile` returns the authorized location snapshot with source and retrieval time for entity auditing; unsupported Q&A automation and absent location fields remain manual tasks.

`POST /baselines` stores an immutable report snapshot. `/baselines/{id}/compare` displays matching-series changes and identifies unequal period lengths. `/annotations` records deployments, campaigns, seasonality and measurement changes with evidence. Comparisons are descriptive and do not claim causation.

`GET /sites/{id}/reports?start=...&end=...&format=json|csv|pdf` exports a branded report. `POST /report-schedules` queues recurring reports; generated artifacts remain in the tenant workspace and are not emailed automatically. The PDF is a compact paginated text report; the JSON contains the full metric dictionary, provenance and observation details. CSV neutralizes spreadsheet formula prefixes.

Alert checks flag expiring connections, provider failures, failed/partial/regressed crawls and thresholded traffic decreases against an equal-length baseline. Alerts are deduplicated and can be acknowledged. Report generation also runs alert checks. Notification transport and external routing must be configured separately.

## AEO/GEO observations

Create a benchmark with one client brand, named competitor brands, domain/alias definitions and explicitly authorized observation interfaces. Each interface records terms URL, authorization basis, platform/method, retention and limitations. Queries include exact text, intent, language, country, region, audience, product, funnel stage and weight. A permitted reviewer approves query representativeness and access. Approved query sets are immutable; changes require a new benchmark. `schedule_days` records the intended observation cadence; it does not claim to automatically query a consumer answer interface.

`POST /benchmarks/{id}/observations` is the ingestion adapter for authorized manual exports or an independently configured observation pipeline. It requires exact approved query text, matching locale, timestamp, product/model version, method, context, evidence reference and successful/failed/blocked state. Failed collection stays visible and does not become a zero-success answer. A generic model API response must be labeled as that API; it cannot be labeled as a consumer ChatGPT/Google/Perplexity observation without evidence from that interface. No consumer-interface scraper or CAPTCHA/access-control bypass is implemented.

Extraction distinguishes textual mentions, linked citations and plain source references. Domain suffix matching excludes lookalike domains; a brand only appearing in a URL is not a textual mention. Recommendation, sentiment and factual accuracy are not inferred from a mention. The review endpoint records human accuracy judgment and factual source references. Citation verification uses the public-only crawler and stores status, redirected URL, domain and time. Reachable pages also retain a bounded title/excerpt/hash and disclosed query-term-overlap signal; it is not presented as proof of relevance. Reviewers can record relevant/irrelevant/uncertain judgments and rationale for each actual cited URL.

Summaries stratify by platform, interface, model version and locale. Each brand is compared using the same successful observations. Rates show successful-answer denominators; coverage shows failed observations and missing benchmark queries. Share denominators are qualifying brand-answer pairs across the explicit competitor set. Weighted mention rates disclose query weighting. Repeated query samples report answer-hash volatility without treating stochastic samples as independent population trials. Raw answer text and retained mention excerpts expire together under `measurement_maintenance`.

Each newly accepted successful observation records one `tracked_queries` usage unit with source `authorized_evidence_import` and a stable observation ID. This means recorded tracked observations, not purchased/live SERP requests or a provider invoice. Failed/blocked collection remains coverage; replayed imports do not add usage.

## Webhook protocol

POST to `/api/v1/t/{tenant_id}/connections/{id}/webhook` with tenant bearer authorization, `X-SVE-Timestamp` (Unix seconds) and `X-SVE-Signature` equal to hex HMAC-SHA256 of `timestamp + '.' + raw_body` using the encrypted connection signing secret. JSON requires a string `id` and `type`. Identical event replay returns the existing receipt; changed-content replay is rejected. This endpoint records accepted source events. It does not send messages or infer permission to perform downstream actions.

## Local validation and remaining acceptance

`tests/test_integrations.py` covers encryption/tenant binding, permission/expiry gates, IP pinning, redirect blocking, bounded retries/throttles, official request/response contracts, GBP source values and GA4 attribution fields, missing data, mention/citation distinction and relevance signals, rate denominators, weighted metrics, overlapping windows, webhook integrity, PDF parseability, PostgreSQL idempotency, tenant isolation, immutable benchmark/provenance rules and OAuth replay protection. TestClient journeys exercise connection-to-report and benchmark-to-reviewed-observation workflows, filtered views, export content, HTML escaping, CSRF and cross-tenant failures.

Live acceptance still requires registered OAuth applications, permitted accounts and scopes, actual provider reconciliation, reviewed answer-interface methods, a domain-lead-approved representative query set and human-labeled extraction/accuracy samples. Provider pricing, terms and account quotas need owner review. These are explicitly external acceptance tasks; local mock success does not constitute live approval.
