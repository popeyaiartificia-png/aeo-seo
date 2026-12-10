"""Catalog-completion features: API keys, push, social feeds, files, analytics gaps, directory, billing gating, partners,
free audit, observation plan, localisation and the route-scoped CSP exceptions."""
import io
import json
import re

import pytest
from conftest import csrf_of


@pytest.fixture
def ws(db, make_user):
    from sve import tenancy

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    return user, tenant, ctx, site


def test_api_key_scope_tenant_binding_and_revocation(client, db, ws, make_user):
    from sve import catalog_extras as cx

    user, tenant, ctx, _ = ws
    made = cx.create_api_key(db, ctx, "Reporting", "read", 30)
    raw = made["key"]
    assert raw.startswith("sve_") and "key" not in cx.list_api_keys(db, ctx)[0]
    h = {"Authorization": f"Bearer {raw}"}
    assert client.get(f"/api/v1/t/{tenant.id}/sites", headers=h).status_code == 200
    # a read key acts as a viewer: writes are refused
    assert client.post(f"/api/v1/t/{tenant.id}/sites", headers=h, json={"url": "https://b.example", "authorized": True}).status_code == 403
    # bound to its own workspace
    _, other = make_user("other@example.com", org="Other")
    assert client.get(f"/api/v1/t/{other.id}/sites", headers=h).status_code == 403
    from sve.db import bind_tenant

    bind_tenant(db, tenant.id)  # make_user() above re-bound this session to the other workspace
    cx.revoke_api_key(db, ctx, made["id"])
    assert client.get(f"/api/v1/t/{tenant.id}/sites", headers=h).status_code == 401
    assert client.get(f"/api/v1/t/{tenant.id}/sites", headers={"Authorization": "Bearer sve_00_nope"}).status_code == 401


def test_push_encryption_round_trip_and_vapid(monkeypatch):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    from sve import catalog_extras as cx
    from sve.config import get_settings

    ua = ec.generate_private_key(ec.SECP256R1())
    ua_pub = ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = b"0123456789abcdef"
    body = cx.encrypt_push(b'{"title":"hi"}', cx._b64u(ua_pub), cx._b64u(auth))
    salt, idlen = body[:16], body[20]
    as_pub, ct = body[21:21 + idlen], body[21 + idlen:]
    shared = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    hk = lambda n, s, info, k: HKDF(hashes.SHA256(), n, s, info).derive(k)  # noqa: E731
    ikm = hk(32, auth, b"WebPush: info\x00" + ua_pub + as_pub, shared)
    plain = AESGCM(hk(16, salt, b"Content-Encoding: aes128gcm\x00", ikm)).decrypt(hk(12, salt, b"Content-Encoding: nonce\x00", ikm), ct, None)
    assert plain == b'{"title":"hi"}\x02'

    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                                serialization.NoEncryption()).decode()
    monkeypatch.setattr(get_settings(), "vapid_private_key", pem)
    header = cx.vapid_header("https://fcm.googleapis.com/fcm/send/abc")
    assert re.fullmatch(r"vapid t=[\w-]+\.[\w-]+\.[\w-]+, k=[\w-]{87}", header)
    claims = json.loads(cx._unb64u(header.split("t=")[1].split(".")[1]))
    assert claims["aud"] == "https://fcm.googleapis.com"


def test_push_rejects_unknown_hosts(db, ws):
    from sve import catalog_extras as cx
    from sve.errors import AppError

    _, _, ctx, _ = ws
    with pytest.raises(AppError):
        cx.save_push_subscription(db, ctx, {"endpoint": "https://evil.example/push", "keys": {"p256dh": "x", "auth": "y"}}, "ua")


def test_feed_parsing_filters_and_embed_csp(client, db, ws):
    from sve import catalog_extras as cx

    _, tenant, ctx, site = ws
    rss = b"""<?xml version="1.0"?><rss><channel><item><guid>1</guid><title>Launch day</title><link>https://example.com/a</link></item>
    <item><guid>2</guid><title>Hiring update</title><link>https://example.com/b</link></item></channel></rss>"""
    items = cx.parse_feed(rss, "application/rss+xml")
    assert [i["title"] for i in items] == ["Launch day", "Hiring update"]
    assert cx.parse_feed(json.dumps({"items": [{"id": "x", "title": "J", "url": "https://e.com"}]}).encode(), "application/json")[0]["id"] == "x"
    feed = cx.create_feed(db, ctx, site, "News", "https://example.com/feed.xml", "We own this account", True)
    feed.items = items
    cx.configure_feed(db, ctx, feed, include="", exclude="hiring", media="hide", limit=10, approve=["1", "2"])
    assert [i["id"] for i in cx.visible_items(feed)] == ["1"]
    link = cx.embed_link(db, ctx, feed)
    path = "/" + link.split("/", 3)[3]
    r = client.get(path)
    assert r.status_code == 200 and "Launch day" in r.text and "Hiring" not in r.text
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'self' https://example.com" in csp and "x-frame-options" not in r.headers
    assert "X-SVE-Frame-Ancestors" not in r.headers
    assert client.get(path[:-3] + "zzz").status_code == 404
    # everywhere else framing stays forbidden and scripts stay off
    login_csp = client.get("/login").headers["content-security-policy"]
    assert "frame-ancestors 'none'" in login_csp and "script-src 'none'" in login_csp


def test_file_tools():
    from PIL import Image

    from sve import catalog_extras as cx

    buf = io.BytesIO()
    Image.new("RGB", (1600, 800), "red").save(buf, "PNG")
    out = cx.optimize_image(buf.getvalue(), "webp", 800, 80)
    assert out["download"].startswith("data:image/webp;base64,") and out["output"].startswith("800×400")
    conv = cx.convert_table(b"a,b\n1,2\n", "csv_to_json")
    assert conv["preview"] == [{"a": "1", "b": "2"}] and conv["download_name"] == "converted.json"


def test_ocr_reports_awaiting_setup_without_tesseract(monkeypatch):
    from sve import catalog_extras as cx
    from sve.errors import AppError

    monkeypatch.setattr(cx, "tesseract_path", lambda: None)
    with pytest.raises(AppError) as e:
        cx.ocr_image(b"x")
    assert e.value.status == 409


def test_ocr_returns_extracted_text_without_network(monkeypatch):
    from subprocess import CompletedProcess

    from sve import catalog_extras as cx

    monkeypatch.setattr(cx, "tesseract_path", lambda: "tesseract")

    def run(argv, *, input, capture_output, timeout, check):
        assert argv == ["tesseract", "stdin", "stdout", "-l", "eng"]
        assert input == b"uploaded image" and capture_output and timeout == 60 and not check
        return CompletedProcess(argv, 0, stdout=b"Quarterly report\n")

    monkeypatch.setattr(cx.subprocess, "run", run)
    assert cx.ocr_image(b"uploaded image") == {"summary": {"characters": 16, "words": 2}, "text": "Quarterly report"}


def test_refund_gating_and_partner_attribution(db, ws, make_user):
    from sve import catalog_extras as cx
    from sve import tenancy
    from sve.errors import AppError

    user, tenant, ctx, _ = ws
    row = cx.request_refund(db, ctx, "in_ABC123", "12.50", "Charged twice this month")
    with pytest.raises(AppError):
        cx.decide_refund(db, ctx, row.id, "approve")  # not platform staff
    staff, _ = make_user("staff@example.com", org="Platform")
    staff.is_superadmin = True
    db.commit()
    from sve.db import bind_tenant

    bind_tenant(db, tenant.id)
    staff_ctx = tenancy.Ctx(user=staff, tenant=tenant, role="owner")
    decided = cx.decide_refund(db, staff_ctx, row.id, "approve")
    assert decided.state == "approved" and "disabled" in decided.detail["note"]  # never submitted locally

    cx.set_partner_code(db, ctx, "acme-partner")
    _, referred = make_user("new@example.com", org="Referred")
    cx.attribute_referral(db, referred, "ACME-PARTNER")
    db.commit()
    bind_tenant(db, tenant.id)
    report = cx.partner_report(db, ctx)
    assert report["summary"]["referred_workspaces"] == 1 and "Referred" not in json.dumps(report)


def test_directory_opt_in_and_pricing(client, db, ws):
    from sve import catalog_extras as cx

    _, tenant, ctx, _ = ws
    assert "No listings" in client.get("/directory").text
    cx.save_directory(db, ctx, listed=True, slug="acme", headline="Local SEO", services="Audits, AEO", regions="Sydney", website="", contact="")
    page = client.get("/directory?q=aeo")
    assert "Acme Agency" in page.text
    assert client.get("/directory/acme").status_code == 200
    cx.save_directory(db, ctx, listed=False, slug="", headline="", services="", regions="", website="", contact="")
    assert client.get("/directory/acme").status_code == 404
    assert "Pages per audit" in client.get("/pricing").text


def test_free_audit_page_respects_lead_policy(client, db, ws):
    from sve.execution_models import LeadPolicy

    _, tenant, _, _ = ws
    assert "Not accepting requests" in client.get(f"/free-audit/{tenant.id}").text
    db.add(LeadPolicy(tenant_id=tenant.id, capture_enabled=True, permitted_sources=["free_audit_page"], privacy_notice_url="https://example.com/privacy"))
    db.commit()
    page = client.get(f"/free-audit/{tenant.id}")
    token = re.search(r'name="form_csrf" value="([^"]+)"', page.text)[1]
    assert client.post(f"/free-audit/{tenant.id}", data={"name": "A"}).status_code == 403
    r = client.post(f"/free-audit/{tenant.id}", data={"form_csrf": token, "name": "Ann", "email": "ann@example.org", "website": "example.org",
                                                      "consent": "yes", "company_url": ""})
    assert r.status_code == 200 and "Request received" in r.text, re.findall(r'role="alert">([^<]+)', r.text)


def test_new_tools_and_observation_plan():
    from sve import tools
    from sve.integrations import observation_plan

    out = tools.run_tool("keyword-suggestions", {"seed": "dentist", "location": "sydney"}, None)
    assert any("dentist" in json.dumps(v) for v in out.values())
    bulk = tools.run_tool("bulk-urls", {"urls": "example.com\nhttps://a.example/x\nnot a url"}, None)
    assert "https://example.com/" in json.dumps(bulk)
    from datetime import UTC, datetime
    from types import SimpleNamespace as N

    bench = N(collection={"connection_ids": ["a", "b"]}, methods=[])
    when = datetime(2026, 12, 1, tzinfo=UTC)
    obs = [N(run_label="r1", observed_at=when, state=s) for s in ("succeeded", "succeeded", "failed")]
    plan = observation_plan(bench, [1, 2, 3], obs)
    assert (plan["planned"], plan["attempted"], plan["successful"], plan["failed_or_blocked"]) == (6, 3, 2, 1)
    assert plan["completion"] == 0.333


def test_shell_localisation_and_rtl(client, db, ws, login):
    csrf = login()
    r = client.get("/lang?locale=ar&next=/")
    assert r.status_code in (200, 303)
    page = client.get("/account")
    assert 'dir="rtl"' in page.text and 'lang="ar"' in page.text
    r = client.post("/account/locale", data={"locale": "es", "next": "/account", "csrf": csrf_of(page.text) or csrf})
    page = client.get("/account")
    assert 'lang="es"' in page.text and "Cuenta y seguridad" in page.text


def test_devices_page_is_the_only_script_page(client, ws, login):
    _, tenant, _, _ = ws
    login()
    r = client.get(f"/t/{tenant.id}/devices")
    assert r.status_code == 200 and "Awaiting setup" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"] and "X-SVE-Allow-Script" not in r.headers
    assert "script-src 'none'" in client.get(f"/t/{tenant.id}").headers["content-security-policy"]
    assert client.get("/sw.js").headers["service-worker-allowed"] == "/"
    assert client.get("/manifest.webmanifest").json()["theme_color"] == "#13293D"


def test_overview_and_findings_redesign(client, db, ws, login, fixture_web):
    from conftest import crawl_site

    from sve.models import CrawlRun

    _, tenant, _, _ = ws
    site, run = crawl_site(db, tenant, "broken.test", fixture_web.fetcher())
    login()
    home = client.get(f"/t/{tenant.id}")
    assert "Needs attention" in home.text and "Waiting for fix verification" in home.text and "Your websites" in home.text
    page = client.get(f"/t/{tenant.id}/sites/{site.id}/findings")
    assert 'class="evidence"' in page.text and "Verify fix" in page.text
    q = client.get(f"/t/{tenant.id}/sites/{site.id}/findings?status=&q=IMG-002")
    assert "Likely main image is lazy-loaded" in q.text
    attempt = CrawlRun(tenant_id=tenant.id, site_id=site.id, state="partial",
                       scorecard={"technical_health": {"value": None}})
    db.add(attempt)
    db.commit()
    home = client.get(f"/t/{tenant.id}")
    assert "1 of 2 websites audited" in home.text
    assert f"/t/{tenant.id}/runs/{attempt.id}" in home.text
    assert f'/runs/{run.id}"' in home.text and "Score from" in home.text
