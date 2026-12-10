"""Unit tests: URL normalisation, SSRF guard, IP-pinned fetching, robots.txt (RFC 9309), HTML extraction."""

import gzip

import httpx
import pytest

from sve import parse, robots
from sve.net import Fetcher, UnsafeURL, check_public_ip, normalize_url


@pytest.mark.parametrize("raw,expected", [
    ("HTTPS://Example.COM", "https://example.com/"),
    ("https://example.com:443/a/./b/../c?x=1#frag", "https://example.com/a/c?x=1"),
    ("http://example.com:8080/", "http://example.com:8080/"),
    ("https://example.com/%7euser/%2fslash", "https://example.com/~user/%2Fslash"),  # unreserved decoded, %2F kept
    ("https://example.com/a b", "https://example.com/a%20b"),
    ("https://example.com/Path/", "https://example.com/Path/"),            # case and trailing slash preserved
    ("https://example.com/p?b=2&a=1", "https://example.com/p?b=2&a=1"),    # query order preserved
    ("https://user:pw@example.com/", "https://example.com/"),
    ("https://bücher.example/", "https://xn--bcher-kva.example/"),
    ("mailto:a@b.c", None), ("javascript:alert(1)", None), ("ftp://example.com/", None), ("https://", None),
])
def test_normalize(raw, expected):
    assert normalize_url(raw) == expected


def test_normalize_relative():
    assert normalize_url("../x/?q=1", "https://e.com/a/b/c") == "https://e.com/a/x/?q=1"


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1",
                                "0.0.0.0", "224.0.0.1", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe",
                                "2002:7f00:1::1"])
def test_private_ips_blocked(ip):
    with pytest.raises(UnsafeURL):
        check_public_ip(ip)


@pytest.mark.parametrize("ip", ["93.184.216.34", "1.1.1.1", "2606:4700:4700::1111"])
def test_public_ips_allowed(ip):
    check_public_ip(ip)


def _fetcher(handler, resolver, **kw):
    return Fetcher("t", resolver=resolver, transport=httpx.MockTransport(handler), **kw)


def test_fetch_pins_resolved_ip_and_keeps_host_and_sni():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, text="ok")

    r = _fetcher(handler, lambda h, p: ["93.184.216.34"]).get("https://example.com/a?b=1")
    assert r.status == 200 and r.body == b"ok"
    req = seen[0]
    assert req.url.host == "93.184.216.34" and req.headers["host"] == "example.com"
    assert req.extensions["sni_hostname"] == "example.com" and req.url.raw_path == b"/a?b=1"


@pytest.mark.parametrize("answers", [["10.0.0.1"], ["93.184.216.34", "127.0.0.1"]])
def test_fetch_refuses_private_resolution(answers):
    calls = []
    r = _fetcher(lambda req: calls.append(req), lambda h, p: answers).get("https://rebind.example/")
    assert r.blocked and r.status is None and calls == []


def test_fetch_refuses_odd_ports_and_ip_literals():
    f = _fetcher(lambda req: httpx.Response(200), lambda h, p: ["93.184.216.34"])
    assert f.get("https://example.com:22/").blocked
    assert f.get("http://169.254.169.254/latest/meta-data/").blocked


def test_follow_revalidates_every_hop():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://internal.example/admin"})

    answers = {"example.com": ["93.184.216.34"], "internal.example": ["192.168.0.10"]}
    r = _fetcher(handler, lambda h, p: answers[h]).follow("https://example.com/")
    assert r.blocked and r.hops[0]["location"] == "http://internal.example/admin"


def test_body_cap_applies_to_decoded_bytes():
    bomb = gzip.compress(b"a" * 5_000_000)
    f = _fetcher(lambda req: httpx.Response(200, headers={"content-encoding": "gzip"}, content=bomb),
                 lambda h, p: ["93.184.216.34"], max_bytes=10_000)
    r = f.get("https://example.com/")
    assert r.truncated and len(r.body) == 10_000


# ---------------------------------------------------------------- robots.txt

GOOGLE_EXAMPLE = """
User-agent: *
Disallow: /private/
Allow: /private/public-page
Disallow: /*.pdf$
Disallow: /search?
Crawl-delay: 2

User-agent: ArtificiaBot
User-agent: OtherBot
Disallow: /only-us/

user-agent: artificiabot
disallow: /merged/
Sitemap: https://example.com/sitemap.xml
"""


@pytest.mark.parametrize("token,path,ok", [
    ("googlebot", "/", True), ("googlebot", "/private/x", False), ("googlebot", "/private/public-page", True),
    ("googlebot", "/files/a.pdf", False), ("googlebot", "/files/a.pdf?x=1", True), ("googlebot", "/search?q=1", False),
    ("googlebot", "/search", True),
    ("ArtificiaBot", "/private/x", True),   # a specific group replaces '*' entirely
    ("ArtificiaBot", "/only-us/x", False), ("artificiabot", "/merged/a", False), ("otherbot", "/only-us/", False),
    ("googlebot", "/robots.txt", True),
])
def test_robots_matching(token, path, ok):
    assert robots.parse(GOOGLE_EXAMPLE).can_fetch(token, path) is ok


def test_robots_longest_match_and_allow_tie():
    rb = robots.parse("User-agent: *\nDisallow: /a\nAllow: /a\nDisallow: /folder/\nAllow: /folder/page\n")
    assert rb.can_fetch("x", "/a") is True
    assert rb.can_fetch("x", "/folder/page.html") is True and rb.can_fetch("x", "/folder/other") is False


def test_robots_percent_encoding_and_meta():
    rb = robots.parse("﻿User-agent: *\nDisallow: /%7Ejoe/\nDisallow: /café\nCrawl-delay: 4.5\nSitemap: https://e.com/s.xml")
    assert rb.can_fetch("x", "/~joe/index.html") is False
    assert rb.can_fetch("x", "/caf%C3%A9") is False
    assert rb.crawl_delay("x") == 4.5 and rb.sitemaps == ["https://e.com/s.xml"]


@pytest.mark.parametrize("status,mode", [(200, "rules"), (404, "allow_all"), (410, "allow_all"), (301, "allow_all"),
                                          (429, "disallow_all"), (500, "disallow_all"), (503, "disallow_all"), (None, "disallow_all")])
def test_robots_status_handling(status, mode):
    assert robots.from_status(status, "User-agent: *\nDisallow:").mode == mode


def test_crawl001_googlebot_blocked_rule():
    from sve.rules import CrawlData, PageView, googlebot_blocked

    cd = CrawlData("https://e.com/", {"https://e.com/": PageView("https://e.com/", "blocked_robots", None, None, 0, {}, "t")},
                   set(), robots.parse("User-agent: Googlebot\nDisallow: /\n"), {"url": "https://e.com/robots.txt"}, None)
    assert len(list(googlebot_blocked(cd))) == 1
    cd.robots = robots.parse("User-agent: *\nDisallow: /private/\n")
    assert list(googlebot_blocked(cd)) == []


# ---------------------------------------------------------------- HTML extraction

PAGE = b"""<!doctype html><html lang="en"><head><base href="https://e.com/sub/">
<title>  Hello   World </title><meta name="description" content="Desc"><meta name="ROBOTS" content="index">
<link rel="canonical" href="/canon/"><link rel="alternate" hreflang="de" href="/de/">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"Organization"},{"@type":["Product","Thing"]}]}</script>
<script type="application/ld+json">{bad json</script>
<link rel="stylesheet" href="http://cdn.e.com/a.css"></head>
<body><nav><a href="/nav">Nav link text</a></nav><main><h1>Main heading</h1><h2>Sub</h2>
<p>Body words here</p><a href="rel">Relative</a><a href="#top">skip</a><a href="mailto:x@e.com">m</a><a rel="nofollow" href="https://e.com/nf">nf</a>
<img src="a.png"><img src="b.png" alt=""><img src="c.png" alt="C" width="1" height="1"><div itemscope itemtype="https://schema.org/Event"></div>
</main><footer>Footer text</footer></body></html>"""


def test_extract_fields():
    d = parse.extract(PAGE, "https://e.com/sub/page", {"x-robots-tag": "otherbot: noindex", "link": '<https://e.com/hdr>; rel="canonical"'})
    assert d["title"] == "Hello World" and d["meta_description"] == "Desc" and d["lang"] == "en"
    assert d["noindex"] is False  # X-Robots-Tag scoped to another bot is ignored
    assert d["canonicals"] == ["https://e.com/canon/", "https://e.com/hdr"]
    assert d["hreflang"] == [{"lang": "de", "href": "https://e.com/de/"}]
    assert d["h1"] == ["Main heading"] and tuple(d["headings"][1]) == (2, "Sub")
    urls = {link["url"]: link for link in d["links"]}
    assert "https://e.com/sub/rel" in urls and urls["https://e.com/nf"]["nofollow"] and not any("mailto" in u for u in urls)
    assert [i["alt"] for i in d["images"]] == [None, "", "C"]
    assert d["mixed_content"] == [{"tag": "link", "url": "http://cdn.e.com/a.css"}]
    assert d["jsonld_types"] == ["Organization", "Product", "Thing"] and len(d["jsonld_errors"]) == 1
    assert d["microdata_types"] == ["https://schema.org/Event"]
    assert d["word_count"] == 10  # <main> only: "Main heading Sub Body words here Relative skip m nf" (nav/footer excluded)


@pytest.mark.parametrize("header,meta,noindex", [
    ("noindex", "", True), ("googlebot: noindex", "", True), ("bingbot: noindex", "", False),
    ("max-snippet: 20, noindex", "", True), ("", "none", True), ("", "noindex, follow", True), ("", "index, follow", False),
])
def test_noindex_directives(header, meta, noindex):
    body = f'<html><head><title>t</title><meta name="googlebot" content="{meta}"></head><body></body></html>'.encode()
    assert parse.extract(body, "https://e.com/", {"x-robots-tag": header})["noindex"] is noindex


def test_simhash_near_duplicate_distance():
    from fixtures.sites import words

    a = words("seed", 300).split()
    b = list(a)
    b[100] = "different"
    c = words("other", 300).split()

    def dist(x, y):
        return bin(parse.simhash(x) ^ parse.simhash(y)).count("1")

    assert dist(a, b) <= 4 < dist(a, c)


def test_hreflang_codes():
    from sve.rules import hreflang_valid

    assert all(hreflang_valid(c) for c in ("en", "en-GB", "x-default", "zh-Hant-TW", "pt-br"))
    assert not any(hreflang_valid(c) for c in ("en-uk", "english", "eng", "en_GB", "xx"))


def test_perf005_slow_response_rule():
    from sve.rules import SLOW_MS, CrawlData, PageView, slow_response

    page = PageView("https://e.com/", "fetched", 200, None, 0, {"title": "T", "elapsed_ms": SLOW_MS + 1}, "t")
    cd = CrawlData("https://e.com/", {page.url: page}, set(), robots.parse(""), {"url": "https://e.com/robots.txt"}, None)
    assert len(list(slow_response(cd))) == 1
    page.data["elapsed_ms"] = SLOW_MS
    assert list(slow_response(cd)) == []


def test_page_signals_and_content_stats():
    body = (b'<html><head><meta http-equiv="refresh" content="0;url=/x"><meta property="og:title" content="OG">'
            b'<meta name="twitter:card" content="summary"><link rel="shortcut icon" href="/f.ico">'
            b'<script src="/block.js"></script><script defer src="/ok.js"></script><script type="application/ld+json">{}</script></head>'
            b'<body><main><p>widget widget widget repair guide. Mail sales@e.com</p><center>old</center>'
            b'<a href="https://x.example/" target="_blank">x</a><a href="https://y.example/" target="_blank" rel="noopener">y</a>'
            b'<a href="https://www.linkedin.com/company/e">in</a><a href="/local" target="_blank">local</a>'
            b'<form action="http://e.com/login"><input type="password"></form><img src="a.png" loading="lazy"></main></body></html>')
    d = parse.extract(body, "https://e.com/", {"content-type": "text/html", "server": "Apache/2.4", "content-encoding": "br",
                                               "x-robots-tag": "noimageindex"})
    assert d["doctype"] is None and d["charset"] is None and d["meta_refresh"] == "0;url=/x"
    assert d["open_graph"] == {"title": "OG"} and d["twitter_card"] == {"card": "summary"} and d["favicons"] == ["https://e.com/f.ico"]
    assert d["render_blocking_scripts"] == ["/block.js"] and d["deprecated_tags"] == ["center"]
    assert d["unsafe_blank_links"] == ["https://x.example/"] and d["social_links"] == ["https://www.linkedin.com/company/e"]
    assert d["insecure_forms"] == [{"action": "http://e.com/login", "password": True}] and d["lazy_images"] == 1
    assert d["plaintext_emails"] == ["sales@e.com"] and d["noimageindex"] and d["noindex"] is False
    assert d["response_headers"]["server"] == "Apache/2.4" and d["response_headers"]["content_encoding"] == "br"
    top = d["content_stats"]["top_terms"][0]
    assert top["term"] == "widget" and top["count"] == 3 and d["content_stats"]["text_to_html_pct"] > 0
    assert parse.extract(b"\xef\xbb\xbf<!DOCTYPE html><html><body>x</body></html>", "https://e.com/", {})["doctype"] == "<!DOCTYPE html>"
