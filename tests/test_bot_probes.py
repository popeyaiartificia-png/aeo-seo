"""Crawler access diagnostics use only fixture transports, never provider websites."""
from __future__ import annotations

from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select

from sve import audit, auth, bot_probes, tenancy
from sve.deps import get_fetcher
from sve.errors import AppError
from sve.models import AuditEvent
from sve.net import Fetcher
from sve.politeness import host_lock


def transport_fixture(*, robots="User-agent: *\nAllow: /", robots_status=200, redirect=False, private=False):
    requests = []

    def handler(request):
        requests.append((request.headers.get("host"), request.url.path, request.headers["user-agent"], request.method))
        if request.url.path == "/robots.txt":
            return httpx.Response(robots_status, text=robots, headers={"content-type": "text/plain"})
        if redirect:
            return httpx.Response(302, headers={"location": "http://127.0.0.1/secret?token=secret"})
        ua = request.headers["user-agent"]
        if "GPTBot" in ua:
            return httpx.Response(403, text="Forbidden", headers={"content-type": "text/html"})
        canonical = "/alternate?access_token=secret" if "OAI-SearchBot" in ua else "/"
        headers = {"content-type": "text/html"}
        if "OAI-SearchBot" in ua:
            headers["x-robots-tag"] = "OAI-SearchBot: noindex"
        return httpx.Response(200, text=f'<html><head><link rel="canonical" href="{canonical}"></head><body>Page</body></html>',
                              headers=headers)

    fetcher = Fetcher("ArtificiaBot/1.0", timeout=2, resolver=lambda *_: ["127.0.0.1" if private else "93.184.216.34"],
                      transport=httpx.MockTransport(handler))
    return fetcher, requests


def verified_site(db, make_user):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://probe.test/some-path", authorized=True)
    site.verified_at = auth.utcnow()
    db.commit()
    return ctx, site


def test_comparison_records_status_noindex_canonical_and_simulation_limits():
    fetcher, requests = transport_fixture()
    try:
        result = bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert len(requests) == 5 and all(r[0] == "probe.test" and r[3] == "GET" for r in requests)
    assert {r[1] for r in requests} == {"/", "/robots.txt"}
    rows = {r["token"]: r for r in result["responses"]}
    assert rows["GPTBot"]["status"] == 403 and "status" in rows["GPTBot"]["differences_from_baseline"]
    assert rows["OAI-SearchBot"]["noindex"] is True
    assert rows["OAI-SearchBot"]["canonicals"] == ["https://probe.test/alternate"]
    assert "noindex" in rows["OAI-SearchBot"]["differences_from_baseline"]
    assert all(r["simulated"] for r in result["responses"][1:])
    assert "not verified provider crawler IPs" in result["limitations"]


@pytest.mark.parametrize("policy", [
    "User-agent: GPTBot\nDisallow: /\nUser-agent: *\nAllow: /",
    "User-agent: GPTBot\nCrawl-delay: 120\nUser-agent: *\nAllow: /",
    "User-agent: GPTBot\nCrawl-delay: NaN\nUser-agent: *\nAllow: /",
])
def test_denied_or_excessive_delay_token_is_never_requested(policy):
    fetcher, requests = transport_fixture(robots=policy)
    try:
        result = bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert not any("GPTBot" in r[2] for r in requests)
    assert result["responses"][-1]["state"] in {"blocked_robots", "unavailable"}


@pytest.mark.parametrize("robots_status", [302, 429, 503])
def test_untrusted_robots_prevents_all_homepage_requests(robots_status):
    fetcher, requests = transport_fixture(robots_status=robots_status)
    try:
        result = bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert len(requests) == 1
    assert all(row["state"] == "blocked_robots" for row in result["responses"])


def test_application_denial_is_not_bypassed_by_a_bot_allowance():
    fetcher, requests = transport_fixture(robots="User-agent: ArtificiaBot\nDisallow: /\nUser-agent: Googlebot\nAllow: /")
    try:
        bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert len(requests) == 1


def test_private_destinations_and_redirects_never_reach_transport():
    fetcher, requests = transport_fixture(private=True)
    try:
        result = bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert not requests and result["robots"]["error"]
    fetcher, requests = transport_fixture(redirect=True)
    try:
        result = bot_probes.collect("https://probe.test/", fetcher, delay=0)
    finally:
        fetcher.close()
    assert len(requests) == 5 and all(r[0] == "probe.test" for r in requests)
    assert all(row["redirect_to"] == "http://127.0.0.1/secret" for row in result["responses"])


def test_role_verification_pause_and_host_lock_gate_before_network(db, make_user):
    ctx, site = verified_site(db, make_user)
    fetcher, requests = transport_fixture()
    try:
        with pytest.raises(AppError, match="role"):
            bot_probes.run_probe(db, replace(ctx, role="viewer"), site.id, fetcher)
        site.verified_at = None
        db.commit()
        with pytest.raises(AppError, match="Verify"):
            bot_probes.run_probe(db, ctx, site.id, fetcher)
        site.verified_at = auth.utcnow()
        db.commit()
        pause = tenancy.set_pause(db, ctx, scope="site", site_id=site.id, kind="crawl", reason="Fixture pause")
        with pytest.raises(AppError, match="paused"):
            bot_probes.run_probe(db, ctx, site.id, fetcher)
        tenancy.clear_pause(db, ctx, pause.id)
        with host_lock(site.domain), pytest.raises(AppError, match="host budget"):
            bot_probes.run_probe(db, ctx, site.id, fetcher)
    finally:
        fetcher.close()
    assert not requests


def test_audit_evidence_cooldown_and_tenant_scope(db, make_user):
    ctx, site = verified_site(db, make_user)
    fetcher, requests = transport_fixture()
    try:
        result = bot_probes.run_probe(db, ctx, site.id, fetcher, sleep=lambda _: None)
        with pytest.raises(AppError, match="one minute"):
            bot_probes.run_probe(db, ctx, site.id, fetcher)
    finally:
        fetcher.close()
    assert len(requests) == 5
    event = db.get(AuditEvent, result["audit_event_id"])
    assert event.action == bot_probes.ACTION and event.detail["homepage"] == "https://probe.test/"
    assert audit.verify_chain(db, ctx.tenant.id)["ok"]
    assert bot_probes.history(db, ctx, site.id)[0]["audit_event_id"] == event.id
    user, other = make_user("other-probe@example.com")
    other_ctx = tenancy.context_for(db, user, other.id)
    with pytest.raises(AppError, match="Not found"):
        bot_probes.history(db, other_ctx, site.id)


def test_web_api_read_does_not_probe_and_csrf_is_required(client, db, make_user, login, api_token):
    ctx, site = verified_site(db, make_user)
    if not any(getattr(route, "name", "") == "api_history" for route in client.app.routes):
        client.app.include_router(bot_probes.router)
    fetcher, requests = transport_fixture()
    client.app.dependency_overrides[get_fetcher] = lambda: fetcher
    csrf = login()
    base = f"/t/{ctx.tenant.id}/sites/{site.id}/bot-probes"
    page = client.get(base)
    assert page.status_code == 200 and "Run simulated User-Agent check" in page.text
    assert not requests
    assert client.post(base, data={"csrf": "bad"}).status_code == 403
    assert not requests
    headers = api_token()
    api_base = f"/api/v1/t/{ctx.tenant.id}/sites/{site.id}/bot-probes"
    assert client.get(api_base, headers=headers).json()["items"] == []
    response = client.post(base, data={"csrf": csrf})
    assert response.status_code == 200 and "simulated" in response.text
    assert len(requests) == 5
    assert len(client.get(api_base, headers=headers).json()["items"]) == 1
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == bot_probes.ACTION))
    fetcher.close()
