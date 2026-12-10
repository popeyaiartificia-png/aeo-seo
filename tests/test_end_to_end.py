"""Joined local acceptance: real HTTP/domain/worker paths, fixture-only providers."""

import copy
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
from conftest import csrf_of
from fixtures.sites import html, text, words

from scripts.run_local import local_environment
from sve import auth, execution, integrations, jobs, tenancy
from sve.config import Settings


def test_signup_to_verified_wordpress_change_and_dashboard(client, fixture_web, api_token, login, monkeypatch):
    """TST-003: a crawled defect becomes independently approved, verified work."""
    monkeypatch.setenv("SVE_EMAIL_DELIVERY_ENABLED", "false")
    monkeypatch.setenv("SVE_BILLING_ENABLED", "false")
    monkeypatch.setenv("SVE_AI_GLOBAL_DAILY_BUDGET_CENTS", "0")
    password = "correct horse battery"

    def signup(email, org):
        response = client.post("/signup", data={"email": email, "password": password, "name": org,
            "org": org, "terms": "true", "csrf": csrf_of(client.get("/signup").text)})
        assert response.status_code == 200, response.text
        headers = api_token(email, password)
        me = client.get("/api/v1/me", headers=headers).json()
        return headers, me["tenants"][0]["id"]

    owner, tenant_id = signup("journey@example.com", "Local acceptance")
    reviewer, _ = signup("reviewer@example.com", "Independent review")
    login("journey@example.com", password)
    response = client.post(f"/t/{tenant_id}/members", data={"email": "reviewer@example.com", "role": "specialist",
        "csrf": csrf_of(client.get(f"/t/{tenant_id}/settings").text)})
    assert response.status_code == 200, response.text
    base = f"/api/v1/t/{tenant_id}"

    def api(method, path, *, expected=200, headers=owner, **kwargs):
        response = client.request(method, base + path, headers=headers, **kwargs)
        assert response.status_code == expected, response.text
        return response.json()

    # The public fixture initially lacks the page title; the WordPress response
    # represents an existing published page with all other editable fields intact.
    url = "https://clean.test/about/"
    current = {"id": 42, "status": "publish", "slug": "about", "link": url,
               "modified_gmt": "2026-11-01T00:00:00", "title": "", "excerpt": "About our service",
               "content": f"<h1>About our service</h1><p>{words('journey', 220)}</p>"}
    fixture_web.sites["clean.test"]["/about/"] = html(None, current["content"], canonical=url)
    site = api("POST", "/sites", expected=201, json={"url": "https://clean.test", "name": "Fixture WordPress",
        "authorized": True, "cms": "wordpress", "goals": ["Resolve observed technical defects"]})
    site_id = site["id"]
    verification = api("GET", f"/sites/{site_id}/verification")
    fixture_web.sites["clean.test"][tenancy.VERIFY_PATH] = text(verification["token"])
    assert api("POST", f"/sites/{site_id}/verify")["verified"]
    assert api("GET", f"/sites/{site_id}")["verified_at"]

    def drain_jobs():
        fetcher = fixture_web.fetcher()
        try:
            for _ in range(20):
                if not jobs.run_one(fetcher=fetcher):
                    return
        finally:
            fetcher.close()
        raise AssertionError("Fixture workflow did not drain within 20 jobs")

    run = api("POST", f"/sites/{site_id}/crawls", expected=202)
    drain_jobs()
    assert api("GET", f"/crawls/{run['id']}")["state"] == "completed"
    finding = next(f for f in api("GET", f"/sites/{site_id}/findings") if f["rule_id"] == "ONP-001" and f["target"] == url)
    assert finding["evidence"] and finding["recommendation"] and finding["confidence"] > 0

    # Keep the real adapter, auth/scopes, pinned transport, diff, preflight,
    # postchecks and worker handler. Only external HTTP is deterministic.
    writes = []

    def wordpress(request):
        assert request.headers["host"] == "clean.test"
        assert request.url.path == "/wp-json/wp/v2/posts/42"
        assert request.headers["authorization"].startswith("Basic ")
        if request.method == "POST":
            patch = json.loads(request.content)
            writes.append(patch)
            current.update(patch)
            current["modified_gmt"] = "2026-11-02T00:00:00"
            fixture_web.sites["clean.test"]["/about/"] = html(current["title"], current["content"], canonical=url)
        else:
            assert request.method == "GET" and request.url.params["context"] == "edit"
        payload = copy.deepcopy(current)
        for field in ("title", "content", "excerpt"):
            payload[field] = {"raw": current[field], "rendered": current[field]}
        return httpx.Response(200, json=payload)

    adapter_http = integrations.AdapterHTTP
    monkeypatch.setattr(integrations, "AdapterHTTP", lambda: adapter_http(
        resolver=fixture_web.resolver, transport=httpx.MockTransport(wordpress), sleep=lambda _: None))
    monkeypatch.setattr(execution, "Fetcher", lambda *args, **kwargs: fixture_web.fetcher())
    connection = api("POST", "/connections", expected=201, json={"site_id": site_id, "provider": "wordpress",
        "name": "Fixture staging connection", "config": {"base_url": "https://clean.test"},
        "credentials": {"username": "fixture-editor", "application_password": "fixture-only"},
        "scopes": ["posts.read", "posts.write"]})
    api("PUT", f"/sites/{site_id}/execution-policy", json={"enabled": True, "mode": "approval_required",
        "environment": "staging", "allowed_actions": ["update_published"], "allowed_resource_ids": [42]})
    proposed = {"title": "About our service and verified team"}
    change = api("POST", "/changes", expected=201, json={"site_id": site_id, "connection_id": connection["id"],
        "action": "update_published", "resource_type": "posts", "resource_id": 42,
        "title": "Resolve the observed missing title", "rationale": finding["recommendation"],
        "evidence": [{"source": url, "observed_at": datetime.now(UTC).isoformat(), "finding_id": finding["id"],
                      "observation": finding["observation"], "reviewed_by": "Independent review", "content_validated": True}],
        "proposed": proposed, "idempotency_key": "joined-fixture-title"})
    path = f"/changes/{change['id']}"
    preview = api("POST", path + "/preview")
    assert preview["state"] == "awaiting_approval", preview["validations"]
    assert preview["diff"] and preview["before_snapshot"]["title"] == ""
    assert client.post(base + path + "/approve", headers=owner, json={"reason": "Self approval"}).status_code == 403
    approved = api("POST", path + "/approve", headers=reviewer, json={"reason": "Checked source evidence and exact title diff"})
    assert approved["state"] == "approved" and approved["approver_id"] != approved["author_id"]
    assert api("POST", path + "/queue", expected=202)["state"] == "queued"
    drain_jobs()  # execute_change and the automatic post_publish crawl both run.
    completed = api("GET", path)
    assert completed["state"] == "completed", completed
    assert completed["verified_at"] and all(check["passed"] for check in completed["postchecks"])
    assert completed["after_snapshot"]["title"] == proposed["title"] and writes == [proposed]
    crawls = api("GET", f"/sites/{site_id}/crawls")
    assert any(c["trigger"] == "post_publish" and c["state"] == "completed" for c in crawls)
    resolved = next(f for f in api("GET", f"/sites/{site_id}/findings?status=resolved") if f["id"] == finding["id"])
    assert resolved["status"] == "resolved"
    progress = api("GET", "/progress")
    assert progress["milestones"]["verified_changes"] == 1 and progress["milestones"]["verified_resolutions"] >= 1
    dashboard = client.get(f"/t/{tenant_id}/workflows?area=progress")
    assert dashboard.status_code == 200 and "Verified implementation" in dashboard.text and "Verified maintenance" in dashboard.text
    delivery = client.get(f"/t/{tenant_id}/workflows?area=changes")
    assert delivery.status_code == 200 and change["title"] in delivery.text and "completed" in delivery.text
    assert api("GET", "/audit-events/verify")["ok"]


def test_local_launcher_disables_auth_email_even_with_inherited_and_dotenv_smtp(monkeypatch, tmp_path):
    for key in ("SVE_SMTP_HOST", "SVE_SMTP_USER", "SVE_SMTP_PASSWORD"):
        monkeypatch.setenv(key, "inherited-configured-value")
    keys = {"session": "local-session", "password": "local-db", "connection": "local-connection", "lead_hash": "local-hash"}
    env = local_environment(keys, SimpleNamespace(hostname="127.0.0.1", port=5432), 8000)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    dotenv = tmp_path / "configured.env"
    dotenv.write_text("SVE_SMTP_HOST=smtp.example.test\nSVE_SMTP_USER=configured\nSVE_SMTP_PASSWORD=configured\n")
    settings = Settings(_env_file=dotenv)
    assert not settings.smtp_host and not settings.smtp_user and not settings.smtp_password
    monkeypatch.setattr(auth, "get_settings", lambda: settings)

    def forbid_smtp(*args, **kwargs):
        raise AssertionError("The local launcher must prevent every SMTP connection")

    monkeypatch.setattr(auth.smtplib, "SMTP", forbid_smtp)
    auth.send_email("fixture@example.test", "Local password reset", "fixture reset link")
