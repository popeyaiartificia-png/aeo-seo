"""Backend checks for rank_routes. Run: python -m pytest test_rank.py -q
DataForSEO, Search Console, Google autocomplete and linking websites are all mocked: no network, no email sent."""

import growth_routes as g
import httpx
import pytest
import rank_routes as rr
import server
import sve_routes
from fastapi.testclient import TestClient

from sve.net import Fetcher

H = {"X-Company": "co1", "X-Project": "p1"}
KEYS = {"DATAFORSEO_LOGIN": "l", "DATAFORSEO_PASSWORD": "p", "GSC_SITE": "sc-domain:shop.example.com", "GSC_SERVICE_ACCOUNT": "{}"}


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS))
    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "workspace_state.json")
    monkeypatch.setattr(g, "STATE_FILE", tmp_path / "growth.json")
    monkeypatch.setattr(rr, "BACKLINK_DELAY_S", 0)
    return TestClient(server.app)


def serp(day_pos: dict):
    """Fake DataForSEO: SERP positions come from day_pos[keyword] = (our_pos, rival_pos, extra_own_url)."""
    calls = []

    def fake(k):
        def call(path, task):
            calls.append(path)
            if path.startswith("serp/"):
                mine, rival, extra = day_pos[task["keyword"]]
                items = [{"type": "featured_snippet", "url": "https://shop.example.com/a"}] if mine == 1 else []
                for pos in range(1, 21):
                    url = (f"https://shop.example.com/{task['keyword'].replace(' ', '-')}" if pos == mine
                           else "https://shop.example.com/other" if extra and pos == mine + 1
                           else "https://rival.com/x" if pos == rival else f"https://site{pos}.com/p")
                    items.append({"type": "organic", "rank_group": pos, "url": url, "title": "t"})
                items.append({"type": "people_also_ask"})
                return {"items": items}
            if path.startswith("dataforseo_labs/google/keyword_overview"):
                return {"items": [{"keyword": kw, "keyword_info": {"search_volume": 100 * (i + 1)}} for i, kw in enumerate(task["keywords"])]}
            raise AssertionError(path)

        return sve_routes.SimpleNamespace(config={"location_codes": {"US": "2840"}}), call

    return fake, calls


def test_tracking_history_widgets_alerts_reports(c, monkeypatch):
    pos = {"blue shoes": (3, 5, False), "red shoes": (8, 2, True)}
    fake, calls = serp(pos)
    monkeypatch.setattr(sve_routes, "_patch_dfs_secrets", fake)
    monkeypatch.setattr(server, "gsc_query", lambda k, s, e, d, row_limit=0: [
        {"keys": ["blue shoes"], "clicks": 12, "impressions": 340, "ctr": 0.035, "position": 3.2}])
    monkeypatch.setattr(server, "gpost", lambda k, url, body: (_ for _ in ()).throw(AssertionError("no inspection here")))

    r = c.post("/api/rank/projects", headers=H, json={"domain": "https://www.shop.example.com/", "competitors": ["rival.com"],
                                                       "keywords": ["blue shoes", "red shoes", "Blue Shoes"], "tags": ["shoes"]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["domain"] == "shop.example.com" and p["summary"]["keywords"] == 2  # duplicate (case) skipped
    pid = p["id"]

    # day 1
    r = c.post(f"/api/rank/projects/{pid}/refresh", headers=H, json={"wait": True})
    assert r.json()["state"] == "completed" and r.json()["checked"] == 2
    # day 2: move the clock, blue drops 3 -> 12 (leaves top 10), red improves 8 -> 4
    monkeypatch.setattr(rr, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: __import__("datetime").datetime(2030, 1, 2, tzinfo=tz))}))
    pos.update({"blue shoes": (12, 5, False), "red shoes": (4, 2, True)})
    c.post(f"/api/rank/projects/{pid}/refresh", headers=H, json={"wait": True})

    d = c.get(f"/api/rank/projects/{pid}", headers=H).json()
    rows = {row["keyword"]: row for row in d["rows"]}
    assert rows["blue shoes"]["change"] == -9 and rows["red shoes"]["change"] == 4
    assert rows["blue shoes"]["clicks"] == 12 and rows["red shoes"]["volume"] == 200
    assert rows["red shoes"]["competitors"] == {"rival.com": 2}
    w = d["widgets_data"]
    assert [x["keyword"] for x in w["improved"]] == ["red shoes"] and [x["keyword"] for x in w["declined"]] == ["blue shoes"]
    assert [x["keyword"] for x in w["cannibalization"]] == ["red shoes"]  # two of our URLs rank together
    assert any(f["feature"] == "people_also_ask" for f in w["features"])
    assert w["discovered"][0]["domain"].startswith("site") and all(x["domain"] != "rival.com" for x in w["discovered"])
    assert len(w["trend"]) == 2 and d["summary"]["visibility"]["rival.com"] > 0

    alerts = c.get("/api/alerts", headers=H).json()["alerts"]
    assert any("blue shoes" in a["message"] and "dropped from #3 to #12" in a["message"] for a in alerts)

    # notes, tags, keyword history
    kid = rows["blue shoes"]["id"]
    assert c.patch(f"/api/rank/projects/{pid}/keywords/{kid}", headers=H, json={"notes": "new page live", "tags": ["core"]}).json()["notes"]
    assert len(c.get(f"/api/rank/projects/{pid}/keywords/{kid}", headers=H).json()["history"]) == 2

    # custom reports
    csv_ = c.get(f"/api/rank/projects/{pid}/report?format=csv&fields=keyword,position,notes,bogus", headers=H)
    assert csv_.text.splitlines()[0] == "keyword,position,notes" and "new page live" in csv_.text
    pdf = c.get(f"/api/rank/projects/{pid}/report?format=pdf", headers=H)
    assert pdf.content.startswith(b"%PDF")

    # white-label email: no SMTP configured -> recorded only
    c.patch(f"/api/rank/projects/{pid}", headers=H, json={"branding": {"company": "Acme Agency", "primary_color": "#112233"}})
    res = c.post(f"/api/rank/projects/{pid}/email", headers=H, json={"to": ["client@example.com"]}).json()
    assert res["state"] == "queued_local"

    # live link shows current data, without workspace headers, and can be revoked
    tok = c.post(f"/api/rank/projects/{pid}/live", headers=H).json()["token"]
    page = c.get(f"/live/{tok}")
    assert page.status_code == 200 and "Acme Agency" in page.text and "red shoes" in page.text
    c.delete(f"/api/rank/live/{tok}", headers=H)
    assert c.get(f"/live/{tok}").status_code == 404

    # widget order
    order = c.patch(f"/api/rank/projects/{pid}", headers=H, json={"widgets": ["declined", "improved"]}).json()["widgets"]
    assert order[:2] == ["declined", "improved"] and len(order) == len(rr.WIDGETS)

    # tenant isolation
    assert c.get("/api/rank/projects", headers={"X-Company": "co2", "X-Project": "p9"}).json()["projects"] == []

    # scheduler runs a rank refresh
    s = c.post("/api/schedules", headers=H, json={"kind": "rank", "target": pid, "every_hours": 24}).json()
    out = c.post(f"/api/schedules/{s['id']}/run", headers=H).json()["results"][0]
    assert out["state"] == "ok" and "2/2" in out["detail"]


def test_clusters_and_research(c, monkeypatch):
    cl = rr.cluster_keywords(["running shoes for men", "men running shoes", "best pizza near me", "pizza near me"])
    assert sorted(len(x["keywords"]) for x in cl) == [2, 2]
    by_serp = rr.cluster_keywords(["a", "b", "c"], {"a": list("123456"), "b": list("12399"), "c": list("xyz")})
    assert [x["keywords"] for x in by_serp][0] == ["a", "b"] and by_serp[0]["method"] == "serp"

    def fake_get(url, params=None, timeout=0):
        return httpx.Response(200, json=[params["q"], [params["q"] + " sale", "how to clean shoes"]])

    monkeypatch.setattr(rr.httpx, "get", fake_get)
    fake, _ = serp({})
    monkeypatch.setattr(sve_routes, "_patch_dfs_secrets", fake)
    r = c.post("/api/rank/research", headers=H, json={"seed": "shoes", "deep": True}).json()
    kws = {i["keyword"]: i for i in r["ideas"]}
    assert "shoes sale" in kws and kws["how to clean shoes"]["question"] and r["volume_source"] == "DataForSEO"
    assert r["clusters"]


def test_backlink_monitoring(c, monkeypatch):
    pages = {"/good": '<a href="https://shop.example.com/" rel="nofollow">Shop</a>', "/gone": "<p>no links</p>"}
    state = {"follow": True}

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        body = pages.get(req.url.path)
        if req.url.path == "/good" and state["follow"]:
            body = '<a href="https://shop.example.com/">Best shop</a>'
        return httpx.Response(200, text=body, headers={"content-type": "text/html"}) if body else httpx.Response(404)

    monkeypatch.setattr(g, "_fetcher", lambda: Fetcher(g.UA, resolver=lambda h, p: ["93.184.216.34"], transport=httpx.MockTransport(handler)))
    lines = ("https://blog.test/good https://shop.example.com/ Best shop\nhttps://blog.test/gone shop.example.com\n"
             "https://blog.test/private shop.example.com\nhttps://blog.test/missing shop.example.com\nnot-a-url x")
    assert c.post("/api/rank/backlinks", headers=H, json={"links": lines}).json()["added"] == 4
    r = c.post("/api/rank/backlinks/check", headers=H, json={}).json()
    assert r["by_status"] == {"live": 1, "lost": 1, "blocked": 1, "source_error": 1}
    state["follow"] = False  # the site owner switched the link to nofollow
    r = c.post("/api/rank/backlinks/check", headers=H, json={}).json()
    assert any("nofollow" in m for m in r["changes"])
    assert any("nofollow" in a["message"] for a in c.get("/api/alerts", headers=H).json()["alerts"])


def test_index_monitoring_and_feedback(c, monkeypatch):
    verdicts = {"https://shop.example.com/": "PASS", "https://shop.example.com/b": "PASS"}

    def gpost(k, url, body):
        v = verdicts[body["inspectionUrl"]]
        return {"inspectionResult": {"indexStatusResult": {"verdict": v, "coverageState": "Submitted and indexed" if v == "PASS"
                                                            else "Crawled - currently not indexed"}}}

    monkeypatch.setattr(server, "gpost", gpost)
    assert c.post("/api/rank/index", headers=H, json={"urls": list(verdicts)}).json()["added"] == 2
    assert c.post("/api/rank/index/check", headers=H).json()["checked"] == 2
    verdicts["https://shop.example.com/b"] = "NEUTRAL"
    r = c.post("/api/rank/index/check", headers=H).json()
    assert r["changes"] == ["Page dropped out of Google's index: https://shop.example.com/b (Crawled - currently not indexed)"]
    assert c.get("/api/rank/index", headers=H).json()["by_coverage"]["Submitted and indexed"] == 1

    assert c.post("/api/feedback", headers=H, json={"message": "Export button does nothing", "page": "rank"}).json()["status"] == "open"
    assert len(c.get("/api/feedback", headers=H).json()["items"]) == 1
