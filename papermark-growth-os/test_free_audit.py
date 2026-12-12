"""Free audit without Google, plus the pure report rules. Run: ..\\.venv\\Scripts\\python -m pytest test_free_audit.py -q
Mocked site and PageSpeed: no network."""
from types import SimpleNamespace

import free_audit_report as rpt
import free_audit_routes as fa
import free_audit_sources as providers
import growth_routes as g
import httpx
import pytest
from fastapi.testclient import TestClient
from test_growth import SITE, c, site_handler  # noqa: F401  (c is the shared fixture)

from sve.net import Fetcher
from sve.rules import RULES

PSI = {"scores": {"performance": 42, "seo": 90},
       "lab": {"largest-contentful-paint": 5200, "cumulative-layout-shift": 0.05, "total-blocking-time": 300},
       "field": {}, "opportunities": [{"title": "Reduce unused JS", "display": "1.2 s"}]}


def inline(target, args=(), **kw):
    return SimpleNamespace(start=lambda: target(*args))


def wire(monkeypatch):
    """Run the crawl and the extras inline against the mocked site."""
    monkeypatch.setattr(g, "_fetcher", lambda: Fetcher(g.UA, resolver=lambda h, p: ["93.184.216.34"], transport=httpx.MockTransport(site_handler)))
    monkeypatch.setattr(g, "threading", SimpleNamespace(Thread=inline))  # only growth_routes' crawl thread; thread pools stay real
    monkeypatch.setattr(fa, "_spawn", lambda fn, *a: fn(*a))
    monkeypatch.setattr(fa, "_hits", {})
    monkeypatch.setattr(fa.aeo_routes, "psi", lambda req, url, strategy: PSI)
    SITE["title_b"] = ""


def test_every_rule_has_a_plain_headline_and_area():
    assert set(rpt.PLAIN) == set(RULES)
    assert all(r.category in rpt.AREA_OF for r in RULES.values())


@pytest.mark.parametrize("score,letter", [(None, "?"), (95, "A"), (75, "B"), (60, "C"), (40, "D"), (39.9, "F")])
def test_grade(score, letter):
    assert rpt.grade(score) == letter


def test_strict_scoring_penalizes_verified_findings_only():
    issues = [
        {"severity": severity, "sitewide": False, "pages_affected": n}
        for severity, n in (("low", 2), ("low", 1), ("low", 1), ("info", 4))
    ]
    legacy = rpt.pillars(issues, 21, None, None, None)
    assert rpt.overall(legacy) == 98 and "technical_deduction" not in issues[0]

    strict = rpt.pillars(issues, 21, None, None, None, strict=True, html_pages=21)
    assert rpt.overall(strict) == 91
    assert [i["technical_deduction"] for i in issues] == [3.1, 3.05, 3.05, 0]
    assert sum(p["score"] is not None for p in strict) == 1
    assert rpt.overall(rpt.pillars([], 1, None, None, None, strict=True, html_pages=0)) is None
    assert rpt.overall(rpt.pillars([], 1, None, None, None, strict=True, html_pages=1)) == 100


def test_check_without_google(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)
    assert c.get("/audit").text.startswith("<!DOCTYPE html>")
    assert c.get("/api/free-audit/session").json() == {"signed_in": False, "google_available": False, "speed_key_needed": True}
    rid = c.post("/api/free-audit", json={"url": "site.example.com"}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}").json()
    assert r["state"] == "completed" and r["private"] is False and r["search_console"] is None
    assert r["sources"]["search_console"] == "skipped" and r["sources"]["speed"] == "ok"
    p = {x["key"]: x for x in r["pillars"]}
    assert r["coverage"]["html_pages"] > 0 and p["technical"]["formula"] == rpt.STRICT_FORMULA
    assert p["technical"]["score"] is not None and p["speed"]["score"] == 42 and p["indexing"]["score"] is None
    assert r["score"] == round((p["technical"]["score"] * 30 + 42 * 15) / 45)  # unmeasured areas are left out, not zeroed
    rules = {i["rule"] for i in r["issues"]}
    assert {"ONP-001", "PSI-LCP", "PSI-TBT"} <= rules and "PSI-CLS" not in rules
    assert len(rules) == len(r["issues"])  # one card per problem
    assert [rpt.sev_rank(i["severity"]) for i in r["issues"]] == sorted(rpt.sev_rank(i["severity"]) for i in r["issues"])
    assert any(i["source"] == "pagespeed" for i in r["insights"]) and r["insights"][-1]["source"] == "crawl"
    assert {a["key"] for a in r["areas"]} == set(rpt.AREAS)

    assert c.get("/api/free-audit/RUN-nope").status_code == 404
    for _ in range(fa.PER_IP_PER_HOUR - 1):
        c.post("/api/free-audit", json={"url": "site.example.com"})
    assert c.post("/api/free-audit", json={"url": "site.example.com"}).status_code == 429


def test_speed_failure_is_not_shown_raw(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)

    def quota(req, url, strategy):
        raise fa.HTTPException(502, "PageSpeed HTTP 429: Quota exceeded for project_number:123")
    monkeypatch.setattr(fa.aeo_routes, "psi", quota)
    rid = c.post("/api/free-audit", json={"url": "site.example.com"}).json()["id"]
    r = c.get(f"/api/free-audit/{rid}")
    assert r.status_code == 200 and "project_number" not in r.text and r.json()["sources"]["speed"] == "error"


def test_provider_report_is_private_stable_and_verifiable(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)

    def endpoint(request):
        method = request.url.path.rsplit("/", 1)[-1]
        assert request.url.params["apikey"] == "provided-key"
        rows = {
            "GetUserSites": [{"Url": "https://site.example.com/", "IsVerified": True}],
            "GetCrawlIssues": [{"Url": "https://site.example.com/b", "Issues": 4}],
            "GetCrawlStats": [{"Date": "/Date(1700000000000)/", "InIndex": 8}],
            "GetRankAndTrafficStats": [{"Date": "/Date(1700000000000)/", "Clicks": 3, "Impressions": 40}],
        }
        return httpx.Response(200, json={"d": rows[method]})

    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(endpoint))
    start = c.post("/api/free-audit", json={"url": "site.example.com", "credentials": {"bing": "provided-key"}})
    assert start.status_code == 200
    path = f"/api/free-audit/{start.json()['id']}"
    response = c.get(path)
    assert response.headers["Cache-Control"] == "private, no-store"
    report = response.json()
    assert report["private"] and report["bing"]["in_index"] == 8
    assert "BING-4XX" in {i["rule"] for i in report["issues"]}
    assert "provided-key" not in g.STATE_FILE.read_text(encoding="utf-8")
    prov = {p["source"]: p for p in report["provenance"]}
    assert prov["bing"]["method"] == "key" and prov["bing"]["property"] == "https://site.example.com/" and prov["bing"]["at"]
    assert prov["crawl"]["method"] == "public" and "search_console" not in prov
    assert any(i["source"] == "bing" and "40 times" in i["text"] for i in report["insights"])
    signature = report.pop("signature")
    for field in ("signed_in", "google_available", "has_google_data", "signature_alg"):
        report.pop(field)
    body = {"signature": signature, "report_data": report}
    assert c.post(path + "/verify", json=body).json()["verified"]
    assert not c.post(path + "/verify", json={**body, "report_data": {**report, "score": -1}}).json()["verified"]

    with TestClient(c.app) as other:
        public = other.get(path).json()
        assert public["bing"] is None and "bing" not in public["sources"] and not public["private"]
        assert not other.post(path + "/verify", json=body).json()["verified"]
        assert other.get(f"/api/audit/runs/{start.json()['id']}", headers={"x-company": "free", "x-project": "audit"}).status_code == 404
    SITE["title_b"] = "A useful title for the second page"
    assert c.post("/api/free-audit", json={"url": "site.example.com"}).status_code == 200
    assert c.post(path + "/verify", json=body).json()["verified"]
    assert c.delete(path + "/sources").status_code == 200
    assert not c.post(path + "/verify", json=body).json()["verified"]


def test_rejected_key_does_not_start_crawl(c, monkeypatch):  # noqa: F811
    wire(monkeypatch)
    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(lambda req: httpx.Response(401, text="private-key")))
    r = c.post("/api/free-audit", json={"url": "site.example.com", "credentials": {"bing": "private-key"}})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "bing" and "private-key" not in r.text
    assert not g._read(fa.KEY)["sites"]
    assert c.post("/api/free-audit", json={"url": "site.example.com"}).status_code == 200  # a bad key didn't use up an audit
    for _ in range(fa.KEY_CHECKS_PER_HOUR):
        c.post("/api/free-audit", json={"url": "site.example.com", "credentials": {"bing": "private-key"}})
    assert c.post("/api/free-audit", json={"url": "site.example.com", "credentials": {"bing": "k"}}).status_code == 429


@pytest.mark.parametrize("provider", ["ahrefs", "semrush"])
def test_backlink_provider_and_keyed_speed(c, monkeypatch, provider):  # noqa: F811
    wire(monkeypatch)

    def endpoint(request):
        if provider == "semrush":
            assert request.url.params["key"] == "backlink-key"
            return httpx.Response(200, text="100" if request.url.path.endswith(".html") else "ascore;total;domains_num\n50;25;7\n")
        assert request.headers["Authorization"] == "Bearer backlink-key"
        rows = {
            "domain-rating": {"domain_rating": {"domain_rating": 50}},
            "backlinks-stats": {"metrics": {"live": 25, "live_refdomains": 7}},
            "broken-backlinks": {"backlinks": [{"url_from": "https://other.example/", "url_to": "https://site.example.com/b"}]},
        }
        return httpx.Response(200, json=rows[request.url.path.rsplit("/", 1)[-1]])

    def speed(url, strategy, key):
        assert (url, strategy, key) == ("https://site.example.com/", "mobile", "speed-key")
        return PSI

    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(endpoint))
    monkeypatch.setattr(fa.aeo_routes, "fetch_psi", speed)
    r = c.post("/api/free-audit", json={"url": "site.example.com", "credentials": {provider: "backlink-key", "pagespeed": "speed-key"}})
    report = c.get(f"/api/free-audit/{r.json()['id']}").json()
    assert report["backlinks"]["refdomains"] == 7 and report["backlinks"]["authority"] == 50
    assert report["speed"]["score"] == 42 and report["sources"]["speed"] == "ok"
    assert any(i["rule"] == "AHREFS-BROKEN" for i in report["issues"]) == (provider == "ahrefs")
    assert next(p for p in report["pillars"] if p["key"] == "authority")["score"] == 100
    prov = {p["source"]: p["method"] for p in report["provenance"]}
    assert prov[provider] == "key" and prov["pagespeed"] == "key"
    assert not {"backlink-key", "speed-key"} & set(g.STATE_FILE.read_text(encoding="utf-8").split('"'))


def test_speed_summary_ratings():
    s = rpt.speed_summary(PSI)
    assert [m["rating"] for m in s["metrics"]] == ["poor", "good", "needs work", None]
    assert [i["rule"] for i in rpt._speed_issues(s, "https://x/")] == ["PSI-LCP", "PSI-TBT"]


def test_group_by_rule_merges_per_url_findings_and_adds_traffic():
    f = lambda u, sev, prio: {"fingerprint": u, "rule_id": "SEC-002", "severity": sev, "category": "security", "title": "t",  # noqa: E731
                              "target": u, "affected_urls": [u], "affected_count": 1, "observation": "Mixed content.",
                              "recommendation": "r", "effort": "low", "priority": prio}
    [i] = rpt.group_by_rule([f("https://a/1", "medium", 1), f("https://a/2", "high", 5), f("https://a/1", "medium", 1)],
                            clicks={"/1": 7, "/2": 3}, sessions={"/2": 11})
    assert i["severity"] == "high" and i["pages_affected"] == 2 and "more page" in i["what_we_found"]
    assert i["sample_urls"] == ["https://a/2", "https://a/1"] and i["traffic"] == {"clicks": 10, "sessions": 11}


def test_opportunity_and_visibility_maths():
    q = lambda k, imp, ctr, pos: {"keys": [k], "impressions": imp, "ctr": ctr, "position": pos, "clicks": imp * ctr}  # noqa: E731
    gsc = rpt.gsc_summary({"clicks": 50, "impressions": 2000, "ctr": 0.025, "position": 6.0}, [],
                          [q("low", 1000, 0.01, 1.2), q("near", 1000, 0.0, 13.0)], [], [], "https://x/")
    assert gsc["page1_share"] == 50.0 and [x["query"] for x in gsc["low_ctr"]] == ["low"]
    opp = rpt.opportunity(gsc)
    assert opp["from_ctr"] == round(1000 * (31.7 - 1) / 100) and opp["from_near"] == 31 and opp["current"] == 50
    vis = next(p for p in rpt.pillars([], 10, gsc, None, None) if p["key"] == "visibility")
    assert vis["score"] == round(50 * 2.5 / 6.2 + 25)  # half CTR vs typical at position 6, half page-1 share


def test_ai_content_score():
    from sve import ai_content as ai
    human = ("We fixed Mr Rao's leaking bathroom on Tuesday. It took two hours. The old grout had cracked along the tub, "
             "so water got behind the tiles and soaked the plaster. We cut it out, dried the wall overnight with a fan "
             "and regrouted with epoxy. Cost: Rs 4,200 including materials. Small job. ") * 6
    bot = ("In today's fast-paced world, our cutting-edge solutions seamlessly elevate your experience. "
           "Whether you're a business or an individual, we unlock the power of innovation — and foster growth. "
           "Furthermore, our holistic approach plays a crucial role in your journey. Moreover, we delve into every detail. ") * 6
    page = lambda u, t: SimpleNamespace(url=u, status=200, data={"ai_signals": ai.page_signals(t)})
    assert ai.page_signals("too short") is None
    low, high = ai.site([page("/h", human)]), ai.site([page("/b", bot)])
    assert low["risk"] == "low" and high["risk"] == "high" and high["score"] > low["score"] + 40, (low["score"], high["score"])
    assert ai.site([])["score"] is None
    teaser = rpt.ai_teaser(high)
    assert "solutions" not in teaser and teaser["problems"]  # fixes are the paid product
