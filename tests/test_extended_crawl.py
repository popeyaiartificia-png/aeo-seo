from datetime import date

from sqlalchemy import select

from sve import auth, jobs, parse, tenancy
from sve.integrations_models import Connection, MetricPoint, SyncRun
from sve.models import CrawlRun, Page


def test_microdata_nested_properties_itemref_and_rdfa_values():
    data = parse.extract(b'''<html><body>
    <div itemscope itemtype="https://schema.org/Organization" itemid="#org" itemref="extra">
      <span itemprop="name">Example workshop</span><a itemprop="url" href="/about">About</a>
      <div itemprop="address" itemscope itemtype="https://schema.org/PostalAddress"><span itemprop="streetAddress">42 Main Street</span></div>
    </div><span id="extra" itemprop="telephone" content="+15555555555"></span>
    <section vocab="https://schema.org/" typeof="LocalBusiness" resource="#shop">
      <h1 property="name">Example shop</h1><meta property="priceRange" content="$$"><a property="url" href="/shop">Shop</a>
    </section></body></html>''', "https://example.com/", {})
    org = data["microdata"][0]
    assert org["id"] == "https://example.com/#org"
    assert org["properties"]["url"] == ["https://example.com/about"]
    assert org["properties"]["telephone"] == ["+15555555555"]
    assert org["properties"]["address"][0]["properties"]["streetAddress"] == ["42 Main Street"]
    assert "streetAddress" not in org["properties"]
    shop = data["rdfa"][0]
    assert shop["properties"]["https://schema.org/name"] == [{"value": "Example shop"}]
    assert shop["properties"]["https://schema.org/priceRange"] == [{"value": "$$"}]


def test_inline_schema_cycles_and_bad_image_urls_are_bounded():
    data = parse.extract(b'''<div id="one" itemscope itemref="two absent"><span itemprop="name">One</span></div>
    <div id="two" itemprop="parent" itemscope itemref="one"><span itemprop="name">Two</span></div>
    <img src="http://[bad" alt="">''', "https://example.com/", {})
    assert data["inline_schema_errors"]
    assert data["images"][0]["decorative"]


def test_cross_format_conflicts_and_heading_review_keep_evidence():
    data = parse.extract(b'''<html><head><title>Real company</title><script type="application/ld+json">
      {"@type":"Organization","@id":"https://example.com/#org","name":"Invented company"}</script></head>
      <body><main><h1>Real company</h1><h3>Services</h3><div itemscope itemid="https://example.com/#org"
      itemtype="https://schema.org/Organization"><span itemprop="name">Real company</span></div></main></body></html>''',
      "https://example.com/", {})
    assert {i["kind"] for i in data["structured_review"]["issues"]} == {"same_identity_conflict", "literal_not_observed"}
    assert data["editorial_review"]["heading_level_jumps"] == [{"from": 1, "to": 3, "heading": "Services"}]
    assert data["editorial_review"]["title_shared_terms"] == ["company", "real"]


def test_connected_discovery_retains_provenance_and_respects_no_go_paths(db, make_user):
    from fixtures.sites import FixtureWeb, R, html

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://seed.test/", authorized=True,
                              profile={"excluded_paths": ["/private"], "audit_images": True})
    connection = Connection(tenant_id=tenant.id, site_id=site.id, provider="gsc", name="Fixture source", status="connected")
    db.add(connection)
    db.flush()
    sync = SyncRun(tenant_id=tenant.id, connection_id=connection.id, state="succeeded", idempotency_key="seed-fixture")
    db.add(sync)
    db.flush()
    for i, url in enumerate(["https://seed.test/hidden", "https://seed.test/private", "https://outside.test/no"]):
        db.add(MetricPoint(tenant_id=tenant.id, site_id=site.id, connection_id=connection.id, sync_run_id=sync.id,
            fingerprint=str(i), metric="clicks", value=1, unit="count", period_start=date.today(), period_end=date.today(),
            dimensions={"page": url}, source="fixture"))
    db.commit()
    run = tenancy.start_crawl(db, ctx, site)
    assert len(run.config["seed_urls"]) == 2
    assert all(s["source"] == f"connected:{connection.id}" and s["observed_at"] for s in run.config["seed_urls"])
    web = FixtureWeb({"seed.test": {"/robots.txt": R(body="User-agent: *\nAllow: /", ctype="text/plain"),
        "/sitemap.xml": R(body='<urlset><url><loc>https://seed.test/hidden</loc></url></urlset>', ctype="application/xml"),
        "/": html("Home", '<h1>Home</h1><img src="/img123.jpg"><img src="https://outside.test/secret.jpg">'),
        "/hidden": html("Hidden", '<h1>Hidden</h1><img src="/img123.jpg">'),
        "/img123.jpg": R(body=b"x" * 300_000, ctype="image/jpeg")}})
    fetcher = web.fetcher()
    try:
        while jobs.run_one(fetcher=fetcher):
            pass
    finally:
        fetcher.close()
    db.expire_all()
    pages = {p.url: p for p in db.scalars(select(Page).where(Page.run_id == run.id))}
    hidden = pages["https://seed.test/hidden"]
    assert "sitemap" in hidden.sources and f"connected:{connection.id}" in hidden.sources
    assert pages["https://seed.test/private"].fetch_state == "blocked_policy"
    assert not any("/private" in str(r) or "outside.test" in str(r) for r in web.requests)
    first_image = pages[site.start_url].data["images"][0]
    assert first_image["filename_review"] and len(first_image["diagnostics"]) == 3
    assert first_image["transfer"]["bytes_observed"] == 300_000
    assert first_image["transfer"]["large_transfer_guidance"]
    assert db.get(CrawlRun, run.id).stats["image_assets_sampled"] == 1
    assert db.get(CrawlRun, run.id).scorecard["coverage"]["blocked_policy"] == 1
    connection.revoked_at = auth.utcnow()
    db.commit()
    assert tenancy.start_crawl(db, ctx, site).config["seed_urls"] == []


def test_image_cap_and_robot_rejection():
    from fixtures.sites import FixtureWeb, R

    from sve.assets import inspect_images
    from sve.robots import parse as parse_robots

    web = FixtureWeb({"image.test": {"/one.jpg": R(body=b"123", ctype="image/jpeg")}})
    data = {"images": [{"src": f"https://image.test/{name}.jpg", "alt": "", "decorative": True}
                        for name in ["private", "one", "two"]]}
    fetcher = web.fetcher()
    try:
        used = inspect_images(data, fetcher, cache={}, allowed=lambda _: True,
                              robots=parse_robots("User-agent: *\nDisallow: /private"), token="ArtificiaBot",
                              remaining=1, sleep=lambda _: None, delay=0)
    finally:
        fetcher.close()
    assert used == 1
    assert data["images"][0]["transfer"]["state"] == "not_sampled"
    assert data["images"][1]["transfer"]["bytes_observed"] == 3
    assert data["images"][2]["transfer"]["reason"] == "image sample budget reached"


def test_page_evidence_browser_is_scoped_and_escaped(client, db, make_user, login):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://evidence.test", authorized=True)
    run = CrawlRun(tenant_id=tenant.id, site_id=site.id, state="completed")
    db.add(run)
    db.flush()
    page = Page(tenant_id=tenant.id, run_id=run.id, url=site.start_url, fetch_state="fetched", status_code=200,
                data=parse.extract(b'<h1>Evidence</h1><img src="/img1.jpg" alt="&lt;script&gt;bad&lt;/script&gt;">', site.start_url, {}))
    db.add(page)
    db.commit()
    login()
    response = client.get(f"/t/{tenant.id}/pages/{page.id}")
    assert response.status_code == 200 and "&lt;script&gt;bad&lt;/script&gt;" in response.text
    assert "<script>bad</script>" not in response.text
    _, other = make_user("other-evidence@example.com")
    assert client.get(f"/t/{other.id}/pages/{page.id}").status_code == 404


def test_readiness_checks_migrated_database_and_notifications(db, make_user, client):
    from sve import operations
    from sve.execution_models import Delivery

    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    assert client.get("/readyz").status_code == 200
    operations.create_incident(db, ctx, operations.IncidentIn(title="Local alert drill", severity="P2", impact="Synthetic alert routing check"))
    rows = list(db.scalars(select(Delivery).where(Delivery.tenant_id == tenant.id, Delivery.kind == "notification")))
    assert len(rows) == 1 and rows[0].payload["event"] == "incident"
