"""Run: ..\\.venv\\Scripts\\python -m pytest test_server.py -q   (no real API calls)"""
import json

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import server

H = {"X-Company": "co1", "X-Project": "p1"}


def test_all(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    c = TestClient(server.app)

    # keys: save at company + project level, project overrides, values masked, empty deletes
    c.post("/api/keys", json={"level": "company", "keys": {"SEMRUSH_KEY": "company-key-1111"}}, headers=H)
    c.post("/api/keys", json={"level": "project", "keys": {"SEMRUSH_KEY": "project-key-2222", "GSC_SITE": "sc-domain:x.com.au"}}, headers=H)
    st = c.get("/api/keys/status", headers=H).json()
    assert st["company"]["SEMRUSH_KEY"] == "…1111" and st["project"]["SEMRUSH_KEY"] == "…2222"
    assert st["project"]["GSC_SITE"] == "sc-domain:x.com.au"
    assert server.keys_for(type("R", (), {"headers": {"x-company": "co1", "x-project": "p1"}})())["SEMRUSH_KEY"] == "project-key-2222"
    c.post("/api/keys", json={"level": "project", "keys": {"SEMRUSH_KEY": ""}}, headers=H)
    assert "SEMRUSH_KEY" not in c.get("/api/keys/status", headers=H).json()["project"]

    # semrush: AU database + CSV parsing
    seen = {}
    def fake_get(url, params=None, **kw):
        seen.update(params or {})
        return httpx.Response(200, text="Keyword;Position;Previous Position;Url;Search Volume\ndentist sydney;3;5;https://x.com.au/;9900\n")
    monkeypatch.setattr(server.httpx, "get", fake_get)
    rows = c.get("/api/positions?target=x.com.au&provider=semrush", headers=H).json()["rows"]
    assert seen["database"] == "au" and seen["key"] == "company-key-1111"
    assert rows == [{"keyword": "dentist sydney", "position": 3.0, "previous": 5.0, "url": "https://x.com.au/", "volume": 9900.0}]

    # semrush refdomains: newest first, unix first_seen → ISO date (competitor watch "new backlinks")
    monkeypatch.setattr(server.httpx, "get", lambda url, params=None, **kw: (seen.update(params), httpx.Response(200, text="domain_ascore;domain;first_seen\n41;blog.y.com;1765411200\n"))[1])
    rows = c.get("/api/backlinks/refdomains?target=x.com.au&provider=semrush&newest=1", headers=H).json()["rows"]
    assert seen["display_sort"] == "first_seen_desc" and rows[0]["domain"] == "blog.y.com" and rows[0]["first_seen"].startswith("2025-12-1")

    # GSC: JWT signing, AU country filter, current vs previous merge
    pk = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    c.post("/api/keys", json={"level": "project", "keys": {"GSC_SERVICE_ACCOUNT": json.dumps({"client_email": "a@b", "private_key": pk})}}, headers=H)
    bodies = []
    def fake_post(url, data=None, json=None, **kw):
        if "oauth2" in url:
            return httpx.Response(200, json={"access_token": "t"})
        bodies.append(json)
        cur = len(bodies) == 1
        return httpx.Response(200, json={"rows": [{"keys": ["dentist"], "clicks": 10 if cur else 4, "impressions": 100, "ctr": 0.1, "position": 2.5 if cur else 6}]})
    monkeypatch.setattr(server.httpx, "post", fake_post)
    j = c.get("/api/gsc/compare?dimension=query&days=28", headers=H).json()
    assert bodies[0]["dimensionFilterGroups"][0]["filters"][0] == {"dimension": "country", "expression": "aus"}
    assert j["rows"][0] == {"key": "dentist", "clicks": 10, "clicks_prev": 4, "impressions": 100, "impressions_prev": 100,
                            "position": 2.5, "position_prev": 6, "ctr": 10.0, "ctr_prev": 10.0}
    # country breakdown must not be filtered to AU
    c.get("/api/gsc/compare?dimension=country&days=28", headers=H)
    assert "dimensionFilterGroups" not in bodies[-1]


def test_project_keys_are_per_company_and_ids_stay_unique(tmp_path, monkeypatch):
    """Audit 2026-12-15 N2 + N3: two companies with the same project id never share keys; saves can't add duplicate ids."""
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "root.json")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    c = TestClient(server.app)
    a, b = {"X-Company": "AG1", "X-Project": "P1002"}, {"X-Company": "AG9", "X-Project": "P1002"}

    # old store: keys under the bare project id, which only AG1 uses; an id two companies use goes to both
    root = {"savedAt": 1, "agencies": [{"id": "AG1", "projects": [{"id": "P1002"}, {"id": "P7"}]}, {"id": "AG9", "projects": [{"id": "P7"}]}]}
    (tmp_path / "root.json").write_text(json.dumps(root))
    (tmp_path / "keys.json").write_text(json.dumps({"company": {}, "project": {"P1002": {"SEMRUSH_KEY": "old-1111"}, "P7": {"AHREFS_KEY": "x-7777"}}}))
    assert c.get("/api/keys/status", headers=a).json()["project"] == {"SEMRUSH_KEY": "…1111"}
    assert c.get("/api/keys/status", headers=b).json()["project"] == {}
    assert sorted(server.store()["project"]) == ["AG1::P1002", "AG1::P7", "AG9::P7"]

    c.post("/api/keys", json={"level": "project", "keys": {"AHREFS_KEY": "other-co-abcd"}}, headers=b)
    assert "AHREFS_KEY" not in c.get("/api/keys/status", headers=a).json()["project"]
    assert server.keys_for(type("R", (), {"headers": {"x-company": "AG9", "x-project": "P1002"}})())["AHREFS_KEY"] == "other-co-abcd"

    # a save that adds a duplicate company or project id is refused; the stored copy stays as it was
    dup_co = {**root, "savedAt": 2, "agencies": root["agencies"] + [{"id": "AG1", "projects": [{"id": "P5"}]}]}
    dup_pr = {**root, "savedAt": 2, "agencies": [{"id": "AG1", "projects": [{"id": "P1002"}, {"id": "P1002"}]}, root["agencies"][1]]}
    assert c.post("/api/state", json=dup_co).status_code == 422
    assert c.get("/api/state").json()["root"] == root
    assert c.post("/api/state", json=dup_pr).status_code == 200  # projects merge by id, so the second copy can't be stored
    assert [p["id"] for p in c.get("/api/state").json()["root"]["agencies"][0]["projects"]] == ["P1002", "P7"]
    # a duplicate already in the stored copy doesn't block saving everything else
    (tmp_path / "root.json").write_text(json.dumps(dup_co))
    assert c.post("/api/state", json=dup_co).status_code == 200


def test_free_audit_lead_page_only_by_its_random_slug(tmp_path, monkeypatch):
    """Audit C3: the public lead page takes leads only for a workspace's random slug; guesses never write or create anything."""
    import sve_routes

    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "gov.json")
    crawled = []
    page = type("Page", (), {"status": 200, "body": b"<title>Home</title>", "url": "https://example.com/", "headers": {}, "charset": "utf-8"})
    monkeypatch.setattr(sve_routes, "_fx", lambda: type("F", (), {"follow": lambda self, u, **kw: crawled.append(u) or page})())
    c = TestClient(server.app)
    form = {"name": "Lee", "email": "Lead@X.test", "website": "https://example.com", "consent": "yes"}
    for guess in ("co1::p1", "p1", "brand-new"):
        assert c.get(f"/free-audit/{guess}").status_code == 404
        assert c.post(f"/free-audit/{guess}", data=form).status_code == 404
    assert crawled == [] and not (tmp_path / "gov.json").exists()

    slug = c.get("/api/sve/leads", headers=H).json()["free_audit_slug"]
    assert len(slug) >= 16 and c.get("/api/sve/leads", headers=H).json()["free_audit_slug"] == slug  # minted once
    assert c.get(f"/free-audit/{slug}").status_code == 200
    assert c.post(f"/free-audit/{slug}", data=form).status_code == 200
    assert [x["email"] for x in c.get("/api/sve/leads", headers=H).json()["leads"]] == ["lead@x.test"]
    assert list(json.loads((tmp_path / "gov.json").read_text())["workspaces"]) == ["co1::p1"]
    c.post("/api/sve/lead-policy", headers=H, json={"capture_enabled": False})  # capture off: the page is gone
    assert c.post(f"/free-audit/{slug}", data=form).status_code == 404


def test_settings_come_from_the_environment(tmp_path, monkeypatch):
    """Audit N7: hosts like Render pass settings as environment variables; .env only fills in what they don't set,
    and never goes into the Docker image."""
    monkeypatch.setattr(server, "HERE", tmp_path)
    (tmp_path / ".env").write_text('GEMINI_KEY=from-file\nPSI_KEY="file-psi"\n# PM_TEST_COMMENTED=1\n', encoding="utf-8")
    monkeypatch.setenv("GEMINI_KEY", "from-env")
    monkeypatch.setenv("PM_TEST_BLOG_BASE", "blogs.example.com")
    monkeypatch.setenv("PSI_KEY", "")  # set but empty: .env still applies
    k = server.env_keys()
    assert k["GEMINI_KEY"] == "from-env" and k["PSI_KEY"] == "file-psi" and k["PM_TEST_BLOG_BASE"] == "blogs.example.com"
    assert "PM_TEST_COMMENTED" not in k
    ignored = (server.Path(server.__file__).parent / ".dockerignore").read_text().split()
    assert ".env" in ignored and "data/*.json" in ignored


def test_browser_trust_boundaries(tmp_path, monkeypatch):
    """Audit H2 + H3: pages showing stored content can't run scripts on the app's origin (a script there would act with the
    viewer's sign-in), and another website can't make a signed-in browser change anything."""
    import sve_routes

    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "gov.json")
    c = TestClient(server.app)
    tok = c.post("/api/sve/shares", headers=H, json={"title": "R", "html": "<script>fetch('/api/keys/status')</script>"}).json()["token"]
    csp = c.get(f"/r/{tok}").headers.get("content-security-policy", "")
    assert csp.startswith("sandbox") and "allow-scripts" not in csp and "allow-same-origin" not in csp
    for path in ("/directory", "/embed/feed/nope", "/live/nope", "/b/nope/"):
        assert c.get(path).headers.get("content-security-policy", "").startswith("sandbox"), path
    assert "content-security-policy" not in c.get("/audit").headers  # the app's own pages keep their scripts
    c.post("/api/sve/directory", headers=H, json={"listed": True, "name": "Evil", "website": "javascript:alert(document.domain)"})
    assert "javascript:" not in c.get("/directory").text

    keys = json.dumps({"level": "company", "keys": {"SEMRUSH_KEY": "attacker"}})
    for ct in ("text/plain", "application/x-www-form-urlencoded"):  # what a form on another site can send
        assert c.post("/api/keys", content=keys, headers={**H, "content-type": ct}).status_code == 415
    for bad in ({"origin": "https://evil.example"}, {"origin": "null"}, {"sec-fetch-site": "cross-site"}):
        assert c.post("/api/keys", content=keys, headers={**H, "content-type": "application/json", **bad}).status_code == 403
    assert c.post("/api/sve/files/convert-table", files={"file": ("a.csv", b"a,b\n1,2")}, headers={**H, "origin": "https://evil.example"}).status_code == 403
    assert c.delete(f"/api/sve/shares/{tok}", headers={**H, "sec-fetch-site": "same-site"}).status_code == 403
    assert "attacker" not in json.dumps(server.store()) and c.get(f"/r/{tok}").status_code == 200  # nothing got through
    ok = {**H, "content-type": "application/json", "origin": "http://testserver", "sec-fetch-site": "same-origin"}
    assert c.post("/api/keys", content=keys, headers=ok).status_code == 200  # the app itself
    assert c.post("/api/keys", content=keys, headers={**H, "content-type": "application/json"}).status_code == 200  # scripts, curl


def test_search_console_connection(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {})
    monkeypatch.setattr(server, "_tok", {})
    client = TestClient(server.app)
    connection = {"provider": "gsc"}
    assert "GSC_SITE" in client.post("/api/keys/test", json=connection, headers=H).json()["error"]

    site = "https://www.example.com.au/"
    bad_save = client.post("/api/keys", headers=H, json={
        "level": "project", "keys": {"GSC_SITE": site, "GSC_SERVICE_ACCOUNT": '{"type":"authorized_user"}'},
    })
    assert bad_save.status_code == 400
    assert client.get("/api/keys/status", headers=H).json()["project"] == {}

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    account = json.dumps({"client_email": "service@example.com", "private_key": key})
    assert client.post("/api/keys", headers=H, json={
        "level": "company", "keys": {"GSC_SERVICE_ACCOUNT": account},
    }).is_success
    assert client.post("/api/keys", headers=H, json={
        "level": "project", "keys": {"GSC_SITE": site},
    }).is_success

    status = 200

    def google_post(url, **kwargs):
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(200, json={"access_token": "google-token"})
        assert url.endswith("/sites/https%3A%2F%2Fwww.example.com.au%2F/searchAnalytics/query")
        assert kwargs["headers"]["Authorization"] == "Bearer google-token"
        assert kwargs["json"]["rowLimit"] == 1
        assert kwargs["json"]["dimensionFilterGroups"] == [{"filters": [{"dimension": "country", "expression": "aus"}]}]
        return httpx.Response(status, json={})

    monkeypatch.setattr(server.httpx, "post", google_post)
    assert client.post("/api/keys/test", headers=H, json=connection).json() == {
        "ok": True, "model": f"{site} · country au",
    }
    status = 403
    result = client.post("/api/keys/test", headers=H, json=connection).json()
    assert not result["ok"] and "Google account has access" in result["error"]


def test_ported_sve_routes(monkeypatch):
    import aeo_routes
    from sve import parse
    from sve.net import Response

    # deep audit findings come from the sve parser
    html = b'<html><head><title>T</title></head><body><img src="http://x.com.au/a.jpg"><div itemscope itemtype="https://schema.org/Dentist"><span itemprop="name">X</span></div></body></html>'
    titles = [f["title"] for f in aeo_routes.findings_for(parse.extract(html, "https://x.com.au/", {"x-robots-tag": "noindex"}))]
    assert "Page is noindex (meta robots or X-Robots-Tag)" in titles and "Missing meta description" in titles
    assert any(t.startswith("Mixed content") for t in titles) and any(t.startswith("1 image(s) without alt") for t in titles)

    # redirect chain: a -> b -> a is reported as a loop, statuses kept per hop
    hops = {"https://x.com.au/a": "https://x.com.au/b", "https://x.com.au/b": "https://x.com.au/a"}
    stub = type("F", (), {"get": lambda self, u, body_for=None: Response(url=u, status=301, headers={"location": hops[u]})})()
    monkeypatch.setattr(aeo_routes, "fx", lambda: stub)
    monkeypatch.setattr(aeo_routes, "allowed", lambda u: True)
    row = aeo_routes.chain("https://x.com.au/a")
    assert [h["status"] for h in row["chain"]] == [301, 301, "loop"] and row["final_status"] == "loop"

    # sameAs collected from nested JSON-LD graphs
    assert aeo_routes.same_as_of([{"@graph": [{"sameAs": ["https://fb.com/x", 1]}, {"sameAs": "https://x.com/x"}]}]) == ["https://fb.com/x", "https://x.com/x"]

    # llms.txt draft through the API is valid llmstxt.org structure
    c = TestClient(server.app)
    j = c.post("/api/aeo/llms/generate", json={"name": "X Dental", "summary": "Dentist in Sydney",
               "pages": [{"url": "https://x.com.au/", "title": "Home"}, {"url": "https://x.com.au/services/implants", "title": "Implants"}]}).json()
    assert j["validation"]["valid"] and j["validation"]["links"] == 2


def test_sve_parity_routes(tmp_path, monkeypatch):
    import base64
    import io
    import time

    from PIL import Image
    import sve_routes
    from sve import auth as sve_auth
    from sve.net import Response

    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "workspace_state.json")
    c = TestClient(server.app)

    # 1. Static assets & PWA
    assert c.get("/sve_features.js").status_code == 200
    assert c.get("/vantage_ui.js").status_code == 200
    assert c.get("/manifest.webmanifest").json()["short_name"] == "Papermark"
    sw = c.get("/sw.js")
    assert "Service-Worker-Allowed" in sw.headers and "title:'Papermark'" in sw.text
    assert "<title>Free SEO & AI Search Audit | Papermark</title>" in c.get("/audit").text

    # 2. 48-tool catalog & deterministic tools
    cat = c.get("/api/sve/tools", headers=H).json()
    assert cat["total"] >= 48
    meta = c.post("/api/sve/tools/meta-tags", json={"title": "Bright Dental", "description": "Sydney dentist", "url": "https://x.com.au/"}, headers=H).json()["result"]
    assert "<title>Bright Dental</title>" in meta["html"] and len(meta["previews"]) == 4
    qr = c.post("/api/sve/tools/qr", json={"content": "https://x.com.au/", "error_level": "m"}, headers=H).json()["result"]
    assert qr["image_data_uri"].startswith("data:image/svg+xml")

    # 3. Site verification (meta)
    info = c.get("/api/sve/verify-site?domain=x.com.au", headers=H).json()
    tok = info["token"]
    assert info["methods"] == {
        "meta": f'<meta name="papermark-site-verification" content="{tok}">',
        "file": {"url": "https://x.com.au/.well-known/papermark-verify.txt", "content": tok},
        "dns_txt": {"host": "x.com.au", "record": f"papermark-site-verification={tok}"},
    }
    monkeypatch.setattr(sve_routes, "_fx", lambda: type("F", (), {"follow": lambda self, u, max_bytes=0: Response(url=u, status=200, body=f'<meta name="vantage-site-verification" content="{tok}">'.encode())})())
    ver = c.post("/api/sve/verify-site", json={"domain": "x.com.au", "method": "meta"}, headers=H).json()
    assert ver["verified"] is True

    # 4. CMS bulk preview & multi-platform export (Shopify + Custom PHP)
    prev = c.post("/api/sve/cms/preview", json={"site_name": "X Dental", "field": "seo_title", "template": "{title} | {site_name}", "preserve_existing": False, "items": [{"id": 1, "handle": "implants", "url": "https://x.com.au/implants", "title": "Dental Implants"}]}, headers=H).json()
    assert prev["summary"]["change"] == 1
    php_exp = c.post("/api/sve/cms/export", json={"platform": "custom_php", "rows": prev["rows"]}, headers=H).json()
    assert "$ARTIFICIA_SEO" in php_exp["content"]

    # 5. Migration plan
    mig = c.post("/api/sve/migration/plan", json={"old": [{"url": "https://x.com.au/old-implants", "title": "Dental Implants"}], "new": [{"url": "https://x.com.au/services/dental-implants", "title": "Dental Implants"}]}, headers=H).json()
    assert len(mig["redirects"]) == 1 and mig["redirects"][0]["new"] == "https://x.com.au/services/dental-implants"

    # 6. File Studio: Image optimizer & CSV <-> JSON
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color=(47, 75, 255)).save(buf, format="PNG")
    opt_img = c.post("/api/sve/files/optimize-image", files={"file": ("test.png", buf.getvalue(), "image/png")}, data={"fmt": "webp", "max_width": "100", "quality": "80"}, headers=H).json()
    assert opt_img["output"].endswith("webp")
    tbl = c.post("/api/sve/files/convert-table", files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")}, data={"direction": "csv_to_json"}, headers=H).json()
    assert tbl["summary"]["rows"] == 1

    # 7. AI sentiment assessment
    assess = c.post("/api/sve/ai/assess", json={"answer": "We highly recommend X Dental for painless implants.", "aliases": ["X Dental"]}, headers=H).json()
    assert assess["sentiment_candidate"] == "positive" and assess["recommendation_candidate"] == "recommended"

    # 8. Alert channels (Slack validation)
    ch = c.post("/api/sve/channels", json={"kind": "slack", "name": "#alerts", "secret": "https://hooks.slack.com/services/T0/B0/XX"}, headers=H).json()
    assert ch["kind"] == "slack" and "secret" not in ch
    assert c.get("/api/sve/channels", headers=H).json()["channels"][0]["id"] == ch["id"]

    # 9. Shareable password-protected report
    sh = c.post("/api/sve/shares", json={"title": "Q4 Report", "password": "secret-pass", "expires_days": 7, "html": "<h1>Hello Client</h1>"}, headers=H).json()
    assert "Unlock report" in c.get(f"/r/{sh['token']}").text
    assert "<h1>Hello Client</h1>" in c.post(f"/r/{sh['token']}", data={"password": "secret-pass"}).text

    # 10. Brand facts & content guard
    c.post("/api/sve/brand-facts", json={"claim": "Founded in 2012", "source_url": "https://x.com.au/about"}, headers=H)
    c.post("/api/sve/brand-facts", json={"kind": "prohibited", "phrase": "100% guaranteed cure", "reason": "Compliance"}, headers=H)
    guard = c.post("/api/sve/content/validate", json={"draft": "Founded in 2012 with 100% guaranteed cure.", "previous": "Founded in 2012."}, headers=H).json()
    assert guard["passed"] is False and len(guard["prohibited_hits"]) == 1 and "-Founded in 2012." in guard["diff"]

    # 11. Free-audit lead capture & routing
    slug = c.get("/api/sve/leads", headers=H).json()["free_audit_slug"]
    fa = c.post(f"/free-audit/{slug}", data={"name": "Jane", "email": "jane@example.com", "website": "https://x.com.au/", "consent": "yes"})
    assert fa.status_code == 200
    leads = c.get("/api/sve/leads", headers=H).json()["leads"]
    assert len(leads) == 1 and leads[0]["email"] == "jane@example.com"
    assert c.post(f"/api/sve/leads/{leads[0]['id']}/route", headers=H).json()["crm_status"] == "queued_for_crm"

    # 12. Governance: API keys, pauses, audit chain, MFA, directory, export
    wak = c.post("/api/sve/workspace-keys", json={"name": "BI", "scope": "read"}, headers=H).json()
    assert wak["key"].startswith("gq_")
    assert c.post("/api/sve/pauses", json={"crawls": True, "reason": "Maintenance"}, headers=H).json()["crawls"] is True
    audit = c.get("/api/sve/audit-log", headers=H).json()
    assert audit["verification"]["valid"] is True and audit["verification"]["checked"] >= 3

    mfa = c.post("/api/sve/mfa/start", json={"label": "Test"}, headers=H).json()
    code = sve_auth.hotp(base64.b32decode(mfa["secret"] + "=" * ((-len(mfa["secret"])) % 8)), int(time.time()) // 30)
    assert c.post("/api/sve/mfa/verify", json={"code": code}, headers=H).json()["enabled"] is True

    c.post("/api/sve/directory", json={"listed": True, "name": "X Agency", "slug": "x-agency", "headline": "SEO & AEO"}, headers=H)
    assert "X Agency" in c.get("/directory").text
    exp = c.get("/api/sve/export", headers=H).json()
    assert "data" in exp and "secret" not in json.dumps(exp["data"].get("channels", []))


def test_papermark_extensions(monkeypatch):
    import sve_routes
    from sve.net import Response

    c = TestClient(server.app)

    # CWV budget inspector
    html = b'<html><head><script src="/a.js"></script><link rel="stylesheet" href="/s.css"></head><body><h1>Hi</h1><img src="/a.png"></body></html>'
    monkeypatch.setattr(sve_routes, "_fx", lambda: type("F", (), {"follow": lambda self, u, max_bytes=0: Response(url=u, status=200, body=html)})())
    cwv = c.get("/api/papermark/cwv-budget?url=https://x.com.au/", headers=H).json()
    assert cwv["counts"]["render_blocking_scripts"] == 1 and cwv["counts"]["images_missing_dims"] == 1
    assert c.get("/api/vantage/cwv-budget?url=https://x.com.au/", headers=H).json()["counts"] == cwv["counts"]

    # Schema Rich Result inspector
    faq_json = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Cost?", "acceptedAnswer": {"@type": "Answer", "text": "$99"}}]})
    sch = c.post("/api/papermark/schema-inspect", json={"url": "", "jsonld": faq_json}, headers=H).json()
    assert sch["node_count"] == 1 and sch["reports"][0]["valid_required"] is True and len(sch["reports"][0]["preview"]["faqs"]) == 1

    # AI simulator gracefully reports unconfigured providers
    sim = c.post("/api/papermark/ai-simulate", json={"prompt": "best dentist", "aliases": ["BrightDental"], "providers": ["openai"]}, headers=H).json()
    assert sim["results"][0]["provider"] == "openai" and sim["results"][0]["status"] == "not_configured"



def test_login_gate(monkeypatch):
    monkeypatch.setattr(server, "APP_PASSWORD", "s3cret-pass")
    c = TestClient(server.app)
    assert c.get("/api/state").status_code == 401
    assert c.get("/").status_code == 401
    assert c.get("/api/state", auth=("anyone", "wrong")).status_code == 401
    assert c.get("/api/state", auth=("anyone", "s3cret-pass")).status_code == 200
    assert c.get("/", headers={"Authorization": "Basic %%%"}).status_code == 401  # malformed header
    for public in ("/audit", "/healthz", "/directory", "/fonts.css", "/b/nope", "/r/nope", "/live/nope", "/api/free-audit/session"):
        assert c.get(public).status_code != 401, public


def test_google_connect(tmp_path, monkeypatch):
    """One-click Google: connect → callback stores refresh token + matching properties → gtoken refreshes → disconnect."""
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: {"GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec"})
    server._tok.clear()
    c = TestClient(server.app)
    r = c.get("/api/google/connect", params={"company": "co1", "project": "p1", "domain": "www.example.com", "back": "http://evil.com/x"}, follow_redirects=False)
    assert r.headers["location"].startswith("https://accounts.google.com/") and "access_type=offline" in r.headers["location"]
    state = r.headers["location"].split("state=")[1].split("&")[0]
    assert server._gpending[state]["back"] == "/"  # foreign hosts never become the return address

    posted = []
    def post(url, **kw):
        posted.append(kw["data"]["grant_type"])
        body = {"access_token": "at", "refresh_token": "rt", "expires_in": 3600} if kw["data"]["grant_type"] == "authorization_code" else {"access_token": "at2", "expires_in": 3600}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))
    monkeypatch.setattr(server.httpx, "post", post)
    def handler(req):
        u = str(req.url)
        if "userinfo" in u: return httpx.Response(200, json={"email": "owner@example.com"})
        if u.endswith("/webmasters/v3/sites"): return httpx.Response(200, json={"siteEntry": [{"siteUrl": "sc-domain:example.com", "permissionLevel": "siteOwner"}]})
        if "accountSummaries" in u: return httpx.Response(200, json={"accountSummaries": [{"propertySummaries": [{"property": "properties/42"}]}]})
        if "dataStreams" in u: return httpx.Response(200, json={"dataStreams": [{"webStreamData": {"defaultUri": "https://example.com"}}]})
        return httpx.Response(200, json={})
    monkeypatch.setattr(server.fg, "TRANSPORT", httpx.MockTransport(handler))
    r = c.get("/api/google/callback", params={"state": state, "code": "abc"}, follow_redirects=False)
    assert r.headers["location"] == "/?google=ok&gsc=1&ga4=1#setup"
    st = c.get("/api/google/status", headers=H).json()
    assert st["connected"] and st["email"] == "owner@example.com" and st["gsc"] == "sc-domain:example.com" and st["ga4"] == "properties/42"
    k = server.keys_for(type("R", (), {"headers": {"x-company": "co1", "x-project": "p1"}})())
    assert server.gtoken(k) == "at2" and posted == ["authorization_code", "refresh_token"]
    assert c.get("/api/google/callback", params={"state": state, "code": "abc"}, follow_redirects=False).headers["location"] == "/?google=expired#setup"  # state is single-use
    c.post("/api/google/disconnect", headers=H)
    assert not c.get("/api/google/status", headers=H).json()["connected"]


def test_saves_merge_project_by_project(tmp_path, monkeypatch):
    """Audit C1: saves merge project by project. Tabs on different projects never clash; a stale tab can't undo newer work
    on a project it also changed; savedAt and revs come from the server, never the browser."""
    import copy
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "root.json")
    monkeypatch.setattr(server.db, "enabled", lambda: False)
    c = TestClient(server.app)
    save = lambda root, **ch: c.post("/api/state", json={**root, "changes": ch} if ch else root).json()  # noqa: E731
    load = lambda: c.get("/api/state").json()["root"]  # noqa: E731
    proj = lambda t, pid: next(p for p in t["agencies"][0]["projects"] if p["id"] == pid)  # noqa: E731
    r = save({"savedAt": 9_999_999_999_999, "agencies": [{"id": "AG1", "name": "Acme", "projects": [
        {"id": "P1", "state": {"x": 1}}, {"id": "P2", "state": {"y": 1}}]}]})
    assert r["savedAt"] < 9_999_999_999_999 and r["conflicts"] == []  # the browser's stamp is ignored

    a, b, stale = load(), load(), load()  # three tabs open the same copy
    proj(a, "P1")["state"] = {"x": "A"}
    assert save(a, projects=["AG1::P1"])["conflicts"] == []
    proj(b, "P2")["state"] = {"y": "B"}  # B still holds the old P1, but didn't touch it: ignored, not a clash
    assert save(b, projects=["AG1::P2"])["conflicts"] == []
    proj(stale, "P1")["state"] = {"x": "stale"}
    assert save(stale, projects=["AG1::P1"])["conflicts"] == ["AG1::P1"]
    assert save(stale)["conflicts"] == ["AG1::P1", "AG1::P2"]  # a page that doesn't say what it changed can't undo anything
    assert [p["state"] for p in load()["agencies"][0]["projects"]] == [{"x": "A"}, {"y": "B"}]

    t = load()  # four tabs change the same project version at the same moment: one wins, three are told
    def edit(n):
        x = copy.deepcopy(t)
        proj(x, "P1")["state"] = {"x": n}
        return save(x, projects=["AG1::P1"])["conflicts"]
    with ThreadPoolExecutor(4) as ex:
        assert sorted(map(len, ex.map(edit, "WXYZ"))) == [0, 1, 1, 1]

    m1, m2 = load(), load()  # company settings: the same rule as one unit
    m1["agencies"][0]["name"], m2["agencies"][0]["name"] = "Acme Pty", "Acme Ltd"
    assert save(m1, meta=True)["conflicts"] == [] and save(m2, meta=True)["conflicts"] == ["company settings"]
    assert load()["agencies"][0]["name"] == "Acme Pty"

    old_rev, d = proj(load(), "P2")["rev"], load()  # deleting: only the version this tab saw
    proj(b, "P2")["state"] = {"y": "B2"}
    b["agencies"][0]["projects"] = [p for p in b["agencies"][0]["projects"] if p["id"] == "P2"]
    proj(b, "P2")["rev"] = old_rev
    assert save(b, projects=["AG1::P2"])["conflicts"] == []
    d["agencies"][0]["projects"] = [p for p in d["agencies"][0]["projects"] if p["id"] != "P2"]
    assert save(d, deleted={"AG1::P2": old_rev})["conflicts"] == ["AG1::P2"]  # changed since: kept
    assert save(d, deleted={"AG1::P2": proj(load(), "P2")["rev"]})["conflicts"] == []
    assert [p["id"] for p in load()["agencies"][0]["projects"]] == ["P1"]


def test_every_local_script_is_served():
    import re
    html = (server.HERE / "index.html").read_text(encoding="utf-8")
    local = set(re.findall(r'<(?:script|link)[^>]+(?:src|href)="\./([\w.-]+\.(?:js|css))"', html))
    assert local and local <= set(server.ASSETS), local - set(server.ASSETS)
