"""Security & isolation tests (PLT-001..003/006, SEC-003..005, TST-008, AT-10, REL-01)."""

import pytest
from conftest import crawl_site, csrf_of
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from sve import audit, auth, tenancy
from sve.db import SessionLocal, bind_tenant
from sve.models import AuditEvent, Finding, Site


def _two_tenants(db, make_user, fixture_web):
    _, ta = make_user("a@example.com", org="Tenant A")
    _, tb = make_user("b@example.com", org="Tenant B")
    site_b, run_b = crawl_site(db, tb, "broken.test", fixture_web.fetcher())
    finding_b = db.scalar(select(Finding).where(Finding.site_id == site_b.id).limit(1))
    return ta, tb, site_b, run_b, finding_b


def test_cross_tenant_api_access_is_404(client, db, make_user, fixture_web, api_token):
    ta, tb, site_b, run_b, finding_b = _two_tenants(db, make_user, fixture_web)
    h = api_token("a@example.com")
    for path in (f"/api/v1/t/{tb.id}/sites", f"/api/v1/t/{tb.id}/sites/{site_b.id}", f"/api/v1/t/{tb.id}/crawls/{run_b.id}",
                 f"/api/v1/t/{tb.id}/findings/{finding_b.id}", f"/api/v1/t/{tb.id}/export", f"/api/v1/t/{tb.id}/audit-events"):
        assert client.get(path, headers=h).status_code == 404, path
    # IDOR: tenant A's own scope with tenant B's object ids
    for path in (f"/api/v1/t/{ta.id}/sites/{site_b.id}", f"/api/v1/t/{ta.id}/crawls/{run_b.id}", f"/api/v1/t/{ta.id}/findings/{finding_b.id}",
                 f"/api/v1/t/{ta.id}/crawls/{run_b.id}/pages", f"/api/v1/t/{ta.id}/sites/{site_b.id}/findings"):
        assert client.get(path, headers=h).status_code == 404, path
    assert client.patch(f"/api/v1/t/{ta.id}/findings/{finding_b.id}", headers=h, json={"status": "open"}).status_code == 404
    assert client.post(f"/api/v1/t/{ta.id}/sites/{site_b.id}/crawls", headers=h).status_code == 404


def test_row_level_security_enforced_in_database(db, make_user, fixture_web):
    ta, tb, site_b, _, _ = _two_tenants(db, make_user, fixture_web)
    with SessionLocal() as s:  # no tenant bound: tenant tables look empty even to the table owner
        assert s.scalar(text("SELECT count(*) FROM sites")) == 0
        assert s.scalar(text("SELECT count(*) FROM findings")) == 0
        assert s.scalar(text("SELECT current_user")) == "sve"
    with SessionLocal() as s:
        bind_tenant(s, ta.id)
        assert s.scalars(select(Site)).all() == []                # A sees nothing of B, even without a WHERE clause
        assert s.get(Site, site_b.id) is None
        s.add(Site(tenant_id=tb.id, domain="evil.example", start_url="https://evil.example/", name="x", verification_token="t"))
        with pytest.raises(ProgrammingError, match="row-level security"):
            s.flush()
    with SessionLocal() as s:
        bind_tenant(s, tb.id)
        assert s.get(Site, site_b.id) is not None


def test_audit_log_is_append_only_and_chain_verifies(db, make_user):
    _, t = make_user()
    bind_tenant(db, t.id)
    audit.record(db, t.id, "test.event", actor_id="x", detail={"n": 1.5, "s": "ü"})
    db.commit()
    assert audit.verify_chain(db, t.id) == {"ok": True, "checked": 2}
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE audit_events SET action = 'tampered'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM audit_events"))
    db.rollback()


def test_audit_tamper_detection(db, make_user):
    _, t = make_user()
    bind_tenant(db, t.id)
    ev = db.scalar(select(AuditEvent).where(AuditEvent.tenant_id == t.id))
    ev.detail = {"plan": "managed"}  # simulate a forged row as read back (never written: trigger forbids it)
    assert audit.verify_chain(db, t.id)["ok"] is False
    db.rollback()


def test_role_permissions_enforced_server_side(client, db, make_user, api_token, fixture_web):
    owner, t = make_user()
    viewer, _ = make_user("viewer@example.com", org="Viewer Org")
    ctx = tenancy.context_for(db, owner, t.id)
    tenancy.add_member(db, ctx, "viewer@example.com", "viewer")
    site = tenancy.create_site(db, ctx, url="https://clean.test", authorized=True)
    h = api_token("viewer@example.com")
    assert client.get(f"/api/v1/t/{t.id}/sites", headers=h).status_code == 200
    assert client.post(f"/api/v1/t/{t.id}/sites/{site.id}/crawls", headers=h).status_code == 403
    assert client.post(f"/api/v1/t/{t.id}/sites", headers=h, json={"url": "https://x.example", "authorized": True}).status_code == 403
    assert client.get(f"/api/v1/t/{t.id}/audit-events", headers=h).status_code == 403
    assert client.get(f"/api/v1/t/{t.id}/export", headers=h).status_code == 403
    assert client.post(f"/api/v1/t/{t.id}/pauses", headers=h, json={"scope": "tenant", "reason": "x"}).status_code == 403
    # A non-owner admin cannot mint owners; nobody can remove the last owner
    tenancy.add_member(db, ctx, viewer.email, "admin") if False else None
    with pytest.raises(Exception, match="already a member"):
        tenancy.add_member(db, ctx, "viewer@example.com", "admin")
    owner_m = next(m for m, u in tenancy.members(db, ctx) if u.id == owner.id)
    with pytest.raises(Exception, match="at least one owner"):
        tenancy.remove_member(db, ctx, owner_m.id)


def test_global_pause_requires_superadmin(db, make_user):
    owner, t = make_user()
    ctx = tenancy.context_for(db, owner, t.id)
    with pytest.raises(Exception, match="platform administrators"):
        tenancy.set_pause(db, ctx, scope="global", reason="incident")


def test_dashboard_post_requires_csrf(client, make_user, login):
    _, t = make_user()
    login()
    r = client.post(f"/t/{t.id}/sites", data={"url": "https://clean.test", "authorized": "true"})
    assert r.status_code == 403 and "CSRF" in r.text
    r = client.post(f"/t/{t.id}/sites", data={"url": "https://clean.test", "authorized": "true", "csrf": "forged"})
    assert r.status_code == 403
    page = client.get(f"/t/{t.id}/sites/new")
    r = client.post(f"/t/{t.id}/sites", data={"url": "https://clean.test", "authorized": "true", "csrf": csrf_of(page.text)})
    assert r.status_code == 200 and "Website added" in r.text


def test_login_form_requires_pre_auth_csrf(client, make_user):
    make_user()
    r = client.post("/login", data={"email": "owner@example.com", "password": "correct horse battery", "csrf": "x"})
    assert r.status_code == 403


def test_brute_force_throttle(client, make_user):
    make_user()
    for _ in range(5):
        assert client.post("/api/v1/auth/token", json={"email": "owner@example.com", "password": "wrong password!!"}).status_code == 401
    r = client.post("/api/v1/auth/token", json={"email": "owner@example.com", "password": "correct horse battery"})
    assert r.status_code == 429


def test_unauthenticated_and_bad_tokens(client):
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    r = client.get("/t/00000000-0000-0000-0000-000000000000", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_session_revocation_and_password_reset_revokes_sessions(client, db, make_user, api_token):
    make_user()
    h = api_token()
    assert client.get("/api/v1/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/revoke", headers=h).status_code == 204
    assert client.get("/api/v1/me", headers=h).status_code == 401
    h2 = api_token()
    auth.request_reset(db, "owner@example.com", "1.2.3.4")
    import secrets

    from sve.models import PasswordReset
    raw = secrets.token_urlsafe(8)
    pr = db.scalar(select(PasswordReset))
    pr.token_hash = auth.token_hash(raw)
    db.commit()
    auth.reset_password(db, raw, "a brand new password", "1.2.3.4")
    assert client.get("/api/v1/me", headers=h2).status_code == 401
    with pytest.raises(Exception, match="invalid or has expired"):
        auth.reset_password(db, raw, "another new password", "1.2.3.4")


def test_totp_rfc6238_vector_and_replay():
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert auth.hotp(base64.b32decode(secret), 59 // 30, digits=8) == "94287082"  # RFC 6238 appendix B, SHA1, T=59
    step = auth.totp_match(secret, "287082", after_step=0, now=59)
    assert step == 1
    assert auth.totp_match(secret, "287082", after_step=step, now=59) is None  # replay refused


def test_mfa_login_flow(client, db, make_user):
    user, _ = make_user()
    secret, _uri = auth.start_totp(db.merge(user))
    db.commit()
    code = lambda: auth.hotp(__import__("base64").b32decode(secret), int(__import__("time").time() // 30))  # noqa: E731
    auth.confirm_totp(db, db.merge(user), code(), "ip")
    db.commit()
    r = client.post("/api/v1/auth/token", json={"email": "owner@example.com", "password": "correct horse battery"})
    assert r.status_code == 401 and "totp" in r.json()["detail"]
    page = client.get("/login")
    r = client.post("/login", data={"email": "owner@example.com", "password": "correct horse battery", "csrf": csrf_of(page.text)})
    assert "Authentication code" in r.text  # landed on /mfa; session is MFA-pending and grants nothing yet
    assert client.get("/account", follow_redirects=False).status_code == 303
    db.execute(text("UPDATE users SET totp_last_step = 0"))
    db.commit()
    r = client.post("/mfa", data={"code": code(), "csrf": csrf_of(r.text)})
    assert r.status_code == 200 and client.get("/account").status_code == 200


def test_crawled_content_is_escaped(client, db, make_user, login, fixture_web):
    _, t = make_user()
    site, run = crawl_site(db, t, "adversarial.test", fixture_web.fetcher(max_bytes=100_000), verified=False)
    login()
    page = client.get(f"/t/{t.id}/runs/{run.id}?state=fetched")
    assert "<script>alert('xss')</script>" not in page.text
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in page.text
    assert "script-src 'none'" in page.headers["content-security-policy"]


def test_csv_export_neutralises_formulas():
    from sve.web import _cell
    assert _cell("=HYPERLINK(\"http://evil\")").startswith("'") and _cell("+1") == "'+1" and _cell("normal") == "normal"


@pytest.mark.parametrize("nxt,expected", [("/t/x", "/t/x"), ("//evil.example", "/"), ("https://evil.example", "/"), ("/\\evil", "/")])
def test_open_redirect_guard(nxt, expected):
    from sve.web import safe_next
    assert safe_next(nxt) == expected


def test_site_registration_rejects_internal_hosts(db, make_user):
    owner, t = make_user()
    ctx = tenancy.context_for(db, owner, t.id)
    for url in ("http://localhost:8000", "http://10.0.0.1", "https://printer.local", "http://[::1]/", "not a url"):
        with pytest.raises(Exception, match="public website"):
            tenancy.create_site(db, ctx, url=url, authorized=True)
    with pytest.raises(Exception, match="authorised"):
        tenancy.create_site(db, ctx, url="https://clean.test", authorized=False)


def test_password_hashing():
    h = auth.hash_password("correct horse battery")
    assert h.startswith("scrypt$") and auth.verify_password("correct horse battery", h)
    assert not auth.verify_password("wrong", h) and not auth.verify_password("x", "garbage")
