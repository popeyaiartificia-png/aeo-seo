"""Metadata templates, governed metadata proposals, platform exports, PHP overrides and migration planning."""

import json

import httpx
import pytest
from fixtures.sites import FixtureWeb, R, html
from test_integrations import http, setup_site

from sve import cms_automation as cms
from sve import execution
from sve import integrations as svc
from sve.errors import AppError


def test_render_and_rule_validation():
    v, missing = cms.render("{product_name} by {brand} | {site_name}", {"product_name": "Oak <b>Chair</b>", "brand": "", "site_name": "Acme"})
    assert v == "Oak Chair by | Acme" or v == "Oak Chair by | Acme".replace("by |", "by |")
    assert missing == ["brand"]
    assert cms.render("{title:5} - {site_name}", {"title": "Wonderful tiles", "site_name": "A"})[0] == "Wonde - A"
    assert len(cms.render("{d}", {"d": "word " * 100}, 155)[0]) <= 155
    with pytest.raises(AppError):
        cms.validate_rule({"resource": "media", "field": "seo_title", "template": "{title}"})
    with pytest.raises(AppError):
        cms.validate_rule({"resource": "posts", "field": "seo_title", "template": "no variables"})


def test_metadata_checks_and_matches():
    before = {"resource": "posts", "status": "publish", "meta": {"_yoast_wpseo_metadesc": ""}}
    ev = [{"reviewed_by": "u", "content_validated": True, "source": "s", "observed_at": "t"}]
    ok = execution.validate_change("metadata_update", before, {"meta": {"_yoast_wpseo_metadesc": "Good text"}}, ev)
    assert all(c["passed"] for c in ok), ok
    bad = execution.validate_change("metadata_update", before, {"meta": {"_yoast_wpseo_metadesc": "<script>"}, "content": "x"}, ev)
    assert {c["check"] for c in bad if not c["passed"]} >= {"supported_fields", "plain_text"}
    unexposed = execution.validate_change("metadata_update", {"resource": "posts", "meta": {}}, {"meta": {"rank_math_title": "T"}}, ev)
    assert not next(c for c in unexposed if c["check"] == "meta_exposed")["passed"]
    assert execution.matches({"meta": {"a": "1", "b": "2"}, "alt_text": "x"}, {"meta": {"a": "1"}, "alt_text": "x"})


def test_preview_and_apply_create_governed_proposals(db, make_user):
    ctx, site = setup_site(db, make_user)
    c = svc.create_connection(db, ctx, site.id, "wordpress", "WP", {"base_url": "https://example.com"},
                              {"username": "u", "application_password": "p"}, ["posts.read", "posts.write"])
    posts = [{"id": 1, "link": "https://example.com/a/", "title": {"raw": "Tile guide"}, "categories": [7], "meta": {"_yoast_wpseo_metadesc": ""}},
             {"id": 2, "link": "https://example.com/b/", "title": {"raw": "Grout tips"}, "categories": [7],
              "meta": {"_yoast_wpseo_metadesc": "Hand written"}}]

    def handler(req):
        return httpx.Response(200, json=[{"id": 7, "name": "Guides"}] if "categories" in req.url.path else posts)
    rule = {"resource": "posts", "field": "seo_description", "template": "{title} - read our {category} at {site_name}"}
    with http(handler) as h:
        pv = cms.preview_rule(db, ctx, site.id, c.id, rule, http=h)
        assert pv["summary"] == {"change": 1, "unchanged": 0, "skip_preserved": 1, "skip_missing_variables": 0}
        assert pv["rows"][0]["payload"] == {"meta": {"_yoast_wpseo_metadesc": "Tile guide - read our Guides at " + (site.name or site.domain)}}
        with pytest.raises(AppError, match="preview again"):
            cms.apply_rule(db, ctx, site.id, c.id, rule, "stale", "Checked sample", http=h)
        out = cms.apply_rule(db, ctx, site.id, c.id, rule, pv["preview_digest"], "Checked all rows", http=h)
    assert len(out["proposals"]) == 1 and out["canaries"] == 1


def test_platform_exports_and_php_overrides():
    items = [{"id": 1, "handle": "oak-chair", "url": "https://shop.example/products/oak-chair", "title": "Oak Chair", "seo_title": "",
              "variables": {"product_name": "Oak Chair", "brand": "Acme"}},
             {"id": 2, "handle": "pine", "title": "Pine", "seo_title": "Kept", "variables": {"product_name": "Pine"}}]
    rows = cms.plan_platform_metadata(items, "seo_title", "{product_name} by {brand} | {site_name}", "Shop")
    assert [r["action"] for r in rows] == ["change", "skip_preserved"]
    csv_text, _ = cms.export_file("shopify", rows)
    assert csv_text.splitlines() == ["Handle,SEO Title,SEO Description", "oak-chair,Oak Chair by Acme | Shop,"]
    php = cms.php_overrides([{"url": "https://e.com/about", "field": "seo_title", "proposed": "About 'us'"}])
    assert "'/about' => ['title' => 'About \\'us\\'']" in php and "htmlspecialchars" in php
    shop = {"data": {"products": {"nodes": [{"id": "gid://1", "handle": "h", "title": "T", "vendor": "V", "seo": {"title": None},
                                              "variants": {"nodes": [{"sku": "S1", "price": "9.00"}]}}]}}}
    with http(lambda req: httpx.Response(200, json=shop)) as h:
        got = cms.platform_items("shopify", {"shop": "acme.myshopify.com"}, "tok", h)
    assert got[0]["variables"]["sku"] == "S1"
    with pytest.raises(AppError):
        cms.platform_items("shopify", {"shop": "evil.example"}, "tok", None)


def test_migration_plan_and_verification():
    old = [{"url": "https://e.com/blog/tile-guide.html", "title": "Tile guide"}, {"url": "https://e.com/about", "title": "About"},
           {"url": "https://e.com/old-promo", "title": "Summer promo 2019"}, {"url": "https://e.com/x", "title": "Choosing grout colours"}]
    new = [{"url": "https://e.com/guides/tile-guide.html", "title": "Tile guide"}, {"url": "https://e.com/about", "title": "About"},
           {"url": "https://e.com/grout", "title": "Choosing grout colors"}]
    plan = cms.plan_migration(old, new)
    by = {m["old"]: m for m in plan["redirects"]}
    assert by["https://e.com/blog/tile-guide.html"]["method"] == "same_slug"
    assert by["https://e.com/x"]["method"] == "title_similarity" and "https://e.com/about" not in by
    assert [u["old"] for u in plan["unmatched"]] == ["https://e.com/old-promo"]
    web = FixtureWeb({"e.com": {"/x": R(301, "", {"location": "https://e.com/grout"}),
                                "/grout": html("Grout", "<main>g</main>", canonical="https://e.com/grout")}})
    res = cms.verify_migration([{"old": "https://e.com/x", "new": "https://e.com/grout"}], web.fetcher(), {"https://e.com/grout"})
    assert res["passed"] == 1, json.dumps(res["results"])
