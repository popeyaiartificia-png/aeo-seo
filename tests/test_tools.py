"""Free tools: deterministic outputs, SSRF-guarded network tools and the public page/API."""

import base64
import json

import httpx
import pytest
from conftest import csrf_of
from fixtures.sites import FixtureWeb, R, html

from sve import tools
from sve.tools import ToolError, run_tool


def test_generators():
    draft = run_tool("llms-txt", {"site_name": "Tile Studio", "pages": "https://e.com/guide\nhttps://e.com/guide"})
    assert draft["valid"] and draft["links"] == 1 and draft["llms_txt"].startswith("# Tile Studio\n")
    m = tools.meta_tags('Tiles & "Grout"', "Guide", "https://e.com/x", "https://e.com/i.png", "E", "@e")
    assert '<meta property="og:title" content="Tiles &amp; &quot;Grout&quot;">' in m["html"]
    assert 'twitter:card" content="summary_large_image"' in m["html"] and 'twitter:site" content="@e"' in m["html"]
    r = tools.robots_txt("https://e.com/sitemap.xml", "admin\n/tmp/", "yes")["robots_txt"]
    assert "Disallow: /admin\nDisallow: /tmp/" in r and "User-agent: GPTBot\nDisallow: /" in r and r.endswith("Sitemap: https://e.com/sitemap.xml\n")
    assert tools.robots_txt()["robots_txt"] == "User-agent: *\nDisallow:\n"
    h = tools.htaccess_redirects("/old https://e.com/new\nbad")
    assert h["htaccess"] == "Redirect 301 /old https://e.com/new" and h["problems"]
    rw = tools.url_rewrite("https://e.com/product.php?id=5&cat=2")
    assert rw["static_url"] == "https://e.com/product/id/5/cat/2/" and "RewriteRule ^product/id/([^/]+)/cat/([^/]+)/?$ product.php?id=$1&cat=$2" in rw["apache"]
    assert tools.utm_builder("e.com/?utm_source=x&a=1", "news", "email", "dec")["url"] == \
        "https://e.com/?a=1&utm_source=news&utm_medium=email&utm_campaign=dec"
    faq = json.loads(tools.faq_schema("What? | This.\nWhy? | Because.")["json_ld"])
    assert faq["@type"] == "FAQPage" and faq["mainEntity"][1]["acceptedAnswer"]["text"] == "Because."
    schema = json.loads(tools.json_to_schema('{"a": 1, "b": [{"c": true}]}')["json_schema"])
    assert schema["properties"]["b"]["items"]["properties"]["c"] == {"type": "boolean"}
    assert 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=30"' in tools.youtube_embed("https://youtu.be/dQw4w9WgXcQ", start="30")["html"]
    assert tools.qr_code("https://e.com")["image_data_uri"].startswith("data:image/svg+xml")


def test_text_and_converters():
    wc = tools.word_counter("One two three.\n\nFour five.")
    assert wc["words"] == 5 and wc["sentences"] == 2 and wc["paragraphs"] == 2
    kd = tools.keyword_density("tile grout tile grout tile sealer", "3")
    assert kd["top_terms"][0] == {"term": "tile", "count": 3, "density_pct": 50.0} and kd["top_phrases"][0]["phrase"] == "tile grout"
    assert tools.case_converter("Hello big World", "snake")["text"] == "hello_big_world"
    assert tools.slugify("Crème brûlée: 10 tips!")["slug"] == "creme-brulee-10-tips"
    assert tools.text_tools("b\na\nb\n", "remove_duplicate_lines")["text"] == "b\na"
    assert tools.text_tools("x y", "replace", "x", "z")["text"] == "z y"
    assert tools.text_compare("a\nb", "a\nc")["similarity_pct"] < 100
    assert tools.json_validator("{bad")["valid"] is False and tools.json_validator('{"a":1}')["minified"] == '{"a":1}'
    assert tools.minify("a { color : red ; }", "css")["code"] == "a{color:red}"
    assert tools.minify("<p>  x </p>\n <!-- c -->\n<b>y</b>", "html")["code"] == "<p> x </p><b>y</b>"
    assert tools.base64_tool(tools.base64_tool("hé", "encode")["text"], "decode")["text"] == "hé"
    assert tools.binary_tool(tools.binary_tool("Hi", "encode")["text"], "decode")["text"] == "Hi"
    assert tools.color_converter("#f00") == {"hex": "#ff0000", "rgb": "rgb(255, 0, 0)", "hsl": "hsl(0, 100%, 50%)"}
    assert tools.timestamp_converter("0")["iso_utc"] == "1970-01-01T00:00:00+00:00"
    assert len(tools.uuid_generator("3")["uuids"]) == 3
    assert tools.idn_converter("bücher.example")["punycode"] == "xn--bcher-kva.example"
    ua = tools.user_agent_parser("Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)")
    assert ua["bot_token"] == "gptbot"
    assert tools.url_parser("https://e.com:8443/p?q=1#f")["query"] == {"q": "1"}
    with pytest.raises(ToolError):
        tools.color_converter("blue")
    with pytest.raises(ToolError):
        tools.base64_tool("@@@", "decode")


def test_run_tool_validation():
    with pytest.raises(ToolError, match="Unknown"):
        run_tool("nope", {})
    with pytest.raises(ToolError, match="Required"):
        run_tool("case", {"text": "x"})
    with pytest.raises(ToolError, match="Invalid"):
        run_tool("case", {"text": "x", "mode": "shout"})
    assert run_tool("slug", {"text": "A B"}) == {"slug": "a-b"}


def network_fetcher():
    page = html("Acme tiles guide", "<main><h1>Guide</h1><p>tile tile grout</p></main>",
                head='<link rel="stylesheet" href="/wp-content/themes/astra/style.css"><script src="/wp-content/plugins/yoast/x.js"></script>')
    rdap = {"events": [{"eventAction": "registration", "eventDate": "2010-01-01T00:00:00Z"}, {"eventAction": "expiration",
                                                                                              "eventDate": "2030-01-01T00:00:00Z"}],
            "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar"]]]}],
            "nameservers": [{"ldhName": "NS1.EXAMPLE"}], "status": ["active"]}
    web = FixtureWeb({
        "acme.test": {"/": page, "/old": R(301, "", {"location": "https://acme.test/"}),
                      "/wp-content/themes/astra/style.css": R(body="/*\nTheme Name: Astra\nVersion: 4.1\n*/", ctype="text/css")},
        "rdap.org": {"/domain/acme.test": R(body=json.dumps(rdap), ctype="application/rdap+json")},
    }, private={"internal.test": "10.0.0.1"})
    return web.fetcher()


def test_network_tools_use_guarded_fetcher():
    f = network_fetcher()
    chk = tools.http_check("https://acme.test/old", f)
    assert chk["status"] == 200 and chk["redirect_count"] == 1 and chk["final_url"] == "https://acme.test/"
    a = tools.page_analyzer("acme.test", f)
    assert a["title"] == "Acme tiles guide" and a["previews"][0]["engine"] == "Google" and "No canonical" in a["problems"]
    wp = tools.wordpress_theme("https://acme.test/", f)
    assert wp["wordpress"] and wp["themes"][0]["name"] == "Astra" and wp["plugins_seen"] == ["yoast"]
    who = tools.rdap_domain("acme.test", f)
    assert who["registrar"] == "Example Registrar" and who["domain_age"]["years"] > 15 and who["nameservers"] == ["ns1.example"]
    assert "tile" in tools.page_text("https://acme.test/", f)["text"]
    with pytest.raises(ToolError):
        tools.http_check("https://internal.test/", f)  # private address refused by the fetcher
    with pytest.raises(ToolError, match="public domain"):
        tools.dns_lookup("localhost")


def test_youtube_needs_operator_key(monkeypatch):
    monkeypatch.delenv("SVE_YOUTUBE_API_KEY", raising=False)
    with pytest.raises(ToolError, match="SVE_YOUTUBE_API_KEY"):
        tools.youtube_video("dQw4w9WgXcQ", network_fetcher())
    monkeypatch.setenv("SVE_YOUTUBE_API_KEY", "k")
    video = {"items": [{"id": "dQw4w9WgXcQ", "snippet": {"title": "T", "channelTitle": "C", "channelId": "UC" + "x" * 22,
                                                         "description": "Hi #tiles", "tags": ["tile"]},
                        "statistics": {"viewCount": "10"}, "contentDetails": {"duration": "PT1M", "regionRestriction": {"blocked": ["DE"]}}}]}
    web = FixtureWeb({"www.googleapis.com": {}})
    web.handler = lambda req: httpx.Response(200, json=video)
    out = tools.youtube_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ", web.fetcher())
    assert out["tags"] == ["tile"] and out["hashtags"] == ["#tiles"] and out["region_restriction"] == {"blocked": ["DE"]}


def test_youtube_channel_lookup_and_offline_id(monkeypatch):
    channel_id = "UC" + "x" * 22
    monkeypatch.delenv("SVE_YOUTUBE_API_KEY", raising=False)
    out = tools.youtube_channel(f"https://www.youtube.com/channel/{channel_id}/videos", None)
    assert out["channel_id"] == channel_id and out["source"] == "Supplied channel ID"
    with pytest.raises(ToolError, match="SVE_YOUTUBE_API_KEY"):
        tools.youtube_channel("@studio", None)
    with pytest.raises(ToolError):
        tools.youtube_channel(f"https://example.com/{channel_id}", None)

    monkeypatch.setenv("SVE_YOUTUBE_API_KEY", "fixture-key")
    web = FixtureWeb({"www.googleapis.com": {}})

    def provider(req):
        assert req.url.path == "/youtube/v3/channels"
        assert dict(req.url.params)["forHandle"] == "studio"
        return httpx.Response(200, json={"items": [{"id": channel_id, "snippet": {"title": "Studio"}}]})

    web.handler = provider
    out = tools.youtube_channel("https://www.youtube.com/@studio/videos", web.fetcher())
    assert out["channel_id"] == channel_id and out["title"] == "Studio"


def test_indexability_reports_engine_specific_directives():
    fetcher = FixtureWeb({"acme.test": {
        "/": html("Acme", "<p>Guide</p>", head='<meta name="bingbot" content="noindex">'),
        "/robots.txt": R(body="User-agent: Googlebot\nDisallow: /\n", ctype="text/plain"),
    }}).fetcher()
    result = run_tool("indexability", {"url": "https://acme.test/"}, fetcher)
    assert result["status"] == 200
    assert result["engines"]["googlebot"]["robots_allowed"] is False
    assert result["engines"]["googlebot"]["noindex"] is False
    assert result["engines"]["bingbot"]["robots_allowed"] is True
    assert result["engines"]["bingbot"]["noindex"] is True


def test_aeo_check_reports_crawler_access_and_llms_structure():
    fetcher = FixtureWeb({"acme.test": {
        "/": html("Acme", "<h1>Tile guides</h1>"),
        "/robots.txt": R(body="User-agent: GPTBot\nDisallow: /\n", ctype="text/plain"),
        "/llms.txt": R(body="# Acme\n\n## Guides\n- [Tiles](https://acme.test/tiles)\n", ctype="text/plain"),
    }}).fetcher()
    result = run_tool("aeo-check", {"url": "https://acme.test/"}, fetcher)
    assert result["crawler_access"]["gptbot"] is False
    assert result["llms_txt"]["structure"]["valid"] is True


def test_public_tools_page_and_api(client):
    assert "Free SEO tools" in client.get("/tools").text
    page = client.get("/tools/slug")
    r = client.post("/tools/slug", data={"csrf": csrf_of(page.text), "text": "Hello World"})
    assert r.status_code == 200 and "hello-world" in r.text
    assert client.post("/tools/slug", data={"csrf": "wrong", "text": "x"}).status_code == 403
    assert client.post("/api/v1/public/tools/base64", json={"text": "hi", "direction": "encode"}).json() == {"text": base64.b64encode(b"hi").decode()}
    assert client.post("/api/v1/public/tools/case", json={"text": "x"}).status_code == 422
    assert "meta-analyzer" in client.get("/api/v1/public/tools").json()
