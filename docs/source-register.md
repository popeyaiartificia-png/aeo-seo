# Source and access register

Engineering references checked on 2026-11-02. This is a technical-source inventory, not vendor authorization, a legal opinion or a pricing commitment. Before activation record account-specific limits, licence, retention, region, owner and permitted-use approval. Current API responses and source timestamps remain attached to stored observations.

| Source | Used for | Access / limitations |
|---|---|---|
| [Search Console query contract](https://developers.google.com/webmaster-tools/v1/searchanalytics/query) | Query/page/country/device traffic evidence | Authorized property and read-only scope; query results are bounded, not all possible data |
| [GA4 Data API](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport) | Configured analytics dimensions/metrics | Account access, provider quotas and thresholding apply |
| [PageSpeed v5](https://developers.google.com/speed/docs/insights/v5/reference/pagespeedapi/runpagespeed) | Source-labeled lab/field observations | Missing field data is unavailable; device/window retained |
| [Business information](https://developers.google.com/my-business/reference/businessinformation/rest/v1/locations/get) and [performance](https://developers.google.com/my-business/reference/performance/rest/v1/locations/fetchMultiDailyMetricsTimeSeries) | Permitted business location/performance reads | API access and customer permissions; no unsupported Q&A or profile-write claim |
| [Google OAuth web flow](https://developers.google.com/identity/protocols/oauth2/web-server) | Authorization, state and refresh | Register exact redirect; protect encryption key; revoke upstream separately |
| [WordPress REST pages](https://developer.wordpress.org/rest-api/reference/pages/) | Scoped page/post read/edit contract | Least-privilege account and tested installation; plugin behavior may strip schema |
| [Search spam policies](https://developers.google.com/search/docs/essentials/spam-policies) | Editorial and publication exclusions | Domain owner rechecks current policies before a campaign |
| [HTML Microdata](https://html.spec.whatwg.org/multipage/microdata.html) and [RDFa Lite](https://www.w3.org/TR/rdfa-lite/) | Inline property evidence extraction | Explicit scoped properties; no remote vocabularies or complete RDF inference |
| [Image guidance](https://developers.google.com/search/docs/appearance/google-images) | Alt/format/name review guidance | Transfer-size thresholds are internal heuristics, not ranking laws |
| [uv Docker integration](https://docs.astral.sh/uv/guides/integration/docker/) | Reproducible locked packaging | Image deployment still needs staging verification |
| [WCAG contrast minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) and [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) | Browser checks for authored text, placeholders, control borders and focus outlines | Measured fixture states only; native controls, screen readers and real device behavior need manual acceptance |

Provider-specific sources and model/prompt limitations are also recorded in `integrations.md`, `intelligence.md` and the versioned rule catalogue. Reference competitor products in the roadmap are feature-discovery references only; this build does not assert their current capabilities, APIs, pricing or comparative performance.

For each enabled source, complete: provider/product surface; exact API/version; contract/terms URL and reviewed date; business purpose; data categories; scopes; lawful authorization; account quotas/cost; pagination/sample limit; freshness/retention; allowed regions; owner; change-monitoring date; failure/revocation path. Unreviewed consumer answer interfaces remain disabled; manually imported evidence must state its permitted collection method.
