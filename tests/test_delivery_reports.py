"""Alert channels through the outbox, branding, charted PDF, share links, CrUX field data, Bing, URL Inspection and IndexNow."""

import base64
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from test_integrations import connection, http, setup_site

from sve import channels, execution, reports
from sve import integrations as svc
from sve.auth import utcnow
from sve.errors import AppError
from sve.execution_models import Delivery
from sve.integrations_models import ReportArtifact, ReportShare


def _png():
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 16), (10, 125, 92)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


PNG = _png()


def test_channel_validation_rejects_foreign_hosts():
    with pytest.raises(AppError, match="incoming-webhook"):
        channels.validate("slack", {}, "https://evil.example/hooks")
    with pytest.raises(AppError, match="E.164"):
        channels.validate("twilio_sms", {"account_sid": "AC" + "0" * 32, "from_number": "123", "to_number": "+14155550100"}, "t")
    assert channels.validate("teams", {}, "https://acme.webhook.office.com/webhookb2/x") == {}
    assert channels.validate("email", {"recipients": "a@e.com, b@e.com"}, "")["recipients"] == "a@e.com,b@e.com"


@pytest.mark.parametrize("kind,config,secret,host", [
    ("slack", {}, "https://hooks.slack.com/services/T/B/X", "hooks.slack.com"),
    ("discord", {}, "https://discord.com/api/webhooks/1/abc", "discord.com"),
    ("google_chat", {}, "https://chat.googleapis.com/v1/spaces/x/messages?key=k", "chat.googleapis.com"),
    ("telegram", {"chat_id": "12345"}, "123456:" + "a" * 35, "api.telegram.org"),
    ("webhook", {"endpoint": "https://hooks.acme.example/in"}, "s" * 20, "hooks.acme.example"),
    ("twilio_whatsapp", {"account_sid": "AC" + "0" * 32, "from_number": "+14155550100", "to_number": "+14155550101"}, "tok",
     "api.twilio.com"),
])
def test_channel_send_payloads(kind, config, secret, host):
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201 if kind.startswith("twilio") else 200, json={"sid": "SM1"})
    c = SimpleNamespace(kind=kind, config=channels.validate(kind, config, secret))
    with http(handler) as client:
        receipt = channels.send(c, {"secret": secret}, "regression", "3 findings regressed", {"n": 3}, "Acme", http=client)
    assert seen[0].headers["host"] == host and receipt["http_status"] in (200, 201)
    body = seen[0].content.decode()
    assert "3 findings regressed" in body or "3+findings+regressed" in body
    if kind == "webhook":
        assert seen[0].headers["x-artificia-signature"]
    if kind == "twilio_whatsapp":
        assert "whatsapp%3A%2B14155550101" in body and receipt["provider_message_id"] == "SM1"


def test_dispatch_and_outbox_delivery_with_retry(db, make_user):
    ctx, site = setup_site(db, make_user)
    ch = channels.create_channel(db, ctx, kind="slack", name="Ops", config={}, secret="https://hooks.slack.com/services/T/B/X",
                                 events=["regression", "crawl_completed"])
    assert channels.dispatch(db, ctx.tenant.id, "incident", "ignored", {}, "k0") == 0
    assert channels.dispatch(db, ctx.tenant.id, "regression", "Findings regressed", {"run": 1}, "k1") == 1
    assert channels.dispatch(db, ctx.tenant.id, "regression", "Findings regressed", {"run": 1}, "k1") == 1  # idempotent key
    db.commit()
    rows = list(db.scalars(select(Delivery).where(Delivery.kind == "notification_channel")))
    assert len(rows) == 1
    calls = []

    def flaky(channel, row, secrets_):
        calls.append(secrets_["secret"])
        if len(calls) == 1:
            raise AppError(503, "slack temporary HTTP 503")
        return {"http_status": 200}
    row = execution.process_delivery(db, ctx, rows[0].id, sender=flaky)
    assert row.state == "retry" and calls == ["https://hooks.slack.com/services/T/B/X"]
    row.run_after = utcnow()
    db.commit()
    row = execution.process_delivery(db, ctx, rows[0].id, sender=flaky)
    assert row.state == "sent" and row.response == {"http_status": 200}
    db.refresh(ch)
    assert ch.last_delivery_at and ch.last_error is None


def test_branding_pdf_and_share_links(db, make_user, client):
    ctx, site = setup_site(db, make_user)
    with pytest.raises(AppError, match="PNG or JPEG"):
        reports.save_branding(db, ctx, {"logo_base64": base64.b64encode(b"GIF89a").decode()})
    with pytest.raises(AppError, match="decoded"):
        reports.save_branding(db, ctx, {"logo_base64": base64.b64encode(b"\x89PNG\r\n\x1a\nbroken").decode()})
    b = reports.save_branding(db, ctx, {"company_name": "Northwind Agency", "primary_color": "#0a7d5c", "logo_base64": PNG,
                                        "footer": "Confidential", "report_domain": "reports.northwind.example"})
    assert b["has_logo"] and b["dns_instructions"]["name"] == "_artificia-report.reports.northwind.example"
    with pytest.raises(AppError, match="TXT record"):
        reports.verify_report_domain(db, ctx, resolver=lambda name: [])
    b = reports.verify_report_domain(db, ctx, resolver=lambda name: [f'"artificia-report={ctx.tenant.branding["report_domain_token"]}"'])
    assert b["report_domain_verified_at"]
    report = svc.build_report(db, ctx, site.id, utcnow().date() - timedelta(days=7), utcnow().date())
    assert report["brand"] == "Northwind Agency" and report["branding"]["primary_color"] == "#0a7d5c"
    pdf = reports.render_pdf({**report, "visibility": [{"limitations": [], "groups": [{
        "platform": "ChatGPT", "model_version": "m", "country": "IN", "language": "en", "successful": 2, "query_coverage": {"observed": 1, "expected": 1},
        "brands": {"Acme": {"mention_rate": 0.5}, "Other": {"mention_rate": 1.0}}, "citation_sources": [
            {"domain": "acme.example", "answers_citing": 1, "owner": "Acme"}]}]}]}, PNG)
    assert pdf.startswith(b"%PDF") and len(pdf) > 2000
    art = ReportArtifact(tenant_id=ctx.tenant.id, site_id=site.id, title="Weekly", payload=report)
    db.add(art)
    db.commit()
    open_link = reports.create_share(db, ctx, art.id, expires_days=7)
    assert open_link["url"].startswith(f"https://reports.northwind.example/r/{ctx.tenant.id}/")
    path = "/" + open_link["url"].split("/", 3)[3]
    page = client.get(path)
    assert page.status_code == 200 and "Northwind Agency" in page.text and page.headers["x-robots-tag"] == "noindex, nofollow"
    assert client.get(path + "?format=pdf").content.startswith(b"%PDF")
    locked = reports.create_share(db, ctx, art.id, password="s3cret-pass")
    lpath = "/" + locked["url"].split("/", 3)[3]
    form = client.get(lpath)
    assert "password protected" in form.text and "Northwind" in form.text and "Measured outcomes" not in form.text
    from conftest import csrf_of
    assert client.post(lpath, data={"csrf": csrf_of(form.text), "password": "wrong-pass"}).status_code == 403
    assert "Measured outcomes" in client.post(lpath, data={"csrf": csrf_of(form.text), "password": "s3cret-pass"}).text
    reports.revoke_share(db, ctx, open_link["id"])
    assert client.get(path).status_code == 404
    assert client.get(f"/r/{ctx.tenant.id}/not-a-real-token").status_code == 404
    share = db.scalar(select(ReportShare).where(ReportShare.id == locked["id"]))
    share.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get(lpath).status_code == 404


def test_crux_field_data_is_separate_from_lab():
    body = {"lighthouseResult": {"categories": {"performance": {"score": 0.9}}, "audits": {"largest-contentful-paint": {"numericValue": 2100}}},
            "loadingExperience": {"id": "https://e.com/", "metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 2600},
                                                                      "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 12}}}}
    with http(lambda _: httpx.Response(200, json=body)) as adapter:
        points, _ = svc.fetch_metrics(connection("pagespeed"), {"start_date": "2026-10-01", "end_date": "2026-10-01", "url": "https://e.com/"},
                                      adapter)
    by = {p["metric"]: p for p in points}
    assert by["psi.lcp"]["dimensions"]["measurement"] == "lab" and by["psi.lcp"]["value"] == 2100
    assert by["psi.field_lcp"]["dimensions"]["measurement"] == "field" and by["psi.field_lcp"]["value"] == 2600
    assert by["psi.field_cls"]["value"] == 0.12 and "psi.field_inp" not in by


def test_bing_metrics_inspection_and_indexnow():
    bing = connection("bing", config={"site_url": "https://example.com/"})
    rows = {"d": [{"Date": "/Date(1759276800000-0700)/", "Clicks": 4, "Impressions": 90}]}
    with http(lambda _: httpx.Response(200, json=rows)) as adapter:
        points, _ = svc.fetch_metrics(bing, {"start_date": "2025-09-30", "end_date": "2025-10-02"}, adapter)
    assert sorted((p["metric"], p["value"]) for p in points) == [("bing.clicks", 4.0), ("bing.impressions", 90.0)]
    seen = []

    def inspect(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"inspectionResult": {"indexStatusResult": {
            "verdict": "PASS", "coverageState": "Submitted and indexed", "googleCanonical": "https://example.com/a"}}})
    with http(inspect) as adapter:
        out = svc.inspect_url(connection("gsc"), "https://example.com/a", adapter)
    assert out["verdict"] == "PASS" and seen[0] == {"inspectionUrl": "https://example.com/a", "siteUrl": "sc-domain:example.com"}
    from sve import aeo
    site = SimpleNamespace(domain="example.com", profile={"indexnow_key": "k" * 32, "indexnow_verified_at": "2026-12-01"})
    sent = []

    def indexnow(req):
        sent.append(json.loads(req.content))
        return httpx.Response(202)
    with http(indexnow) as adapter:
        r = aeo.indexnow_submit(site, ["https://example.com/new", "https://other.example/x"], http=adapter)
    assert r["submitted"] == 1 and sent[0]["keyLocation"] == f"https://example.com/{'k' * 32}.txt"
    with pytest.raises(AppError, match="Verify"):
        aeo.indexnow_submit(SimpleNamespace(domain="example.com", profile={"indexnow_key": "k"}), ["https://example.com/"])
