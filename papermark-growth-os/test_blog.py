"""Backend checks for blog_routes. Run: python -m pytest test_blog.py -q  (no network: domain checks use a mock site)."""

import json
import re

import blog_routes as br
import growth_routes as g
import httpx
import pytest
import server
import sve_routes
from fastapi.testclient import TestClient

from sve.net import Fetcher

H = {"X-Company": "co1", "X-Project": "p1"}
KEYS = {"BLOG_BASE_DOMAIN": "blogs.test"}
BODY = ("Intro paragraph with **bold** and a [link](/b/acme-notes/other).\n\n## Why it matters\n\n- one\n- two\n\n"
        "![Clinic front](https://cdn.example.com/a.jpg)\n\n<script>alert(1)</script>\n\n" + "word " * 320)


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "KEYS_FILE", tmp_path / "keys.json")
    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS))
    monkeypatch.setattr(sve_routes, "STATE_FILE", tmp_path / "workspace_state.json")
    monkeypatch.setattr(g, "STATE_FILE", tmp_path / "growth.json")
    return TestClient(server.app)


def test_markdown_is_safe():
    out = br.md_to_html("# Title\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))\n\n```\n<b>code</b>\n```")
    assert "<h2" in out and "<h1" not in out  # one h1 per page: the post title
    assert "<img" not in out and "&lt;img" in out and 'href="javascript' not in out and "&lt;b&gt;code" in out


def test_blog_lifecycle_seo_and_domains(c, monkeypatch):
    b = c.post("/api/blogs", headers=H, json={"name": "Acme Notes", "tagline": "Dental tips", "author": "Dr Lee"}).json()
    assert b["slug"] == "acme-notes" and b["url"] == "https://acme-notes.blogs.test" and b["free_subdomain"] == "acme-notes.blogs.test"
    assert c.post("/api/blogs", headers={"X-Company": "co2", "X-Project": "p2"}, json={"name": "Acme Notes"}).json()["slug"] == "acme-notes-2"
    bid = b["id"]

    draft = c.post(f"/api/blogs/{bid}/posts", headers=H, json={"title": "How to choose a dentist", "body": BODY, "tags": "Dental, Tips"}).json()
    assert draft["slug"] == "how-to-choose-a-dentist" and not draft["live"]
    seo = {s["check"]: s["ok"] for s in draft["seo"]}
    assert seo["At least 300 words"] and seo["Uses subheadings (##)"] and seo["Every image has alt text"] and not seo["Has a cover image (used for social cards)"]
    assert c.get("/b/acme-notes/how-to-choose-a-dentist").status_code == 404  # drafts are not public

    p = c.patch(f"/api/blogs/{bid}/posts/{draft['id']}", headers=H, json={"status": "published", "cover": "https://cdn.example.com/c.jpg"}).json()
    assert p["live"]
    page = c.get("/b/acme-notes/how-to-choose-a-dentist")
    t = page.text
    assert page.status_code == 200 and "ETag" in page.headers
    assert '<link rel="canonical" href="https://acme-notes.blogs.test/how-to-choose-a-dentist">' in t
    assert 'property="og:image"' in t and "<script>alert" not in t and t.count("<h1>") == 1 and "<script src" not in t
    ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t)]
    assert ld[0]["@type"] == "BlogPosting" and ld[0]["author"]["name"] == "Dr Lee" and ld[1]["@type"] == "BreadcrumbList"
    assert c.get("/b/acme-notes/how-to-choose-a-dentist", headers={"If-None-Match": page.headers["ETag"]}).status_code == 304

    # scheduled post stays hidden until its time
    c.post(f"/api/blogs/{bid}/posts", headers=H, json={"title": "Future post", "body": "x", "status": "published", "publish_at": "2999-01-01T00:00:00Z"})
    home = c.get("/b/acme-notes/").text
    assert "How to choose a dentist" in home and "Future post" not in home
    sm = c.get("/b/acme-notes/sitemap.xml").text
    assert "/how-to-choose-a-dentist</loc>" in sm and "future-post" not in sm and "/tag/dental" in sm
    assert "<item><title>How to choose a dentist" in c.get("/b/acme-notes/feed.xml").text
    assert "Sitemap: https://acme-notes.blogs.test/sitemap.xml" in c.get("/b/acme-notes/robots.txt").text
    assert c.get("/b/acme-notes/tag/dental").status_code == 200

    # free subdomain: Host routing serves the blog at /
    assert "How to choose a dentist" in c.get("/", headers={"Host": "acme-notes.blogs.test"}).text
    assert "<title>Papermark" in c.get("/", headers={"Host": "127.0.0.1:8787"}).text

    # custom domain: connect -> serve token by Host -> verify
    d = c.post(f"/api/blogs/{bid}/domain", headers=H, json={"domain": "https://www.blog.acme.com/"}).json()
    assert d["domain"]["name"] == "blog.acme.com" and d["dns"][0]["type"] == "CNAME"
    assert d["verify_url"] == "http://blog.acme.com/.well-known/papermark-blog.txt"
    token = d["domain"]["token"]

    def site(req):  # stands in for DNS pointing blog.acme.com at this server
        r = c.get(req.url.path, headers={"Host": req.headers.get("host", req.url.host)})
        return httpx.Response(r.status_code, content=r.content, headers={"content-type": r.headers.get("content-type", "")})

    monkeypatch.setattr(g, "_fetcher", lambda: Fetcher(g.UA, resolver=lambda h, p: ["93.184.216.34"], transport=httpx.MockTransport(site)))
    assert c.get(br.VERIFY_PATH, headers={"Host": "blog.acme.com"}).text == token
    assert c.get(br.LEGACY_VERIFY_PATH, headers={"Host": "blog.acme.com"}).text == token
    v = c.post(f"/api/blogs/{bid}/domain/verify", headers=H).json()
    assert v["domain"]["verified"] and v["url"] == "https://blog.acme.com"
    assert 'href="https://blog.acme.com/how-to-choose-a-dentist"' in c.get("/how-to-choose-a-dentist", headers={"Host": "blog.acme.com"}).text

    # preview renders unsaved content, noindex
    pv = c.post(f"/api/blogs/{bid}/preview", headers=H, json={"title": "Draft", "body": "## Hi"}).text
    assert 'name="robots" content="noindex"' in pv and "Preview" in pv


def test_app_hosts_are_never_blog_domains(c, monkeypatch):
    """Audit H1: the app's own hostnames can't be claimed or served as a blog; a pending domain serves only its verification
    file; a blog's domain serves only that blog; an unverified claim stops blocking others after 7 days."""
    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS, PUBLIC_URL="https://app.papermark.test", APP_HOSTS="papermark.onrender.com"))
    other_h = {"X-Company": "co2", "X-Project": "p2"}
    a = c.post("/api/blogs", headers=H, json={"name": "Acme Notes"}).json()
    o = c.post("/api/blogs", headers=other_h, json={"name": "Other Co"}).json()
    for host in ("app.papermark.test", "https://www.app.papermark.test/", "papermark.onrender.com"):
        assert c.post(f"/api/blogs/{a['id']}/domain", headers=H, json={"domain": host}).status_code == 422

    def set_domain(key, bid, **d):
        with g._ws(key) as ws:
            ws["blogs"][bid]["domain"] = {"token": "t0k", "verified": False, "pending": False, **d}
        br._DOMAINS["at"] = 0

    set_domain("co1::p1", a["id"], name="app.papermark.test", verified=True)  # claimed before this fix
    assert "<title>Papermark" in c.get("/", headers={"Host": "app.papermark.test"}).text
    assert c.post(f"/api/blogs/{a['id']}/domain/verify", headers=H).status_code == 422

    d = c.post(f"/api/blogs/{a['id']}/domain", headers=H, json={"domain": "blog.acme.com"}).json()  # pending
    assert c.get(br.VERIFY_PATH, headers={"Host": "blog.acme.com"}).text == d["domain"]["token"]
    assert "Acme Notes" not in c.get("/", headers={"Host": "blog.acme.com"}).text  # not the blog until verified

    set_domain("co1::p1", a["id"], name="blog.acme.com", verified=True)
    assert "Acme Notes" in c.get("/", headers={"Host": "blog.acme.com"}).text
    assert c.get(f"/b/{o['slug']}/", headers={"Host": "blog.acme.com"}).status_code == 404  # never another tenant's blog

    set_domain("co2::p2", o["id"], name="squat.example.com", pending=True, added_at="2026-01-01T00:00:00+00:00")
    took = c.post(f"/api/blogs/{a['id']}/domain", headers=H, json={"domain": "squat.example.com"})
    assert took.status_code == 200
    assert c.get(br.VERIFY_PATH, headers={"Host": "squat.example.com"}).text == took.json()["domain"]["token"]  # the new claim's file
    assert c.post(f"/api/blogs/{o['id']}/domain", headers=other_h, json={"domain": "squat.example.com"}).status_code == 409


DRAFT = {"title": "How to choose an AI automation partner in India", "slug": "Choose AI Partner!", "meta_title": "Choose an AI automation partner",
         "meta_description": "x" * 150, "excerpt": "Short.", "tags": ["ai", "automation", "india"],
         "markdown": ("An AI automation partner maps your manual work, builds the workflows and trains your team so the systems keep running "
                      "after handover. Look for a problem-first process and ownership of your data.\n\n## What does an AI partner do?\n\nIt builds.\n\n"
                      "## How much does it cost?\n\nIt depends on [typical project price].\n\n## How long does it take?\n\nWeeks.\n\n"
                      "| Option | Fit |\n|---|---|\n| Freelancer | Small |\n| Agency | Larger |\n\n"
                      "See [our services](https://acme.ai/services) and [contact us](https://acme.ai/contact). Acme is the best AI firm.\n\n" + "word " * 900),
         "faq": [{"q": "Q1?", "a": "A1."}, {"q": "Q2?", "a": "A2."}, {"q": "Q3?", "a": "A3."}]}


def test_blog_engine_draft_gate_and_publish(c, monkeypatch):
    sent = {}

    def llm(k, provider, messages, model=None, **kw):
        sent.update(system=messages[0]["content"], prompt=messages[1]["content"])
        return {"text": json.dumps(DRAFT), "provider": provider, "model": "m"}

    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS, ANTHROPIC_KEY="k", BLOG_WEBHOOK_URL="https://acme.ai/hook", BLOG_WEBHOOK_SECRET="s3"))
    monkeypatch.setattr(g, "llm_complete", llm)
    ident = {"name": "Acme", "domain": "https://www.acme.ai", "services": "AI automation"}
    pages = [{"url": "https://acme.ai/services", "title": "Services"}, {"url": "https://acme.ai/contact", "title": "Contact"}]
    assert c.post("/api/blog-engine/draft", headers=H, json={"question": "x"}).status_code == 422
    j = c.post("/api/blog-engine/draft", headers=H, json={"question": "Who can automate our sales follow-ups in India?", "identity": ident,
                                                          "pages": pages, "competitors": ["rival.ai"], "words": 1000}).json()
    assert "Who can automate our sales follow-ups" in sent["prompt"] and "acme.ai/services" in sent["prompt"] and "never invent" in sent["system"]
    d, checks = j["draft"], {x["check"]: x for x in j["checks"]}
    assert d["slug"] == "choose-ai-partner" and len(d["faq"]) == 3
    assert not checks["No unfilled [placeholders]"]["ok"] and "[typical project price]" in checks["No unfilled [placeholders]"]["detail"]
    assert not checks["No unprovable claims about the brand"]["ok"] and checks["Links to 2+ pages on your site"]["ok"]
    assert checks["Opens with a direct answer (25-80 words)"]["ok"] and checks["No links to competitors"]["ok"]

    blog = c.post("/api/blogs", headers=H, json={"name": "Acme Insights"}).json()
    pub = {"destination": "hosted", "mode": "publish", "draft": d, "identity": ident, "blog_id": blog["id"]}
    r = c.post("/api/blog-engine/publish", headers=H, json=pub)
    assert r.status_code == 422 and "typical project price" in r.json()["detail"]  # placeholders block publishing
    d["markdown"] = d["markdown"].replace("[typical project price]", "scope")
    r = c.post("/api/blog-engine/publish", headers=H, json=pub | {"draft": d})
    assert r.status_code == 422 and "unprovable" in r.json()["detail"]  # hype blocks too
    d["markdown"] = d["markdown"].replace("Acme is the best AI firm.", "Acme trains your team.")
    r = c.post("/api/blog-engine/publish", headers=H, json=pub | {"draft": d}).json()
    assert r["status"] == "published" and r["live"] and r["url"].endswith("/choose-ai-partner")
    again = c.post("/api/blog-engine/publish", headers=H, json=pub | {"draft": d | {"title": "Updated title"}, "remote_id": r["remote_id"]}).json()
    assert again["remote_id"] == r["remote_id"] and len(c.get(f"/api/blogs/{blog['id']}/posts", headers=H).json()["posts"]) == 1  # updated, not duplicated
    page = c.get("/b/acme-insights/choose-ai-partner").text
    assert "FAQPage" in page and "<table>" in page and "Updated title" in page

    calls = []
    monkeypatch.setattr(g.httpx, "request", lambda m, url, **kw: calls.append((url, kw)) or httpx.Response(200, json={"url": "https://acme.ai/blog/x", "id": "77"}, request=httpx.Request(m, url)))
    w = c.post("/api/blog-engine/publish", headers=H, json=pub | {"destination": "webhook", "draft": d}).json()
    url, kw = calls[-1]
    body = kw["content"]
    import hashlib
    import hmac
    assert url == "https://acme.ai/hook" and kw["headers"]["X-Papermark-Signature"] == "sha256=" + hmac.new(b"s3", body, hashlib.sha256).hexdigest()
    ev = json.loads(body)
    assert ev["event"] == "post.publish" and ev["faq"] and "<table>" in ev["html"] and w == {"destination": "webhook", "remote_id": "77", "url": "https://acme.ai/blog/x", "status": "published"}
    dests = c.get("/api/blog-engine/destinations", headers=H).json()
    assert dests["webhook"]["ready"] and dests["webhook"]["signed"] and not dests["wordpress"]["ready"] and dests["hosted"][0]["name"] == "Acme Insights"


def test_focus_keyword_checks_and_score():
    kw = "ceramic floor tiles"
    md = (f"Ceramic floor tiles suit busy rooms because they resist wear. Here is how to pick them.\n\n"
          f"## How do you choose ceramic floor tiles?\n\n" + "Check the grade and finish. " * 60)
    d = {"title": "How to choose ceramic floor tiles for export", "slug": br.slugify("ceramic floor tiles guide"), "meta_title": "Ceramic floor tiles buying guide",
         "meta_description": "Ceramic floor tiles: " + "x" * 110, "primary_keyword": kw, "markdown": md, "faq": []}
    ck = {c["check"]: c for c in br.quality_gate(d, "acme.com", [], [], 300, "Acme")}
    for name in ("Focus keyword in title", "Focus keyword in meta title", "Focus keyword in meta description", "Focus keyword in URL slug",
                 "Focus keyword in the opening paragraph", "Focus keyword in a ## heading", "Focus keyword density 0.5-2.5%"):
        assert ck[name]["ok"], name
    assert not br.quality_gate(d | {"primary_keyword": "porcelain slabs"}, "acme.com", [], [], 300, "Acme")[-1]["ok"]
    assert 0 < br.seo_score(list(ck.values())) < 100


def test_blog_engine_live_research(c, monkeypatch):
    import rank_routes
    sent = []

    def llm(k, provider, messages, model=None, **kw):
        sent.append((provider, kw, messages[-1]["content"]))
        if "Research this" in messages[-1]["content"]:  # perplexity has no key here; Claude web search answers
            if provider == "perplexity":
                raise server.HTTPException(400, "no key")
            return {"text": "- Tiles ship as FOB (source: https://iccwbo.org/incoterms, 2020)", "provider": provider, "model": "m",
                    "citations": ["https://iccwbo.org/incoterms", "https://rival.ai/x", "https://acme.ai/about"]}
        return {"text": json.dumps(DRAFT | {"markdown": DRAFT["markdown"] + " See [ICC](https://iccwbo.org/incoterms) and [stats](https://made.up/x)."}),
                "provider": provider, "model": "m"}

    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS, ANTHROPIC_KEY="k", DATAFORSEO_LOGIN="l", DATAFORSEO_PASSWORD="p"))
    monkeypatch.setattr(g, "llm_complete", llm)
    monkeypatch.setattr(rank_routes, "fetch_serp", lambda k, q, cc, lang, dev, loc: sent.append(("serp", cc, loc)) or {"organic": [{"url": "https://acme.ai/own"}, {"url": "https://top.com/guide"}]})
    monkeypatch.setattr(br, "_outline", lambda u: {"url": u, "title": "Top guide", "words": 2100, "headings": ["H2: What is FOB?"]})
    ident = {"name": "Acme", "domain": "acme.ai", "services": "Tiles", "country": "India"}
    kws = {"title": "FOB vs CIF for Tile Imports: Which Should Buyers Pick?", "keyword": "fob vs cif", "secondary": ["fob meaning", "cif price"],
           "lsi": ["incoterms", "freight"], "custom": ["morbi tiles"], "intent": "transactional"}
    j = c.post("/api/blog-engine/draft", headers=H, json={"question": "FOB vs CIF for tile imports?", "identity": ident, "competitors": ["rival.ai"], **kws}).json()
    rs, draft_prompt = j["research"], next(x[2] for x in sent if isinstance(x[2], str) and "TARGET QUESTION" in x[2])
    assert rs["serp"] == [{"url": "https://top.com/guide", "title": "Top guide", "words": 2100, "headings": ["H2: What is FOB?"]}]  # own page skipped
    assert rs["sources"] == ["https://iccwbo.org/incoterms"] and "web search (claude)" in rs["via"]  # competitor + own dropped
    assert ("serp", "IN", 2356) in sent and any(x[0] == "claude" and x[1].get("web_search") for x in sent)
    assert "H2: What is FOB?" in draft_prompt and "iccwbo.org/incoterms" in draft_prompt
    assert all(x in draft_prompt for x in ('"fob meaning"', '"incoterms"', '"morbi tiles"', "BLOG CATEGORY: Transactional:", "TITLE (use exactly as the article title if given): " + kws["title"]))
    assert j["draft"]["title"] == kws["title"]  # pinned through every revision
    ext = {x["check"]: x for x in j["checks"]}["External links only to researched sources"]
    assert not ext["ok"] and "made.up" in ext["detail"] and "iccwbo" not in ext["detail"]


def test_master_prompt_and_blog_images(c, monkeypatch, tmp_path):
    # master prompt replaces the writing steps, keeps brief + JSON contract, fills {vars}, leaves other braces alone
    fmt = dict(serp="[]", research="", sources="[]", name="Acme", domain="acme.ai", question="What is FOB?", related="[]",
               keyword="fob", keywords="[]", posts="[]", rules="", facts="{}", pages="[]", cited="[]", audience="buyers",
               country="India", language="English", words=900, title="", secondary="[]", lsi="[]", custom="(none)", intent="")
    p = br.engine_prompt(fmt, "Write for {name} in {country}. Keep {this} as-is.")
    assert "Write for Acme in India. Keep {this} as-is." in p and "STEP 1: PLAN" not in p and '"markdown"' in p and "TARGET QUESTION: What is FOB?" in p
    assert "STEP 1: PLAN" in br.engine_prompt(fmt) and br.engine_prompt(fmt) == br.ENGINE_PROMPT.format(**fmt, min_score=95)

    # images: exact size, under the cap, served publicly, accepted as a hosted-post cover
    from PIL import Image
    buf = __import__("io").BytesIO()
    Image.effect_noise((1344, 768), 90).convert("RGB").save(buf, "PNG")
    data, info = br.fit_image(buf.getvalue(), 1200, 630, "webp", 5_000_000)
    assert (info["width"], info["height"]) == (1200, 630) and Image.open(__import__("io").BytesIO(data)).size == (1200, 630)
    data, info = br.fit_image(buf.getvalue(), 1200, 630, "webp", 60_000)  # noise barely compresses: must shrink to fit
    assert info["fits"] and len(data) <= 60_000 and abs(info["width"] / info["height"] - 1200 / 630) < 0.02
    monkeypatch.setattr(br, "IMG_DIR", tmp_path / "img")
    monkeypatch.setattr(br, "generate_image", lambda k, prompt, w, h, prov: (buf.getvalue(), "fake-model"))
    assert c.post("/api/blog-engine/image", headers=H, json={"prompt": "x"}).status_code == 422
    r = c.post("/api/blog-engine/image", headers=H, json={"prompt": "A tiled hotel lobby", "width": 1600, "height": 900, "format": "jpeg", "max_mb": 0.3}).json()
    assert r["url"].startswith("/b/_img/") and r["url"].endswith(".jpg") and r["bytes"] <= 0.3 * 1024 * 1024 and r["model"] == "fake-model"
    got = c.get(r["url"])
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.content[:2] == b"\xff\xd8"
    assert c.get("/b/_img/../keys.json").status_code == 404 and c.get("/b/_img/0123456789abcdef0123.webp").status_code == 404
    assert br._cover_ok(r["url"]) == r["url"] and br._cover_ok("/b/_img/x.webp") == "" and br._cover_ok("http://x/a.jpg") == ""


def test_revises_draft_to_target_seo_score(c, monkeypatch):
    fmt = dict(serp="[]", research="", sources="[]", name="Acme", domain="acme.ai", question="q", related="[]", keyword="k", keywords="[]",
               posts="[]", rules="", facts="{}", pages="[]", cited="[]", audience="a", country="India", language="English", words=900,
               title="", secondary="[]", lsi="[]", custom="(none)", intent="")
    assert "must score 95/100" in br.engine_prompt(fmt) and "must score 100/100" in br.engine_prompt(fmt | {"min_score": 100}, "My own prompt")

    good, bad = {"title": "t", "markdown": "good"}, {"title": "t", "markdown": "bad"}
    gate = lambda d: [{"check": f"c{i}", "ok": d["markdown"] == "good" or i < 15, "detail": "", "level": "warn"} for i in range(20)]  # noqa: E731
    asked = []
    monkeypatch.setattr(g, "llm_complete", lambda k, p, m, model=None, **kw: asked.append(m) or {"text": json.dumps(good)})
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    d, checks, rounds = br.improve({}, "claude", None, msgs, br._clean_draft(bad), gate, 95, ["https://acme.ai/x"])
    assert d["markdown"] == "good" and br.seo_score(checks) == 100 and rounds == 1
    assert asked[0][-2]["role"] == "assistant" and "- c15" in asked[0][-1]["content"] and "https://acme.ai/x" in asked[0][-1]["content"]
    monkeypatch.setattr(g, "llm_complete", lambda *a, **kw: {"text": json.dumps(bad)})  # a revision that does not help: keep the best, stop after 2
    d, checks, rounds = br.improve({}, "claude", None, msgs, br._clean_draft(bad), gate, 95, [])
    assert d["markdown"] == "bad" and br.seo_score(checks) == 75 and rounds == 2

    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS, ANTHROPIC_KEY="k"))
    j = c.post("/api/blog-engine/fix", headers=H, json={"draft": bad, "identity": {"name": "Acme", "domain": "acme.ai"}, "min_score": 100}).json()
    assert j["target"] == 100 and j["revisions"] == 2 and "checks" in j


def test_publish_to_ghost_shopify_and_download(c, monkeypatch):
    import base64 as b64
    import hashlib
    import hmac
    secret = "a1" * 32
    monkeypatch.setattr(server, "env_keys", lambda: dict(KEYS, GHOST_URL="https://news.acme.ai/", GHOST_ADMIN_KEY="kid1:" + secret,
                                                        SHOPIFY_STORE="https://acme.myshopify.com/", SHOPIFY_TOKEN="shp", SHOPIFY_BLOG_ID="77"))
    calls = []

    def fake(m, url, **kw):
        calls.append((m, url, kw))
        if "ghost" in url:
            body = {"posts": [{"id": "g1", "url": "https://news.acme.ai/p/", "status": "published", "updated_at": "2026-01-01T00:00:00.000Z"}]}
        else:
            body = {"article": {"id": 555}}
        return httpx.Response(200, json=body, request=httpx.Request(m, url))
    monkeypatch.setattr(g.httpx, "request", fake)
    d = {"title": "Tile guide", "slug": "tile-guide", "meta_title": "Tile guide 2026", "meta_description": "How to pick tiles.", "excerpt": "e",
         "markdown": "Intro.\n\n## Why?\n\nBody.", "tags": ["tiles", "floors"], "faq": [{"q": "Q?", "a": "A."}], "cover": "https://cdn.acme.ai/c.webp", "cover_alt": "A lobby"}
    ident = {"name": "Acme", "domain": "acme.ai"}
    dests = c.get("/api/blog-engine/destinations", headers=H).json()
    assert dests["ghost"]["ready"] and dests["shopify"]["ready"]

    r = c.post("/api/blog-engine/publish", headers=H, json={"destination": "ghost", "mode": "publish", "draft": d, "identity": ident}).json()
    m, url, kw = calls[-1]
    tok = kw["headers"]["Authorization"].split()[1].split(".")
    pad = lambda x: x + "=" * (-len(x) % 4)  # noqa: E731
    assert m == "POST" and url == "https://news.acme.ai/ghost/api/admin/posts/?source=html" and r == {"destination": "ghost", "remote_id": "g1", "url": "https://news.acme.ai/p/", "status": "published"}
    assert json.loads(b64.urlsafe_b64decode(pad(tok[0])))["kid"] == "kid1" and json.loads(b64.urlsafe_b64decode(pad(tok[1])))["aud"] == "/admin/"
    assert b64.urlsafe_b64encode(hmac.new(bytes.fromhex(secret), f"{tok[0]}.{tok[1]}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode() == tok[2]
    post = kw["json"]["posts"][0]
    assert post["feature_image"] == d["cover"] and post["meta_title"] == "Tile guide 2026" and post["tags"] == [{"name": "tiles"}, {"name": "floors"}] and "FAQPage" in post["html"]
    c.post("/api/blog-engine/publish", headers=H, json={"destination": "ghost", "mode": "publish", "draft": d, "identity": ident, "remote_id": "g1"})
    assert [x[0] for x in calls[-2:]] == ["GET", "PUT"] and calls[-1][2]["json"]["posts"][0]["updated_at"].startswith("2026")  # edit, not a duplicate

    r = c.post("/api/blog-engine/publish", headers=H, json={"destination": "shopify", "mode": "draft", "draft": d, "identity": ident}).json()
    m, url, kw = calls[-1]
    art = kw["json"]["article"]
    assert url == "https://acme.myshopify.com/admin/api/2024-10/blogs/77/articles.json" and kw["headers"]["X-Shopify-Access-Token"] == "shp"
    assert art["published"] is False and art["handle"] == "tile-guide" and art["image"]["alt"] == "A lobby" and {x["key"] for x in art["metafields"]} == {"title_tag", "description_tag"}
    assert r["remote_id"] == "555" and r["status"] == "draft"
    assert c.post("/api/blog-engine/publish", headers=H, json={"destination": "medium", "mode": "publish", "draft": d}).status_code == 422

    h = c.post("/api/blog-engine/html", headers=H, json={"draft": d, "identity": ident}).json()
    assert "<h2" in h["html"] and h["document"].startswith("<!DOCTYPE html>") and 'og:image" content="https://cdn.acme.ai/c.webp"' in h["document"]
    assert '<meta name="description" content="How to pick tiles.">' in h["document"] and "BlogPosting" in h["document"] and "FAQPage" in h["document"]


def test_custom_fix_prompt_from_library():
    t = br.revise_prompt("Score {score}, need {target}. Fix:\n{failed}", score=80, target=95, failed="- Meta title", pages="[]")
    assert t.startswith("Score 80, need 95. Fix:\n- Meta title") and t.endswith("same JSON object, nothing else.")
    assert "FAILED CHECKS:\n- x" in br.revise_prompt("Make it better.", score=1, target=95, failed="- x", pages="[]")  # list never lost
    assert br.revise_prompt("", score=1, target=95, failed="- x", pages="[]").startswith("Your article scored 1/100")  # empty = built-in
