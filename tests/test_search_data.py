"""Licensed search data adapters, local grid geometry, directory listing checks and content decay."""

import json
import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fixtures.sites import FixtureWeb, R, html
from test_integrations import http, setup_site

from sve import integrations as svc
from sve import search_data as sd
from sve.errors import AppError
from sve.integrations_models import MetricPoint, SyncRun


def dfs_conn(**config):
    tid = uuid.uuid4()
    return SimpleNamespace(id=uuid.uuid4(), tenant_id=tid, provider="dataforseo", config={"location_codes": {"US": "2840"}, **config},
                           credentials_enc=svc.encrypt_credentials(tid, {"login": "l", "password": "p"}))


def dfs_reply(result):
    return httpx.Response(200, json={"tasks": [{"status_code": 20000, "result": [result]}]})


def test_keywords_serp_competitors_and_backlinks():
    seen = []
    answers = {
        "keyword_suggestions": {"seed_keyword_data": {"keyword_info": {"search_volume": 900}}, "items": [
            {"keyword": "tile grout", "keyword_info": {"search_volume": 100, "cpc": 1.2}, "keyword_properties": {"keyword_difficulty": 20},
             "search_intent_info": {"main_intent": "informational"}}]},
        "organic": {"items": [{"type": "featured_snippet"}, {"type": "organic", "rank_group": 1, "url": "https://rival.example/a"},
                              {"type": "organic", "rank_group": 2, "rank_absolute": 3, "url": "https://www.acme.example/tiles"}]},
        "competitors_domain": {"items": [{"domain": "acme.example"}, {"domain": "rival.example", "intersections": 40, "avg_position": 6.5}]},
        "summary": {"backlinks": 120, "referring_domains": 30, "rank": 210},
        "backlinks/live": {"items": [{"url_from": "https://blog.example/p", "url_to": "https://acme.example/", "dofollow": True}]},
    }

    def handler(req):
        seen.append(req)
        assert req.headers["authorization"].startswith("Basic ")
        return dfs_reply(next(v for k, v in answers.items() if k in req.url.path))
    c = dfs_conn()
    with http(handler) as h:
        kw = sd.keyword_ideas(c, "tiles", "us", "en", h)
        serp = sd.serp_check(c, "bathroom tiles", "acme.example", "US", "en", "mobile", h)
        comp = sd.competitors(c, "acme.example", "US", "en", h)
        links = sd.backlinks(c, "https://acme.example/", h)
    assert [k["keyword"] for k in kw["keywords"]] == ["tiles", "tile grout"] and kw["keywords"][1]["difficulty"] == 20
    assert json.loads(seen[0].content)[0]["location_code"] == 2840
    assert serp["position"] == 2 and serp["serp_features"] == ["featured_snippet"] and json.loads(seen[1].content)[0]["device"] == "mobile"
    assert comp["competitors"] == [{"domain": "rival.example", "shared_keywords": 40, "avg_position": 6.5, "estimated_traffic": None}]
    assert links["summary"]["referring_domains"] == 30 and links["backlinks"][0]["source_url"] == "https://blog.example/p"
    with pytest.raises(AppError, match="location code"):
        sd.keyword_ideas(c, "x", "DE", "de", h)
    with http(lambda _: httpx.Response(200, json={"tasks": [{"status_code": 40501, "status_message": "Invalid"}]})) as h:
        with pytest.raises(AppError, match="40501"):
            sd.keyword_ideas(c, "x", "US", "en", h)


def test_local_grid_geometry_and_ranks():
    pts = sd.grid_points(51.5, -0.12, 3, 1.0)
    assert len(pts) == 9 and pts[4] == (51.5, -0.12) and pts[0][0] > pts[8][0] and pts[0][1] < pts[8][1]
    with pytest.raises(AppError):
        sd.grid_points(0, 0, 4, 1)
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)[0]["location_coordinate"])
        items = [{"title": "Other", "rank_group": 1}, {"title": "Acme Tiles", "rank_group": 2}] if len(calls) % 2 else []
        return dfs_reply({"items": items})
    with http(handler) as h:
        out = sd.local_rank_grid(dfs_conn(), "tile shop", "acme tiles", 51.5, -0.12, 3, 1.0, "en", "mobile", h)
    assert out["found_in"] == "5/9" and out["average_rank_where_found"] == 2 and calls[4].endswith(",14z")


def test_unlinked_mentions_and_listing_checks():
    web = FixtureWeb({
        "news.example": {"/a": html("News", "<main><p>Acme Tiles opened a store.</p></main>"),
                         "/b": html("News", '<main><p>Acme Tiles <a href="https://acme.example/">site</a></p></main>'),
                         "/robots.txt": R(body="User-agent: *\nAllow: /\n", ctype="text/plain")},
        "dir.example": {"/acme": html("Acme", "<main>Acme Tiles · 12 High Street, London · +44 20 7946 0958</main>"),
                        "/private": html("x", "x"), "/robots.txt": R(body="User-agent: *\nDisallow: /private\n", ctype="text/plain")},
    })
    f = web.fetcher()
    reply = {"items": [{"url": "https://news.example/a"}, {"url": "https://news.example/b"}, {"url": "https://acme.example/own"}]}
    with http(lambda _: dfs_reply(reply)) as h:
        out = sd.unlinked_mentions(dfs_conn(), "Acme Tiles", ["acme.example"], h, f)
    assert [u["url"] for u in out["unlinked"]] == ["https://news.example/a"] and len(out["all_checked"]) == 2
    canonical = {"name": "Acme Tiles", "telephone": "020 7946 0958", "address": "12 High Street, London"}
    ok = sd.check_listing("https://dir.example/acme", canonical, f)
    assert ok["consistent"] and ok["found"] == {"name": True, "telephone": True, "address": True}
    assert sd.check_listing("https://dir.example/acme", {**canonical, "telephone": "020 1111 2222"}, f)["found"]["telephone"] is False
    assert sd.check_listing("https://dir.example/private", canonical, f)["state"] == "blocked_robots"


def test_content_decay_from_search_console_points(db, make_user):
    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "gsc", "GSC", {"property": "sc-domain:example.com"}, {"access_token": "t"}, [])
    run = SyncRun(tenant_id=ctx.tenant.id, connection_id=c.id, idempotency_key="k", state="succeeded")
    db.add(run)
    db.flush()
    end = date(2026, 11, 28)

    def point(page, day, clicks):
        db.add(MetricPoint(tenant_id=ctx.tenant.id, site_id=site.id, connection_id=c.id, sync_run_id=run.id, fingerprint=uuid.uuid4().hex,
                           metric="gsc.clicks", value=clicks, unit="count", period_start=day, period_end=day, dimensions={"page": page},
                           source="test"))
    for i in range(28):
        point("https://example.com/decaying", end - timedelta(days=28 + i), 5)   # previous window: 140 clicks
        point("https://example.com/decaying", end - timedelta(days=i), 1)        # current window: 28 clicks
        point("https://example.com/stable", end - timedelta(days=28 + i), 3)
        point("https://example.com/stable", end - timedelta(days=i), 3)
    db.commit()
    out = sd.content_decay(db, ctx, site.id)
    assert [p["page"] for p in out["pages"]] == ["https://example.com/decaying"] and out["pages"][0]["change"] == -0.8


def test_plagiarism_requires_operator_key(monkeypatch):
    monkeypatch.delenv("SVE_COPYSCAPE_USER", raising=False)
    with pytest.raises(AppError, match="COPYSCAPE"):
        sd.plagiarism_check("word " * 20, None)
    monkeypatch.setenv("SVE_COPYSCAPE_USER", "u")
    monkeypatch.setenv("SVE_COPYSCAPE_KEY", "k")
    with http(lambda _: httpx.Response(200, json={"querywords": 20, "cost": 0.03, "result": [
            {"url": "https://copy.example/", "minwordsmatched": 18, "percentmatched": 90}]})) as h:
        out = sd.plagiarism_check("word " * 20, h)
    assert out["matches"][0]["words_matched"] == 18 and out["cost_usd"] == 0.03
