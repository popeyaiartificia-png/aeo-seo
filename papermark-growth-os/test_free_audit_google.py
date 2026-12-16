"""Sign-in-first free audit with Search Console + GA4. Run: ..\\.venv\\Scripts\\python -m pytest test_free_audit_google.py -q
Google is mocked end to end: OAuth, userinfo, Search Console, URL Inspection, GA4 Admin and Data APIs."""
import json
from urllib.parse import parse_qs, quote, urlsplit

import free_audit_google as fg
import free_audit_report as rpt
import httpx
import server
from fastapi.testclient import TestClient
from test_free_audit import wire
from test_growth import KEYS, c  # noqa: F401  (c is the shared fixture)


def test_pick_property_needs_verified_access_to_the_same_domain():
    e = [{"siteUrl": "sc-domain:a.com", "permissionLevel": "siteUnverifiedUser"}, {"siteUrl": "https://www.a.com/", "permissionLevel": "siteFullUser"},
         {"siteUrl": "https://b.com/", "permissionLevel": "siteOwner"}]
    assert fg.pick_gsc_property(e, "a.com") == "https://www.a.com/"
    assert fg.pick_gsc_property(e + [{"siteUrl": "sc-domain:a.com", "permissionLevel": "siteOwner"}], "a.com") == "sc-domain:a.com"
    assert fg.pick_gsc_property(e, "c.com") is None


def test_typed_property_is_used_only_if_the_account_can_read_it():
    def api(req):
        u = str(req.url)
        if u.endswith("/webmasters/v3/sites"):
            return httpx.Response(200, json={"siteEntry": [{"siteUrl": "sc-domain:mine.com", "permissionLevel": "siteOwner"},
                                                           {"siteUrl": "sc-domain:theirs.com", "permissionLevel": "siteUnverifiedUser"}]})
        if "accountSummaries" in u:
            return httpx.Response(200, json={"accountSummaries": [{"propertySummaries": [{"property": "properties/111"}]}]})
        return httpx.Response(200, json={})
    with httpx.Client(transport=httpx.MockTransport(api)) as cl:
        assert fg.gsc_fetch(cl, "a.com", "sc-domain:theirs.com") == {"status": "no_property"}
        assert fg.gsc_fetch(cl, "a.com", "sc-domain:mine.com")["property"] == "sc-domain:mine.com"
        assert fg.ga_fetch(cl, "a.com", "999") == {"status": "no_property"}
        assert fg.ga_fetch(cl, "a.com", "111")["property"] == "properties/111"


def test_coverage_reason_maps_to_a_fix():
    assert "worth indexing" in rpt.coverage_fix("Crawled - currently not indexed")
    assert "noindex" in rpt.coverage_fix("Excluded by 'noindex' tag")
    assert "URL Inspection" in rpt.coverage_fix("Something new from Google")


def google_api(calls):
    def handle(req: httpx.Request):
        u = str(req.url)
        calls.append(u)
        body = json.loads(req.content) if req.headers.get("content-type", "").startswith("application/json") else {}
        ok = lambda j: httpx.Response(200, json=j)  # noqa: E731
        if u.endswith("/token"):
            return ok({"access_token": "tok-secret", "expires_in": 3600})
        if "revoke" in u:
            return ok({})
        assert req.headers["authorization"] == "Bearer tok-secret"
        if "userinfo" in u:
            return ok({"email": "owner@site.example.com", "email_verified": True})
        if u.endswith("/webmasters/v3/sites"):
            return ok({"siteEntry": [{"siteUrl": "sc-domain:site.example.com", "permissionLevel": "siteOwner"},
                                     {"siteUrl": "https://unverified.com/", "permissionLevel": "siteUnverifiedUser"}]})
        if "searchAnalytics" in u:
            rows = {(): [{"clicks": 100, "impressions": 5000, "ctr": 0.02, "position": 8.2}],
                    ("page",): [{"keys": ["https://site.example.com/b"], "clicks": 40, "impressions": 900, "ctr": 0.04, "position": 3}],
                    ("query",): [{"keys": ["dental implants"], "clicks": 2, "impressions": 1000, "ctr": 0.002, "position": 2.0},
                                 {"keys": ["dentist near me"], "clicks": 0, "impressions": 300, "ctr": 0, "position": 14}]}
            return ok({"rows": rows[tuple(body["dimensions"])]})
        if u.endswith("/sitemaps"):
            return ok({"sitemap": [{"path": "https://site.example.com/sitemap.xml", "errors": "2", "warnings": "0"}]})
        if "urlInspection" in u:
            home = body["inspectionUrl"] == "https://site.example.com/"
            return ok({"inspectionResult": {"indexStatusResult": {"verdict": "PASS" if home else "NEUTRAL",
                                                                  "coverageState": "Submitted and indexed" if home else "Crawled - currently not indexed"}}})
        if "accountSummaries" in u:
            return ok({"accountSummaries": [{"propertySummaries": [{"property": "properties/1"}, {"property": "properties/2"}]}]})
        if "dataStreams" in u:
            return ok({"dataStreams": [{"webStreamData": {"defaultUri": "https://www.site.example.com" if "properties/2" in u else "https://other.com"}}]})
        if ":runReport" in u:
            assert "properties/2" in u
            if body["dimensions"][0]["name"] == "sessionDefaultChannelGroup":
                return ok({"rows": [{"dimensionValues": [{"value": "Organic Search"}], "metricValues": [{"value": "300"}]},
                                    {"dimensionValues": [{"value": "Direct"}], "metricValues": [{"value": "100"}]}]})
            return ok({"rows": [{"dimensionValues": [{"value": "/b"}], "metricValues": [{"value": "120"}, {"value": "0.3"}]}]})
        return httpx.Response(404)
    return handle


def test_sign_in_first_then_full_analysis(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "cs"})
    calls = []
    monkeypatch.setattr(fg, "TRANSPORT", httpx.MockTransport(google_api(calls)))
    monkeypatch.setattr(fg, "_sessions", {})
    assert c.get("/api/free-audit/session").json() == {"signed_in": False, "google_available": True, "speed_key_needed": True}

    r = c.get("/api/free-audit/google/signin", follow_redirects=False)
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert r.status_code == 307 and q["client_id"] == ["cid"] and {"webmasters.readonly", "analytics.readonly", "email"} <= {
        s.rsplit("/", 1)[-1] for s in q["scope"][0].split()}
    assert c.get("/api/free-audit/google/callback?state=forged&code=x", follow_redirects=False).headers["location"] == "/audit#google=expired"
    with TestClient(server.app) as other:
        wrong_browser = other.get(f"/api/free-audit/google/callback?state={q['state'][0]}&code=abc", follow_redirects=False)
        assert wrong_browser.headers["location"] == "/audit#google=expired"
    r = c.get(f"/api/free-audit/google/callback?state={q['state'][0]}&code=abc", follow_redirects=False)
    assert r.headers["location"] == "/audit#signedin"

    s = c.get("/api/free-audit/session").json()
    assert s["signed_in"] and s["email"] == "owner@site.example.com"
    assert s["sites"] == [{"property": "sc-domain:site.example.com", "url": "https://site.example.com/", "label": "site.example.com"}]

    rid = c.post("/api/free-audit", json={"url": s["sites"][0]["url"]}).json()["id"]
    rep = c.get(f"/api/free-audit/{rid}").json()
    assert rep["private"] and rep["sources"] == {"crawl": "completed", "speed": "ok", "search_console": "ok", "analytics": "ok", "inspection": "ok"}
    assert all((p["score"] is None) == (p["key"] == "authority") for p in rep["pillars"])  # all but authority (needs a backlink key)
    sc, ga = rep["search_console"], rep["analytics"]
    assert "page_clicks" not in sc and "landing_sessions" not in ga  # internal lookups stay server-side
    assert sc["inspected"] >= 3 and sc["indexed"] == 1 and sc["home_indexed"]
    assert ga["property"] == "properties/2" and ga["organic_share"] == 75.0
    rules = {i["rule"]: i for i in rep["issues"]}
    idx = rules["GSC-IDX:Crawled - currently not indexed"]
    assert idx["severity"] == "high" and idx["source"] == "search_console" and "worth indexing" in idx["how_to_fix"]
    assert {"GSC-SITEMAP:https://site.example.com/sitemap.xml", "GSC-CTR", "GSC-NEAR", "GA-ENGAGE", "PSI-LCP"} <= set(rules)
    assert rules["ONP-001"]["traffic"] == {"clicks": 40, "sessions": 120}  # crawl problem joined to the page's real traffic
    assert rep["opportunity"]["clicks"] > 0 and rep["opportunity"]["current"] == 100
    text = " ".join(i["text"] for i in rep["insights"])
    assert "5,000 times" in text and "pages we asked it about" in text and "Prediction:" in text and "75.0% of your 400 visits" in text

    state = g_state_text()
    assert "tok-secret" not in state  # the access token never reaches disk

    other = TestClient(server.app)  # same report link, different browser
    o = other.get(f"/api/free-audit/{rid}").json()
    assert o["search_console"] is None and o["private"] is False and not any(i["source"] == "search_console" for i in o["issues"])
    assert other.delete(f"/api/free-audit/{rid}/google").status_code == 404

    assert c.delete(f"/api/free-audit/{rid}/google").json() == {"ok": True}
    assert c.get(f"/api/free-audit/{rid}").json()["search_console"] is None
    assert c.post("/api/free-audit/signout").json() == {"ok": True} and any("revoke" in u for u in calls)
    assert c.get("/api/free-audit/session").json()["signed_in"] is False


def test_site_not_in_search_console_becomes_a_finding(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "cs"})
    monkeypatch.setattr(fg, "TRANSPORT", httpx.MockTransport(google_api([])))
    monkeypatch.setattr(fg, "_sessions", {})
    monkeypatch.setattr(fg, "gsc_fetch", lambda c_, d, *_: {"status": "no_property"})
    monkeypatch.setattr(fg, "ga_fetch", lambda c_, d, *_: {"status": "no_property"})
    q = parse_qs(urlsplit(c.get("/api/free-audit/google/signin", follow_redirects=False).headers["location"]).query)
    c.get(f"/api/free-audit/google/callback?state={q['state'][0]}&code=abc", follow_redirects=False)
    rid = c.post("/api/free-audit", json={"url": "site.example.com"}).json()["id"]
    rep = c.get(f"/api/free-audit/{rid}").json()
    rules = {i["rule"] for i in rep["issues"]}
    assert {"GSC-SETUP", "GA-SETUP"} <= rules and "isn't in your Google Search Console" in rep["insights"][1]["text"]


def test_sign_in_without_server_setup_is_explained(c):  # noqa: F811
    r = c.get("/api/free-audit/google/signin", follow_redirects=False)
    assert r.status_code == 503 and "isn't set up" in r.json()["detail"]


def g_state_text() -> str:
    import growth_routes as g
    return g.STATE_FILE.read_text(encoding="utf-8")


def test_sign_in_returns_only_to_known_pages(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "cs"})
    monkeypatch.setattr(fg, "TRANSPORT", httpx.MockTransport(google_api([])))
    monkeypatch.setattr(fg, "_sessions", {})
    for asked, back in (("/welcome", "/welcome"), ("/audit?tier=paid", "/audit?tier=paid"), ("https://evil.example/", "/audit"),
                        ("//evil.example", "/audit")):
        q = parse_qs(urlsplit(c.get(f"/api/free-audit/google/signin?next={quote(asked, safe='')}", follow_redirects=False).headers["location"]).query)
        r = c.get(f"/api/free-audit/google/callback?state={q['state'][0]}&code=abc", follow_redirects=False)
        assert r.headers["location"] == f"{back}#signedin"
    assert c.get("/welcome").status_code == 200


def test_free_tier_fills_details_holds_report_then_emails_once(c, monkeypatch):  # noqa: F811
    import time

    import free_audit_routes as fa
    wire(monkeypatch)
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "SMTP_HOST": "smtp.test"})
    monkeypatch.setattr(fg, "_sessions", {})
    assert c.post("/api/free-audit/details", json={"url": "site.example.com"}).status_code == 401
    assert c.post("/api/free-audit", json={"url": "site.example.com", "tier": "free"}).status_code == 401

    c.cookies.set(fg.COOKIE, "b1")
    fg._sessions["b1"] = {"token": "t", "email": "owner@site.example.com", "exp": time.time() + 600}
    monkeypatch.setattr(fa.onboard, "read_site", lambda site: ([{"url": "https://site.example.com/"}], {}, "site.example.com"))
    answer = {"fields": {"name": "Site Co", "voice": "not asked for", "competitors": ["rival.com", "amazon.com", "site.example.com"]},
              "meta": {"name": {"source": "Homepage", "confidence": "high"}}}
    monkeypatch.setattr(fa.g, "llm_complete", lambda *a, **kw: {"text": json.dumps(answer)})
    d = c.post("/api/free-audit/details", json={"url": "site.example.com"}).json()
    assert d["fields"] == {"name": "Site Co", "competitors": "rival.com"} and d["meta"]["name"]["confidence"] == "high"

    rid = c.post("/api/free-audit", json={"url": "site.example.com", "tier": "free", "use_google": False,
                                           "details": {"name": "Site Co", "bogus": "x"}}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}").json()
    assert r["state"] == "queued" and "issues" not in r and r["details"] == {"name": "Site Co"} and r["email_enabled"]
    assert 3600 <= r["ready_at"] - time.time() <= 5400

    sent = []
    monkeypatch.setattr(fa.accounts, "send_mail", lambda k, to, subject, body: sent.append((to, subject, body)) or True)
    assert fa.send_ready_emails() == 0  # not due yet
    fa._patch(rid, lambda run: run.__setitem__("release_at", time.time() - 1))
    assert fa.send_ready_emails() == 1 and fa.send_ready_emails() == 0  # sent once
    assert sent[0][0] == "owner@site.example.com" and "ready" in sent[0][1] and f"/audit#run={rid}" in sent[0][2]
    assert c.get(f"/api/free-audit/{rid}").json()["state"] == "completed"


def test_paid_tier_needs_access_then_merges_ai_review(c, monkeypatch):  # noqa: F811
    import time

    import free_audit_routes as fa
    wire(monkeypatch)
    keys = {**KEYS, "PAID_AUDIT_EMAILS": "Owner@site.example.com, other@x.com"}
    monkeypatch.setattr(server, "env_keys", lambda: keys)
    monkeypatch.setattr(fg, "_sessions", {"b1": {"token": "t", "email": "someone@else.com", "exp": time.time() + 600}})
    c.cookies.set(fg.COOKIE, "b1")
    assert c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid"}).status_code == 402
    assert c.post("/api/free-audit", json={"url": "site.example.com", "tier": "gold"}).status_code == 422

    fg._sessions["b1"]["email"] = "owner@site.example.com"
    monkeypatch.setattr(fa.onboard, "read_page", lambda u, n: ({"url": u, "title": "t", "text": "page text"}, [], ""))
    review = {"summary": "Pages answer no buyer questions.", "issues": [
        {"title": "No direct answers", "lens": "aeo", "area": "ai", "severity": "high", "found": "No FAQ", "fix": "Add one",
         "effort": "low", "urls": ["https://site.example.com/", "https://evil.example/x"]},
        {"title": "Bad lens", "lens": "xyz", "severity": "weird"}, "not a dict"]}
    prompts = []
    monkeypatch.setattr(fa.g, "llm_complete", lambda k, prov, msgs, *a, **kw: prompts.append(msgs) or {"text": json.dumps(review)})
    rid = c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid", "use_google": False,
                                           "details": {"name": "Site Co"}}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}").json()
    assert r["state"] == "completed" and r["tier"] == "paid" and r["coverage"]["limit"] == fa.PAID_MAX_PAGES
    assert r["sources"]["ai_review"] == "ok" and r["ai_review"]["issues"] == 2 and 1 <= r["ai_review"]["pages_read"] <= fa.PAID_AI_PAGES
    ai = [i for i in r["issues"] if i["source"] == "ai_review"]
    assert [i["rule"] for i in ai] == ["AI-AEO-01", "AI-SEO-02"] and ai[0]["sample_urls"] == ["https://site.example.com/"]
    assert ai[1]["severity"] == "medium" and r["insights"][0]["text"] == "Pages answer no buyer questions."
    assert sum(r["counts"].values()) == len(r["issues"]) and next(x for x in r["areas"] if x["key"] == "ai")["worst"] in ("critical", "high")
    assert '"Site Co"' in prompts[0][1]["content"]  # the confirmed details go to the reviewer

    def broken(*a, **kw):
        raise RuntimeError("model down")
    monkeypatch.setattr(fa.g, "llm_complete", broken)
    rid = c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid", "use_google": False}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}").json()
    assert r["state"] == "completed" and r["sources"]["ai_review"] == "error" and not any(i["source"] == "ai_review" for i in r["issues"])


def test_demo_mode_opens_both_tiers_without_sign_in(c, monkeypatch):  # noqa: F811
    import free_audit_routes as fa
    wire(monkeypatch)
    monkeypatch.setattr(fg, "_sessions", {})
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "SMTP_HOST": "smtp.test"})
    assert "demo" not in c.get("/api/free-audit/session").json()
    assert c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid"}).status_code == 401

    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "SMTP_HOST": "smtp.test", "AUDIT_DEMO": "1"})
    assert c.get("/api/free-audit/session").json()["demo"] is True
    monkeypatch.setattr(fa.onboard, "read_site", lambda site: ([{"url": "https://site.example.com/"}], {}, "site.example.com"))
    monkeypatch.setattr(fa.g, "llm_complete", lambda *a, **kw: {"text": json.dumps({"fields": {"name": "Site Co"}, "meta": {}})})
    assert c.post("/api/free-audit/details", json={"url": "site.example.com"}).json()["fields"]["name"] == "Site Co"
    rid = c.post("/api/free-audit", json={"url": "site.example.com", "tier": "free", "use_google": False,
                                           "credentials": {"bing": "a-key"},  # connections are full-audit only: ignored, not checked
                                           "details": {"competitors": "rival.com\n\n  other.com  "}}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}").json()
    assert r["state"] == "completed" and r["tier"] == "free"  # demo: no 1-1.5 hour hold, the report opens when the audit is done
    run = fa._site(rid)["runs"][rid]
    assert run["details"]["competitors"] == "rival.com\nother.com" and not run["notify"]  # one per line; no address, no email
    assert "authorized_sources" not in run

    # the site named no rivals: they are looked up on the live web instead
    def model(k, prov, msgs, *a, **kw):
        if kw.get("web_search"):
            return {"text": '{"competitors": ["https://www.rival.com/", "site.example.com", "google.com"]}'}
        return {"text": json.dumps({"fields": {"name": "Site Co", "competitors": []}, "meta": {}})}
    monkeypatch.setattr(fa.g, "llm_complete", model)
    d = c.post("/api/free-audit/details", json={"url": "site.example.com"}).json()
    assert d["fields"]["competitors"] == "rival.com" and d["meta"]["competitors"]["source"] == "Live web search"
    assert c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid", "use_google": False}).status_code == 200


def test_strict_paid_review_uses_connected_data_gives_full_fix_and_stays_private(c, monkeypatch):  # noqa: F811
    import time

    import free_audit_routes as fa
    wire(monkeypatch)
    monkeypatch.setattr(server, "env_keys", lambda: {**KEYS, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "cs",
                                                     "PAID_AUDIT_EMAILS": "owner@site.example.com"})
    monkeypatch.setattr(fg, "TRANSPORT", httpx.MockTransport(google_api([])))
    monkeypatch.setattr(fg, "_sessions", {"b1": {"token": "tok-secret", "email": "owner@site.example.com", "exp": time.time() + 600}})
    c.cookies.set(fg.COOKIE, "b1")
    monkeypatch.setattr(fa.onboard, "read_page", lambda u, n: ({"url": u, "title": "t", "text": "page text"}, [], ""))
    review = {"summary": "Weak.", "issues": [{
        "title": "Homepage title wastes the top search", "lens": "seo", "area": "click", "severity": "high",
        "found": "'dental implants' shows the site 1,000 times for 2 clicks", "steps": ["1. Rewrite the homepage title", "Put the search in the H1"],
        "example": "<title>Dental implants in Pune | Site Co</title>", "verify": "Clicks rise in Search Console within 4 weeks",
        "effort": "low", "urls": ["https://site.example.com/"]}]}
    prompts = []
    monkeypatch.setattr(fa.g, "llm_complete", lambda k, prov, msgs, *a, **kw: prompts.append(msgs) or {"text": json.dumps(review)})
    rid = c.post("/api/free-audit", json={"url": "site.example.com", "tier": "paid", "use_google": True}).json()["id"]
    assert "strict" in prompts[0][0]["content"] and "dental implants" in prompts[0][1]["content"]  # Search Console data is evidence
    ai = [i for i in c.get(f"/api/free-audit/{rid}").json()["issues"] if i["source"] == "ai_review"]
    assert ai[0]["how_to_fix"] == ("1. Rewrite the homepage title\n2. Put the search in the H1\n\n"
                                   "Example:\n<title>Dental implants in Pune | Site Co</title>\n\n"
                                   "Check it's fixed: Clicks rise in Search Console within 4 weeks")
    with TestClient(server.app) as other:  # someone else with the link never sees a review built on the owner's data
        r = other.get(f"/api/free-audit/{rid}").json()
        assert not any(i["source"] == "ai_review" for i in r["issues"]) and r["sources"]["ai_review"] == "skipped"
