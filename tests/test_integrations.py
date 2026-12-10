"""Provider contracts, provenance, sampling denominators and tenant isolation."""

import hmac
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select

from sve import integrations as svc
from sve import tenancy
from sve.auth import utcnow
from sve.errors import AppError
from sve.integrations_models import Connection, MetricPoint, SyncRun, VisibilityObservation


def connection(provider="gsc", **changes):
    tenant_id = uuid.uuid4()
    creds = {"access_token": "test-access", "refresh_token": "test-refresh", "api_key": "test-key"}
    c = Connection(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        site_id=uuid.uuid4(),
        provider=provider,
        config={"property": "sc-domain:example.com", "property_id": "123"},
        credentials_enc=svc.encrypt_credentials(tenant_id, creds),
        status="connected",
        revoked_at=None,
        expires_at=utcnow() + timedelta(hours=1),
        retry_after=None,
        granted_scopes=[svc.GOOGLE_SCOPES.get(provider, "")],
    )
    for key, value in changes.items():
        setattr(c, key, value)
    return c


def http(handler, **kw):
    return svc.AdapterHTTP(
        transport=httpx.MockTransport(handler),
        resolver=lambda *_: ["93.184.216.34"],
        sleep=lambda _: None,
        throttle=svc.ProviderThrottle(),
        **kw,
    )


def test_secret_encryption_is_tenant_bound():
    c = connection()
    assert "test-access" not in c.credentials_enc
    assert svc.connection_secrets(c)["access_token"] == "test-access"
    c.tenant_id = uuid.uuid4()
    with pytest.raises(AppError, match="tenant mismatch"):
        svc.connection_secrets(c)


def test_connection_gates_disconnected_expired_and_scopes():
    c = connection()
    svc.require_connection(c, [svc.GOOGLE_SCOPES["gsc"]])
    with pytest.raises(AppError, match="scopes"):
        svc.require_connection(c, ["write"])
    c.expires_at = utcnow() - timedelta(seconds=1)
    with pytest.raises(AppError, match="expired"):
        svc.require_connection(c)
    c.revoked_at = utcnow()
    with pytest.raises(AppError, match="disconnected"):
        svc.require_connection(c)


def test_provider_http_pins_address_and_sni():
    seen = []
    with http(lambda req: seen.append(req) or httpx.Response(200, json={"ok": True})) as adapter:
        assert adapter.request("POST", "https://api.example.com/report", json={"x": 1}, headers={"Authorization": "Bearer test"}).json()[
            "ok"
        ]
    assert seen[0].url.host == "93.184.216.34"
    assert seen[0].headers["host"] == "api.example.com"
    assert seen[0].extensions["sni_hostname"] == "api.example.com"


def test_provider_http_rejects_private_and_redirect_targets():
    seen = []
    with svc.AdapterHTTP(transport=httpx.MockTransport(lambda r: seen.append(r)), resolver=lambda *_: ["127.0.0.1"]) as adapter:
        with pytest.raises(svc.ProviderFailure, match="non-public"):
            adapter.request("GET", "https://private.example/")
    assert not seen
    with http(lambda _: httpx.Response(302, headers={"location": "https://other.example/"})) as adapter:
        with pytest.raises(svc.ProviderFailure, match="redirects"):
            adapter.request("GET", "https://example.com/")


def test_rate_limits_are_bounded_and_mutations_never_auto_retry():
    seen = []
    with http(lambda req: seen.append(req) or httpx.Response(429, headers={"retry-after": "2"})) as adapter:
        with pytest.raises(svc.ProviderFailure) as error:
            adapter.request("GET", "https://api.example.com/")
        assert len(seen) == 3 and error.value.state == "rate_limited" and error.value.retry_after_s == 2
        with pytest.raises(svc.ProviderFailure):
            adapter.request("POST", "https://api.example.com/", json={"write": True})
        assert len(seen) == 4


def test_provider_throttle_reserves_separate_host_budgets_with_bounded_wait():
    throttle = svc.ProviderThrottle(clock=lambda: 100)
    assert throttle.reserve("analyticsdata.googleapis.com") == 0
    assert throttle.reserve("analyticsdata.googleapis.com") == 0.5
    assert throttle.reserve("businessprofileperformance.googleapis.com") == 0
    assert throttle.reserve("businessprofileperformance.googleapis.com") == 1
    for _ in range(29):
        throttle.reserve("businessprofileperformance.googleapis.com")
    with pytest.raises(svc.ProviderFailure, match="budget is busy"):
        throttle.reserve("businessprofileperformance.googleapis.com")


def test_citation_page_evidence_discloses_lexical_signal_without_claiming_accuracy():
    from sve.net import Response

    result = svc.citation_page_evidence(
        Response(
            url="https://acme.example/tiles",
            status=200,
            body=b"<html><title>Tile buying guide</title><body><main>Tiles need testing for slip resistance.</main><script>secret</script></body></html>",
        ),
        "Best tiles for slip resistance?",
    )
    assert result["title"] == "Tile buying guide" and result["matched_terms"] == ["resistance", "slip", "tiles"]
    assert result["overlap"] == 1 and "secret" not in result["excerpt"]
    assert "not proof" in result["limitation"]


def test_gsc_adapter_request_and_source_dimensions():
    requests = []

    def handler(req):
        requests.append(req)
        return httpx.Response(
            200,
            json={
                "rows": [{"keys": ["2026-10-01", "/service"], "clicks": 3, "impressions": 10, "ctr": 0.3, "position": 4}],
                "responseAggregationType": "byPage",
            },
        )

    with http(handler) as adapter:
        points, metadata = svc.fetch_metrics(
            connection(), {"start_date": "2026-10-01", "end_date": "2026-10-01", "dimensions": ["date", "page"]}, adapter
        )
    assert len(points) == 4 and points[0]["dimensions"] == {"date": "2026-10-01", "page": "/service"}
    assert points[0]["start"] == date(2026, 10, 1) and metadata["complete"]
    assert json.loads(requests[0].content)["dataState"] == "final"
    assert "sc-domain%3Aexample.com" in str(requests[0].url)


def test_ga4_contract_keeps_quota_and_thresholding_metadata():
    requests = []

    def handler(req):
        requests.append(req)
        return httpx.Response(
            200,
            json={
                "rowCount": 1,
                "rows": [{"dimensionValues": [{"value": "20261001"}], "metricValues": [{"value": "25"}, {"value": "3"}]}],
                "propertyQuota": {"tokensPerDay": {"remaining": 20}},
                "metadata": {"subjectToThresholding": True},
            },
        )

    with http(handler) as adapter:
        points, meta = svc.fetch_metrics(
            connection("ga4"),
            {"start_date": "2026-10-01", "end_date": "2026-10-01", "dimensions": ["date"], "metrics": ["sessions", "keyEvents"]},
            adapter,
        )
    assert [p["value"] for p in points] == [25, 3]
    assert meta["reporting_metadata"]["subjectToThresholding"]
    assert json.loads(requests[0].content)["returnPropertyQuota"]


def test_missing_pagespeed_data_is_not_invented():
    with http(lambda _: httpx.Response(200, json={"lighthouseResult": {"categories": {"performance": {"score": None}}}})) as adapter:
        points, meta = svc.fetch_metrics(
            connection("pagespeed"), {"start_date": "2026-10-01", "end_date": "2026-10-01", "url": "https://example.com/"}, adapter
        )
    assert points == [] and meta["field_data"] is None


BRANDS = [
    {"name": "Acme", "aliases": ["Acme Tiles"], "domains": ["acme.example"], "client": True},
    {"name": "Other", "aliases": [], "domains": ["other.example"], "client": False},
]


def test_mentions_citations_references_and_recommendations_are_distinct():
    result = svc.extract_answer("Acme has a guide. [Read](https://acme.example/guide). Other: https://other.example/ref", BRANDS)
    acme, other = result["brands"]
    assert acme["mentioned"] and acme["citation_urls"] == ["https://acme.example/guide"]
    assert other["mentioned"] and not other["citation_urls"] and other["source_urls"]
    assert acme["recommendation"] == "not_assessed"
    bad = svc.extract_answer("Acmefoo [fake](https://acme.example.evil.com/)", BRANDS)
    assert not bad["brands"][0]["mentioned"] and not bad["brands"][0]["source_urls"]


def test_answer_metadata_links_are_qualified_explicitly():
    result = svc.extract_answer("A sourced answer", BRANDS, [{"url": "https://acme.example/x", "kind": "linked_citation"}])
    assert not result["brands"][0]["mentioned"] and result["brands"][0]["citation_urls"]
    with pytest.raises(AppError, match="kind"):
        svc.extract_answer("x", BRANDS, [{"url": "https://acme.example/", "kind": "guaranteed_recommendation"}])


def test_visibility_denominators_and_repeatability_use_successful_answers():
    qid = uuid.uuid4()
    query = SimpleNamespace(id=qid, country="IN", language="en", region="", weight=1, query="best tile retailer", funnel_stage="decision")

    def obs(state, answer, hour):
        return SimpleNamespace(
            query_id=qid,
            platform="API",
            method="manual_export",
            model_version="model-v1",
            context={"country": "IN", "language": "en", "region": ""},
            state=state,
            extraction=svc.extract_answer(answer, BRANDS),
            observed_at=datetime(2026, 10, 1, hour, tzinfo=UTC),
        )

    report = svc.summarize_observations([obs("succeeded", "Acme", 1), obs("succeeded", "Other", 2), obs("failed", "", 3)], [query], BRANDS)
    group = report["groups"][0]
    assert group["successful"] == 2 and group["failed_or_blocked"] == 1
    assert group["brands"]["Acme"]["mention_rate"] == 0.5
    assert group["brands"]["Acme"]["mention_share"] == 0.5
    assert group["brands"]["Acme"]["citation_share"] is None
    assert group["query_coverage"] == {"observed": 1, "expected": 1}
    assert group["repeatability"][0]["changed_between_first_and_last"]
    assert group["repeatability"][0]["brand_mentions_removed"] == ["Acme"]
    assert group["repeatability"][0]["brand_mentions_added"] == ["Other"]


def point(metric, value, dimensions, start=date(2026, 10, 1), end=date(2026, 10, 1), **extra):
    return SimpleNamespace(
        connection_id="connection",
        metric=metric,
        value=value,
        dimensions=dimensions,
        period_start=start,
        period_end=end,
        filters=extra.get("filters", {}),
        retrieved_at=utcnow(),
        source="official API",
    )


def test_ctr_and_position_are_weighted_not_means():
    rows = [
        point("gsc.clicks", 10, {"page": "/a"}),
        point("gsc.impressions", 100, {"page": "/a"}),
        point("gsc.position", 1, {"page": "/a"}),
        point("gsc.clicks", 10, {"page": "/b"}),
        point("gsc.impressions", 10, {"page": "/b"}),
        point("gsc.position", 11, {"page": "/b"}),
    ]
    totals = svc.aggregate_metrics(rows)[0]["totals"]
    assert totals["gsc.ctr"] == pytest.approx(20 / 110)
    assert totals["gsc.position"] == pytest.approx(210 / 110)


def test_incompatible_filters_and_overlapping_windows_are_not_summed():
    rows = [
        point("gsc.clicks", 2, {"page": "/a"}),
        point("gsc.clicks", 4, {"page": "/a"}, end=date(2026, 10, 2)),
        point("gsc.clicks", 8, {"page": "/a"}, filters={"country": "IN"}),
    ]
    summaries = svc.aggregate_metrics(rows)
    assert len(summaries) == 2
    assert summaries[0]["not_aggregated_overlapping_windows"] == ["gsc.clicks"]
    assert "gsc.clicks" not in summaries[0]["totals"]
    assert summaries[1]["totals"]["gsc.clicks"] == 8


def test_webhook_signature_timestamp_and_body_integrity():
    body, stamp = b'{"id":"1","type":"test"}', "100000"
    sig = hmac.new(b"secret", stamp.encode() + b"." + body, "sha256").hexdigest()
    assert svc.verify_webhook_signature("secret", body, stamp, sig, now=100001)
    assert not svc.verify_webhook_signature("secret", body + b" ", stamp, sig, now=100001)
    assert not svc.verify_webhook_signature("secret", body, stamp, sig, now=100301)


def test_pdf_report_is_parseable_and_contains_missing_data_disclosure():
    report = {
        "brand": "Acme",
        "site": {"domain": "acme.example"},
        "period": {"start": "2026-10-01", "end": "2026-10-31"},
        "claims": "No guaranteed outcomes.",
        "metrics": [],
        "technical": None,
        "next_actions": [],
        "attribution": "Association is not causation.",
    }
    pdf = svc.report_pdf(report)
    assert pdf.startswith(b"%PDF-1.4") and pdf.endswith(b"%%EOF")
    try:
        import pymupdf
    except ImportError:
        return
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert len(doc) == 1 and "External measurements unavailable" in doc[0].get_text()


def setup_site(db, make_user, email="integration@example.com"):
    user, tenant = make_user(email=email)
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    return ctx, site


def test_db_sync_is_idempotent_source_backed_and_credentials_never_exported(db, make_user):
    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(
        db, ctx, site.id, "gsc", "Search", {"property": "sc-domain:example.com"}, {"access_token": "test"}, [svc.GOOGLE_SCOPES["gsc"]]
    )
    req = {"start_date": "2026-10-01", "end_date": "2026-10-01", "dimensions": ["date"]}
    run = svc.queue_sync(db, ctx, c, req, "once")
    assert svc.queue_sync(db, ctx, c, req, "once").id == run.id
    with pytest.raises(AppError, match="different request"):
        svc.queue_sync(db, ctx, c, {**req, "end_date": "2026-10-02"}, "once")
    result = {"rows": [{"keys": ["2026-10-01"], "clicks": 3, "impressions": 10, "ctr": 0.3, "position": 4}]}
    with http(lambda _: httpx.Response(200, json=result)) as adapter:
        assert svc.execute_sync(db, run, c, adapter) == "succeeded"
        assert svc.execute_sync(db, run, c, adapter) == "succeeded"
    assert db.scalar(select(func.count()).select_from(MetricPoint)) == 4
    assert "credentials_enc" not in svc.public_connection(c)
    assert "test" not in json.dumps(svc.public_connection(c), default=str)
    report = svc.build_report(db, ctx, site.id, date(2026, 10, 1), date(2026, 10, 31))
    assert report["metrics"][0]["totals"]["gsc.clicks"] == 3
    assert report["metrics"][0]["source"] == [svc.CAPABILITIES["gsc"]["docs"]]


def test_db_cross_tenant_connection_access_and_site_scope(db, make_user):
    ca, sa = setup_site(db, make_user, "a@integrations.example")
    conn = svc.create_connection(db, ca, sa.id, "ga4", "Analytics", {"property_id": "123"}, {"access_token": "test"}, [])
    cb, sb = setup_site(db, make_user, "b@integrations.example")
    with pytest.raises(AppError, match="not found"):
        svc.get_connection(db, cb, conn.id)
    with pytest.raises(AppError, match="Not found"):
        svc.metric_rows(db, cb, sa.id, date(2026, 10, 1), date(2026, 10, 31))
    assert svc.build_report(db, cb, sb.id, date(2026, 10, 1), date(2026, 10, 31))["metrics"] == []


def test_db_benchmark_approval_import_and_provenance(db, make_user):
    ctx, site = setup_site(db, make_user)
    bench = svc.create_benchmark(
        db,
        ctx,
        site.id,
        "Questions",
        BRANDS,
        [
            {
                "platform": "ExampleAPI",
                "method": "authorized_export",
                "terms_url": "https://example.com/terms",
                "authorization_basis": "User-provided permitted export",
                "retention_days": 30,
            }
        ],
    )
    q = svc.add_query(db, ctx, bench.id, {"query": "Best tiles?", "intent": "comparison", "country": "IN", "language": "en"})
    data = {
        "query_id": q.id,
        "external_id": "1",
        "exact_query": q.query,
        "platform": "ExampleAPI",
        "method": "authorized_export",
        "model_version": "v1",
        "run_label": "baseline",
        "state": "succeeded",
        "context": {"country": "IN", "language": "en", "region": ""},
        "evidence_url": "https://example.com/export/1",
        "answer": "Acme [source](https://acme.example/)",
        "observed_at": utcnow(),
    }
    with pytest.raises(AppError, match="Approve"):
        svc.import_observation(db, ctx, bench.id, data)
    svc.approve_benchmark(db, ctx, bench.id, "Reviewed query relevance and permitted collection method")
    with pytest.raises(AppError, match="immutable"):
        svc.add_query(db, ctx, bench.id, {"query": "New?"})
    with pytest.raises(AppError, match="exactly"):
        svc.import_observation(db, ctx, bench.id, {**data, "exact_query": "Changed prompt"})
    obs = svc.import_observation(db, ctx, bench.id, data)
    assert svc.import_observation(db, ctx, bench.id, data).id == obs.id
    assert db.scalar(select(func.count()).select_from(VisibilityObservation)) == 1
    summary = svc.visibility_summary(db, ctx, bench.id)
    assert summary["groups"][0]["brands"]["Acme"]["citation_rate"] == 1


def test_db_oauth_state_is_single_use_bound_to_user(db, make_user, monkeypatch):
    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "ga4", "Google", {"property_id": "123"}, {}, [])
    for key, value in {
        "SVE_GOOGLE_CLIENT_ID": "client",
        "SVE_GOOGLE_CLIENT_SECRET": "secret",
        "SVE_GOOGLE_REDIRECT_URI": "https://app.example/oauth",
    }.items():
        monkeypatch.setenv(key, value)
    from urllib.parse import parse_qs, urlsplit

    start = svc.oauth_start(db, ctx, c)
    params = parse_qs(urlsplit(start["authorization_url"]).query)
    assert params["code_challenge_method"] == ["S256"]
    with http(
        lambda _: httpx.Response(
            200, json={"access_token": "new", "refresh_token": "refresh", "expires_in": 3600, "scope": svc.GOOGLE_SCOPES["ga4"]}
        )
    ) as adapter:
        svc.oauth_complete(db, ctx, c, params["state"][0], "code", adapter)
        with pytest.raises(AppError, match="already used"):
            svc.oauth_complete(db, ctx, c, params["state"][0], "code", adapter)
    assert svc.connection_secrets(c)["access_token"] == "new"


def test_db_missing_credentials_record_failed_sync_without_metrics(db, make_user):
    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "gsc", "Not connected", {"property": "sc-domain:example.com"}, {}, [])
    run = SyncRun(
        tenant_id=ctx.tenant.id,
        connection_id=c.id,
        requested_by=ctx.user.id,
        idempotency_key="failed",
        request={"start_date": "2026-10-01", "end_date": "2026-10-01"},
    )
    db.add(run)
    db.commit()
    with http(lambda _: pytest.fail("Network must not be called without credentials")) as adapter:
        assert svc.execute_sync(db, run, c, adapter) == "failed"
    assert db.scalar(select(func.count()).select_from(MetricPoint)) == 0
    assert run.error and c.last_success_at is None


def test_gbp_adapter_uses_daily_metrics_and_preserves_missing_values():
    seen = []
    c = connection("gbp", config={"location_id": "123"})
    payload = {
        "multiDailyMetricTimeSeries": [
            {
                "dailyMetricTimeSeries": [
                    {
                        "dailyMetric": "CALL_CLICKS",
                        "timeSeries": {
                            "datedValues": [
                                {"date": {"year": 2026, "month": 10, "day": 1}, "value": "4"},
                                {"date": {"year": 2026, "month": 10, "day": 2}},
                            ]
                        },
                    }
                ]
            }
        ]
    }
    with http(lambda req: seen.append(req) or httpx.Response(200, json=payload)) as adapter:
        points, metadata = svc.fetch_metrics(c, {"start_date": "2026-10-01", "end_date": "2026-10-02"}, adapter)
    assert len(points) == 1 and points[0]["metric"] == "gbp.CALL_CLICKS" and points[0]["value"] == 4
    assert seen[0].headers["host"] == "businessprofileperformance.googleapis.com"
    assert seen[0].url.params.get_list("dailyMetrics") == ["CALL_CLICKS", "WEBSITE_CLICKS", "BUSINESS_DIRECTION_REQUESTS"]
    assert seen[0].url.params["dailyRange.start_date.year"] == "2026"
    assert "not completed calls" in metadata["limitations"][0]


def test_pagespeed_api_key_is_in_header_not_url_or_http_logs(caplog):
    caplog.set_level("INFO", logger="httpx")
    seen = []
    with http(lambda req: seen.append(req) or httpx.Response(200, json={})) as adapter:
        svc.fetch_metrics(
            connection("pagespeed"), {"start_date": "2026-10-01", "end_date": "2026-10-01", "url": "https://example.com/"}, adapter
        )
    assert seen[0].headers["x-goog-api-key"] == "test-key"
    assert "key" not in seen[0].url.params and "test-key" not in caplog.text


def test_gbp_profile_snapshot_is_read_only_and_source_backed():
    seen = []
    with http(lambda req: seen.append(req) or httpx.Response(200, json={"name": "locations/123", "title": "Acme"})) as adapter:
        snap = svc.business_profile_snapshot(connection("gbp", config={"location_id": "123"}), adapter)
    assert seen[0].method == "GET" and "storefrontAddress" in seen[0].url.params["readMask"]
    assert snap["profile"]["title"] == "Acme" and snap["retrieved_at"] and "locations/get" in snap["source"]


def test_ga4_attribution_dimensions_are_explicit():
    seen = []
    with http(lambda req: seen.append(req) or httpx.Response(200, json={"rows": [], "rowCount": 0})) as adapter:
        rows, _ = svc.fetch_metrics(
            connection("ga4"),
            {
                "start_date": "2026-10-01",
                "end_date": "2026-10-01",
                "dimensions": ["date", "sessionSourceMedium", "sessionCampaignName"],
                "metrics": ["keyEvents"],
            },
            adapter,
        )
    assert not rows
    assert json.loads(seen[0].content)["dimensions"][-1] == {"name": "sessionCampaignName"}


def test_ga4_attribution_settings_flow_into_reports(client, login, db, make_user):
    from sve.catalog_extras import ga4_attribution

    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "ga4", "Analytics", {"property_id": "123"},
                              {"access_token": "fixture-token"}, [svc.GOOGLE_SCOPES["ga4"]])
    window = {"start_date": "2026-10-01", "end_date": "2026-10-01"}
    run = svc.queue_sync(db, ctx, c, {**window, "dimensions": ["date", "sourceMedium"],
                                    "metrics": ["keyEvents", "totalRevenue"]}, "ga4-report-test")

    def google(req):
        assert req.headers["authorization"] == "Bearer fixture-token"
        if req.method == "GET":
            assert req.url.path == "/v1alpha/properties/123/attributionSettings"
            return httpx.Response(200, json={
                "reportingAttributionModel": "PAID_AND_ORGANIC_CHANNELS_DATA_DRIVEN",
                "acquisitionConversionEventLookbackWindow": "ACQUISITION_CONVERSION_EVENT_LOOKBACK_WINDOW_30_DAYS",
                "otherConversionEventLookbackWindow": "OTHER_CONVERSION_EVENT_LOOKBACK_WINDOW_90_DAYS",
            })
        assert json.loads(req.content)["dimensions"] == [{"name": "date"}, {"name": "sourceMedium"}]
        return httpx.Response(200, json={"rowCount": 1, "rows": [{
            "dimensionValues": [{"value": "20261001"}, {"value": "google / organic"}],
            "metricValues": [{"value": "4"}, {"value": "59.50"}],
        }]})

    with http(google) as adapter:
        assert svc.execute_sync(db, run, c, adapter) == "succeeded"
        saved = ga4_attribution(db, ctx, site, c.id, adapter)["attribution"]
    day = date(2026, 10, 1)
    report = svc.build_report(db, ctx, site.id, day, day)
    group = report["metrics"][0]
    assert group["totals"] == {"ga4.keyEvents": 4, "ga4.totalRevenue": 59.50}
    assert group["ga4_attribution"] == saved
    assert "Acquisition lookback: 30 days" in svc.report_csv(report)
    assert b"Other key events: 90 days" in svc.report_pdf(report)
    login("integration@example.com")
    screen = client.get(f"/t/{ctx.tenant.id}/measurements",
                        params={"site_id": str(site.id), "area": "reports", "start": day, "end": day})
    assert screen.status_code == 200 and "Other key events: 90 days" in screen.text
    assert "fixture-token" not in screen.text


def test_db_measurement_ui_connection_reporting_journey(client, login, db, make_user):
    from conftest import csrf_of

    from sve.integrations_models import BaselineSnapshot, MeasurementAnnotation, ReportSchedule

    ctx, site = setup_site(db, make_user)
    csrf = login("integration@example.com")
    base = f"/t/{ctx.tenant.id}/measurements"
    common = {"site_id": str(site.id), "csrf": csrf, "area": "connections"}
    page = client.get(base, params={"site_id": str(site.id)})
    assert page.status_code == 200 and "No sources have been connected" in page.text
    result = client.post(
        base + "/connection-create",
        data={
            **common,
            "provider": "gsc",
            "name": "Search data",
            "property": "sc-domain:example.com",
            "access_token": "private-source-token",
        },
    )
    assert result.status_code == 200 and "Search data" in result.text
    assert "private-source-token" not in result.text and "credentials_enc" not in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    c = db.scalar(select(Connection))
    assert c and svc.connection_secrets(c)["access_token"] == "private-source-token"
    result = client.post(
        base + "/sync",
        data={
            **common,
            "connection_id": str(c.id),
            "idempotency_key": "ui-sync",
            "start_date": "2026-10-01",
            "end_date": "2026-10-01",
            "dimensions": "date",
        },
    )
    assert result.status_code == 200 and "queued" in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    run = db.scalar(select(SyncRun).where(SyncRun.connection_id == c.id))
    with http(
        lambda _: httpx.Response(200, json={"rows": [{"keys": ["2026-10-01"], "clicks": 5, "impressions": 20, "ctr": 0.25, "position": 2}]})
    ) as adapter:
        assert svc.execute_sync(db, run, c, adapter) == "succeeded"
    reports = {**common, "area": "reports"}
    result = client.post(
        base + "/baseline", data={**reports, "name": "Before campaign", "start_date": "2026-10-01", "end_date": "2026-10-01"}
    )
    assert result.status_code == 200
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    baseline = db.scalar(select(BaselineSnapshot))
    assert baseline.payload["metrics"][0]["totals"]["gsc.clicks"] == 5
    result = client.post(
        base + "/annotation",
        data={
            **reports,
            "kind": "campaign",
            "occurred_at": "2026-10-01T12:30",
            "description": "Autumn campaign launched",
            "evidence_url": "https://example.com/campaign",
        },
    )
    assert result.status_code == 200
    result = client.post(base + "/report-schedule", data={**reports, "name": "Weekly review", "interval_days": "7", "window_days": "28"})
    assert result.status_code == 200 and "Weekly review" in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    assert db.scalar(select(MeasurementAnnotation)).occurred_at.tzinfo is not None
    assert db.scalar(select(ReportSchedule)).interval_days == 7
    page = client.get(
        base,
        params={"site_id": str(site.id), "area": "reports", "start": "2026-10-01", "end": "2026-10-01", "baseline_id": str(baseline.id)},
    )
    assert page.status_code == 200 and "Baseline comparison: Before campaign" in page.text and "Autumn campaign launched" in page.text
    for format, marker in (("pdf", b"%PDF"), ("csv", b"gsc.clicks"), ("json", b'"gsc.clicks": 5')):
        result = client.get(
            base + "/export", params={"site_id": str(site.id), "start": "2026-10-01", "end": "2026-10-01", "format": format}
        )
        assert result.status_code == 200 and marker in result.content
    assert csrf_of(page.text) == csrf
    assert client.get(base, params={"site_id": str(site.id), "area": "reports", "baseline_id": ""}).status_code == 200


def test_db_measurement_ui_benchmark_capture_review_journey(client, login, db, make_user):
    from sve.integrations_models import Benchmark, BenchmarkQuery

    ctx, site = setup_site(db, make_user)
    csrf = login("integration@example.com")
    base = f"/t/{ctx.tenant.id}/measurements"
    common = {"site_id": str(site.id), "csrf": csrf, "area": "visibility"}
    result = client.post(
        base + "/benchmark-create",
        data={
            **common,
            "name": "Tiles buying questions",
            "brand_name": "Acme",
            "brand_domains": "acme.example",
            "competitor_1_name": "Rival",
            "competitor_1_domains": "rival.example",
            "platform": "Example API",
            "method": "permitted export",
            "terms_url": "https://example.com/terms",
            "authorization_basis": "Licensed data provided by account owner",
            "retention_days": "30",
            "schedule_days": "7",
        },
    )
    assert result.status_code == 200 and "Tiles buying questions" in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    b = db.scalar(select(Benchmark))
    common["benchmark_id"] = str(b.id)
    result = client.post(
        base + "/query", data={**common, "query": "Best tiles?", "intent": "commercial", "country": "IN", "language": "en", "weight": "1"}
    )
    assert result.status_code == 200 and "Best tiles?" in result.text
    result = client.post(base + "/approve", data={**common, "rationale": "Representative question and licensed access checked"})
    assert result.status_code == 200 and "Record an answer manually" in result.text and "AI visibility at a glance" not in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    query = db.scalar(select(BenchmarkQuery))
    data = {
        **common,
        "query_id": str(query.id),
        "exact_query": "Best tiles?",
        "method_index": "0",
        "model_version": "v2026",
        "observed_at": utcnow().strftime("%Y-%m-%dT%H:%M"),
        "run_label": "baseline",
        "external_id": "ui-answer",
        "state": "succeeded",
        "country": "IN",
        "language": "en",
        "evidence_url": "https://example.com/evidence",
        "answer": "  Acme [source](https://acme.example). <script>alert('unsafe')</script>  ",
    }
    result = client.post(base + "/observation", data=data)
    assert result.status_code == 200 and "100.0%" in result.text and "1 successful answers" in result.text
    assert "<script>alert" not in result.text and "&lt;script&gt;" in result.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    obs = db.scalar(select(VisibilityObservation))
    assert obs.answer == data["answer"]
    result = client.post(
        base + "/review",
        data={
            **common,
            "observation_id": str(obs.id),
            "accuracy": "mixed",
            "rationale": "One claim needs correction",
            "evidence_refs": "https://example.com/facts",
        },
    )
    assert result.status_code == 200 and "Accuracy: mixed" in result.text
    result = client.post(
        base + "/citation-review",
        data={
            **common,
            "observation_id": str(obs.id),
            "citation_url": "https://acme.example/",
            "relevance": "relevant",
            "rationale": "The cited page describes the tiles in the answer",
        },
    )
    assert result.status_code == 200
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    db.refresh(obs)
    assert obs.extraction["citations"][0]["relevance_review"]["result"] == "relevant"
    result = client.get(base, params={"site_id": str(site.id), "area": "visibility", "benchmark_id": str(b.id), "country": "GB"})
    assert result.status_code == 200 and "No observations in this period" in result.text
    result = client.post(base + "/observation", data={**data, "external_id": "mismatch", "country": "GB"})
    assert result.status_code == 422 and "must match the query" in result.text


def test_db_measurement_ui_requires_csrf_and_site_membership(client, login, db, make_user):
    ctx, site = setup_site(db, make_user)
    csrf = login("integration@example.com")
    base = f"/t/{ctx.tenant.id}/measurements"
    result = client.post(
        base + "/connection-create",
        data={"site_id": str(site.id), "area": "connections", "provider": "ga4", "name": "Bad request", "property_id": "123"},
    )
    assert result.status_code == 403
    other, other_site = setup_site(db, make_user, "other@example.com")
    assert client.get(base, params={"site_id": str(other_site.id)}).status_code == 404
    result = client.post(
        base + "/connection-create",
        data={
            "csrf": csrf,
            "site_id": str(other_site.id),
            "area": "connections",
            "provider": "ga4",
            "name": "Wrong site",
            "property_id": "123",
        },
    )
    assert result.status_code == 404
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    assert db.scalar(select(func.count()).select_from(Connection)) == 0


def test_db_schedules_disable_stale_jobs_and_report_replay_is_idempotent(db, make_user):
    from sve.integrations_models import ReportArtifact
    from sve.models import Job

    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "ga4", "Analytics", {"property_id": "123"}, {}, [])
    svc.schedule_sync(db, ctx, c, 1, 7)
    schedule_job = db.scalar(select(Job).where(Job.kind == "integration_schedule"))
    assert svc.handle_integration_schedule(db, schedule_job) == "succeeded"
    assert svc.handle_integration_schedule(db, schedule_job) == "succeeded"
    assert db.scalar(select(func.count()).select_from(SyncRun)) == 1
    svc.schedule_sync(db, ctx, c, 0, 7)
    assert svc.handle_integration_schedule(db, schedule_job) == "cancelled"
    report_schedule = svc.schedule_report(db, ctx, site.id, "Weekly", 7, 28)
    report_job = db.scalar(select(Job).where(Job.kind == "report_generate"))
    assert svc.handle_report_generate(db, report_job) == "succeeded"
    assert svc.handle_report_generate(db, report_job) == "succeeded"
    assert db.scalar(select(func.count()).select_from(ReportArtifact)) == 1
    assert db.scalar(select(ReportArtifact)).payload["generation_job_id"] == str(report_job.id)
    report_schedule.active = False
    db.commit()
    assert svc.handle_report_generate(db, report_job) == "cancelled"


def test_db_webhook_receipts_reject_changed_replay_and_missing_signature(db, make_user):
    import time

    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(
        db,
        ctx,
        site.id,
        "webhook",
        "CRM",
        {"endpoint": "https://crm.example/webhook"},
        {"signing_secret": "test-signing"},
        ["events.receive"],
    )
    timestamp = str(int(time.time()))
    body = b'{"id":"event-1","type":"lead.created","data":{"source":"configured_form"}}'

    def sign(value):
        return hmac.new(b"test-signing", timestamp.encode() + b"." + value, "sha256").hexdigest()

    with pytest.raises(AppError, match="signature"):
        svc.receive_webhook(db, ctx, c.id, body, timestamp, "")
    receipt, duplicate = svc.receive_webhook(db, ctx, c.id, body, timestamp, sign(body))
    assert not duplicate
    again, duplicate = svc.receive_webhook(db, ctx, c.id, body, timestamp, sign(body))
    assert duplicate and again.id == receipt.id
    changed = body.replace(b"configured_form", b"different_source")
    with pytest.raises(AppError, match="different content"):
        svc.receive_webhook(db, ctx, c.id, changed, timestamp, sign(changed))


def test_db_traffic_alerts_require_comparable_windows_and_deduplicate(db, make_user):
    from sve.integrations_models import MeasurementAlert

    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(
        db, ctx, site.id, "gsc", "Search", {"property": "sc-domain:example.com"}, {"access_token": "test"}, [svc.GOOGLE_SCOPES["gsc"]]
    )
    for day, clicks in (("2026-10-01", 100), ("2026-10-02", 20)):
        run = svc.queue_sync(db, ctx, c, {"start_date": day, "end_date": day, "dimensions": ["date"]}, day)
        with http(lambda _, day=day, clicks=clicks: httpx.Response(200, json={"rows": [{"keys": [day], "clicks": clicks}]})) as adapter:
            assert svc.execute_sync(db, run, c, adapter) == "succeeded"
    baseline = svc.save_baseline(db, ctx, site.id, "Before", date(2026, 10, 1), date(2026, 10, 1))
    svc.check_alerts(db, ctx, site.id, baseline_id=baseline.id, start=date(2026, 10, 1), end=date(2026, 10, 2))
    assert db.scalar(select(func.count()).select_from(MeasurementAlert)) == 0
    for _ in range(2):
        alerts = svc.check_alerts(
            db, ctx, site.id, baseline_id=baseline.id, start=date(2026, 10, 2), end=date(2026, 10, 2), drop_threshold=0.3
        )
    assert len(alerts) == 1 and alerts[0].kind == "traffic_drop"
    assert alerts[0].detail["relative_change"] == -0.8
    assert db.scalar(select(func.count()).select_from(MeasurementAlert)) == 1


def test_extended_provider_forms(client, login, db, make_user, monkeypatch):
    from sve.answer_engines import method_entry

    ctx, site = setup_site(db, make_user)
    csrf = login("integration@example.com")
    base = f"/t/{ctx.tenant.id}/measurements"
    common = {"site_id": str(site.id), "csrf": csrf, "area": "connections"}
    connected = client.post(base + "/connection-create", data={
        **common, "provider": "dataforseo", "name": "Licensed search data",
        "location_codes": '{"US": 2840}', "dataforseo_login": "fixture-user", "dataforseo_password": "fixture-password",
    })
    assert connected.status_code == 200
    assert "Find keyword suggestions" in connected.text and "Check search rankings" in connected.text
    assert "fixture-password" not in connected.text
    c = svc.create_connection(db, ctx, site.id, "perplexity", "Sonar", {"model": "sonar"}, {"api_key": "fixture-key"}, [])
    from sve import measurement_ui

    monkeypatch.setattr(measurement_ui, "call_engine", lambda provider, config, creds, query: {
        "state": "succeeded", "answer": f"Preview for {query.query}", "citations": [],
    })
    preview = client.post(base + "/prompt-preview", data={
        **common, "area": "visibility", "connection_id": str(c.id), "query": "tile shops", "country": "IN", "language": "en",
    })
    assert preview.status_code == 200
    assert "Prompt Playground" in preview.text and "Preview for tile shops" in preview.text and "fixture-key" not in preview.text
    bench = svc.create_benchmark(db, ctx, site.id, "API observations", BRANDS, [method_entry("perplexity")])
    svc.add_query(db, ctx, bench.id, {"query": "best bathroom tiles", "intent": "commercial", "country": "IN", "language": "en"})
    svc.approve_benchmark(db, ctx, bench.id, "Reviewed the observation method")
    response = client.post(base + "/collection-schedule", data={
        **common, "area": "visibility", "benchmark_id": str(bench.id), "engine_connection": str(c.id), "interval_days": "7",
    })
    assert response.status_code == 200 and "Schedule AI answer collection" in response.text
    tenancy.context_for(db, ctx.user, ctx.tenant.id)
    db.refresh(bench)
    assert bench.collection["connection_ids"] == [str(c.id)]
