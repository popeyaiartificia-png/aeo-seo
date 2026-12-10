"""Versioned audit rule catalogue (SEO-001..017, CRL-010, AEO-010).

Each rule is a pure function over CrawlData returning Hits with reproducible evidence. Rules ship with
status "draft" until the SEO/AEO domain lead signs them off against the golden fixtures
(tests/fixtures/sites.py). On-page rules only judge *indexable* HTML pages: noindex pages and pages that
canonicalise elsewhere are excluded on purpose (common false-positive source).
Generate the human-readable rulebook with: python -m sve.cli rulebook
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .robots import Robots

RULESET_VERSION = "2026.12.0"
SEVERITIES = ("critical", "high", "medium", "low", "info")


@dataclass(frozen=True)
class Rule:
    id: str
    version: str
    category: str
    title: str
    severity: str
    confidence: float
    effort: str
    fix_risk: str  # green | amber | red: risk class of the *fix*, used by the approval policy
    recommendation: str
    validation: str
    false_positives: str
    status: str
    fn: Callable[[CrawlData], Iterable[Hit]]


@dataclass
class Hit:
    target: str  # URL, "site", or a stable group key
    affected: list[str]
    evidence: list[dict]
    observation: str
    severity: str | None = None
    confidence: float | None = None


RULES: dict[str, Rule] = {}


def rule(id: str, *, category: str, title: str, severity: str, recommendation: str, validation: str,
         false_positives: str = "", confidence: float = 0.95, effort: str = "low", fix_risk: str = "amber",
         version: str = "1.0.0", status: str = "draft"):
    def deco(fn):
        RULES[id] = Rule(id, version, category, title, severity, confidence, effort, fix_risk, recommendation,
                         validation, false_positives, status, fn)
        return fn
    return deco


# ---------------------------------------------------------------- crawl model


@dataclass
class PageView:
    url: str
    fetch_state: str
    status: int | None
    location: str | None
    depth: int | None
    data: dict
    fetched_at: str

    @property
    def html(self) -> bool:
        return self.status == 200 and "title" in self.data

    @property
    def canonical(self) -> str | None:
        c = self.data.get("canonicals") or []
        return c[0] if c else None

    @property
    def indexable(self) -> bool:
        return self.html and not self.data.get("noindex") and self.canonical in (None, self.url)


@dataclass
class CrawlData:
    start_url: str
    pages: dict[str, PageView]
    sitemap_urls: set[str]
    robots: Robots
    robots_record: dict
    https_redirect: dict | None
    token: str = "artificiabot"
    stats: dict = field(default_factory=dict)
    inlinks: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    depth: dict[str, int] = field(default_factory=dict)

    def __post_init__(self):
        inl = defaultdict(list)
        for p in self.pages.values():
            for link in p.data.get("links", []) if p.html else []:
                if link["url"] != p.url:
                    inl[link["url"]].append((p.url, link["text"]))
        self.inlinks = dict(inl)
        depth, q = {self.start_url: 0}, deque([self.start_url])  # click depth over links + redirects
        while q:
            u = q.popleft()
            p = self.pages.get(u)
            if not p:
                continue
            nxt = [link["url"] for link in p.data.get("links", [])] if p.html else []
            if p.location:
                nxt.append(p.location)
            for v in nxt:
                d = depth[u] + (0 if v == p.location else 1)  # a redirect is not a click
                if d < depth.get(v, 1 << 30):
                    depth[v] = d
                    q.append(v)
        self.depth = depth

    def ev(self, url: str, field_: str, value, test: str) -> dict:
        p = self.pages.get(url)
        return {"source": "crawler", "observed_at": p.fetched_at if p else self.robots_record.get("fetched_at"),
                "url": url, "field": field_, "value": value, "test": test}

    def indexable_pages(self) -> list[PageView]:
        return [p for p in self.pages.values() if p.indexable]

    def chain(self, url: str) -> tuple[list[str], str]:
        """Follow stored redirects from url. Returns (hops, outcome) where outcome is ok|loop|broken|external|uncrawled."""
        hops, seen = [url], {url}
        while True:
            p = self.pages.get(hops[-1])
            if p is None:
                return hops, "uncrawled"
            if not p.location:
                return hops, "ok" if p.status == 200 else "broken"
            if p.location in seen:
                return hops + [p.location], "loop"
            hops.append(p.location)
            seen.add(p.location)
            if len(hops) > 20:
                return hops, "loop"


def _path(u: str) -> str:
    p = urlsplit(u)
    return p.path + (f"?{p.query}" if p.query else "")


def _groups(pages: Iterable[PageView], key: Callable[[PageView], str | None]) -> dict[str, list[str]]:
    g = defaultdict(list)
    for p in pages:
        if k := key(p):
            g[k].append(p.url)
    return {k: sorted(v) for k, v in g.items() if len(v) > 1}


# ---------------------------------------------------------------- crawlability / indexability

GOOGLEBOT = "googlebot"


@rule("IDX-007", category="crawlability", title="robots.txt is unreachable (crawlers treat site as disallowed)",
      severity="critical", fix_risk="red", effort="medium",
      recommendation="Make /robots.txt return 200 (or 404 if you want no rules). 5xx or timeouts make compliant crawlers stop crawling.",
      validation="Re-fetch /robots.txt and confirm a 2xx or 4xx status.")
def robots_unreachable(cd: CrawlData):
    if cd.robots.mode == "disallow_all":
        r = cd.robots_record
        yield Hit("site", [], [cd.ev(r.get("url", ""), "status", r.get("status") or r.get("error"), "robots_fetch_status")],
                  f"robots.txt returned {r.get('status') or r.get('error')}; RFC 9309 crawlers assume complete disallow.")


@rule("CRAWL-001", category="crawlability", title="Googlebot is blocked from the start page by robots.txt",
      severity="critical", fix_risk="red", effort="medium",
      recommendation="Review robots.txt rules matching Googlebot; remove the Disallow that covers the homepage if unintended.",
      validation="Re-evaluate robots.txt for the Googlebot token against the start URL.",
      false_positives="Intentional for staging sites; mark as accepted risk there.")
def googlebot_blocked(cd: CrawlData):
    if cd.robots.mode == "rules" and not cd.robots.can_fetch(GOOGLEBOT, cd.start_url):
        yield Hit("site", [cd.start_url], [cd.ev(cd.robots_record.get("url", ""), "robots.txt", "Googlebot disallowed", "robots_match")],
                  "robots.txt disallows Googlebot from the start URL.")


AI_CRAWLERS = {
    "gptbot": "OpenAI training crawler", "oai-searchbot": "OpenAI search crawler", "chatgpt-user": "ChatGPT user-triggered fetch",
    "claudebot": "Anthropic crawler", "claude-searchbot": "Anthropic search crawler", "perplexitybot": "Perplexity crawler",
    "google-extended": "Google AI training control token (not a crawler)", "applebot-extended": "Apple AI training control token",
    "ccbot": "Common Crawl", "bingbot": "Bing (also powers Copilot answers)",
}


@rule("AEO-001", category="aeo", title="AI / answer-engine crawlers are blocked by robots.txt", severity="info",
      fix_risk="red", effort="low", confidence=1.0,
      recommendation="Confirm this is a deliberate business decision. Blocking a crawler can prevent that platform from using or citing the site; allowing it does not guarantee inclusion or citation.",
      validation="Re-evaluate robots.txt for each AI user-agent token against the start URL.",
      false_positives="Blocking training crawlers is often intentional; record the decision as accepted risk.")
def ai_crawlers_blocked(cd: CrawlData):
    if cd.robots.mode != "rules":
        return
    blocked = sorted(t for t in AI_CRAWLERS if not cd.robots.can_fetch(t, cd.start_url))
    if blocked:
        yield Hit("site", [], [cd.ev(cd.robots_record.get("url", ""), "blocked_agents", {t: AI_CRAWLERS[t] for t in blocked}, "robots_match")],
                  f"robots.txt blocks {', '.join(blocked)} from the start URL. Crawler access is separate from inclusion or citation.")


@rule("IDX-001", category="indexability", title="Sitemap URL is set to noindex", severity="high", fix_risk="red",
      recommendation="Either remove the URL from the XML sitemap or remove the noindex directive - the two signals contradict each other.",
      validation="Re-crawl the URL; check meta robots, X-Robots-Tag and sitemap membership.",
      false_positives="None known: sitemaps should list only canonical, indexable URLs.")
def sitemap_noindex(cd: CrawlData):
    for u in sorted(cd.sitemap_urls):
        p = cd.pages.get(u)
        if p and p.html and p.data.get("noindex"):
            yield Hit(u, [u], [cd.ev(u, "meta_robots", p.data.get("meta_robots"), "noindex_directive"),
                               cd.ev(u, "in_sitemap", True, "sitemap_membership")],
                      "URL is listed in the XML sitemap but carries a noindex directive.")


@rule("IDX-002", category="indexability", title="Sitemap URL is blocked by robots.txt", severity="high", fix_risk="red",
      recommendation="Remove the URL from the sitemap, or allow it in robots.txt if it should be crawled.",
      validation="Re-evaluate robots.txt against the URL and re-read the sitemap.")
def sitemap_blocked(cd: CrawlData):
    for u in sorted(cd.sitemap_urls):
        p = cd.pages.get(u)
        if p and p.fetch_state == "blocked_robots":
            yield Hit(u, [u], [cd.ev(u, "robots", "disallowed", "robots_match"), cd.ev(u, "in_sitemap", True, "sitemap_membership")],
                      "URL is listed in the XML sitemap but robots.txt disallows crawling it.")


@rule("IDX-003", category="indexability", title="Sitemap URL does not return 200", severity="medium", fix_risk="amber",
      recommendation="List only final, 200-status canonical URLs in sitemaps: replace redirected URLs with their destination and drop errors.",
      validation="Re-fetch the sitemap URL and confirm a 200 status.")
def sitemap_non200(cd: CrawlData):
    for u in sorted(cd.sitemap_urls):
        p = cd.pages.get(u)
        if p and p.fetch_state == "fetched" and p.status != 200:
            yield Hit(u, [u], [cd.ev(u, "status", p.status, "http_status")], f"Sitemap URL returned HTTP {p.status}.")


@rule("IDX-004", category="indexability", title="Canonical points to a non-indexable URL", severity="high", fix_risk="red",
      recommendation="Point rel=canonical at a live (200), indexable URL - usually the page itself or its preferred duplicate.",
      validation="Re-crawl the page and its canonical target; target must be 200 and indexable.")
def canonical_bad_target(cd: CrawlData):
    for p in cd.pages.values():
        c = p.canonical
        if not p.html or not c or c == p.url:
            continue
        t = cd.pages.get(c)
        if t is None or t.fetch_state != "fetched":
            continue
        problem = f"HTTP {t.status}" if t.status != 200 else "noindex" if t.data.get("noindex") else None
        if problem:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "canonical", c, "canonical_tag"), cd.ev(c, "status", t.status, "canonical_target_status")],
                      f"Canonical target {c} is not indexable ({problem}).")


@rule("IDX-005", category="indexability", title="Conflicting canonical declarations", severity="medium", fix_risk="amber",
      recommendation="Declare exactly one canonical URL (one link tag or one HTTP Link header).",
      validation="Re-crawl and confirm a single canonical value.")
def canonical_conflict(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and len(p.data.get("canonicals", [])) > 1:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "canonicals", p.data["canonicals"], "canonical_tag")],
                      f"Page declares {len(p.data['canonicals'])} different canonical URLs; search engines may ignore all of them.")


@rule("IDX-006", category="indexability", title="Sitemap lists a non-canonical URL", severity="medium",
      recommendation="List the preferred URL in the XML sitemap and remove the alternate URL.",
      validation="Re-read the sitemap and confirm it lists the preferred URL without the alternate.")
def sitemap_noncanonical(cd: CrawlData):
    for url in sorted(cd.sitemap_urls):
        page = cd.pages.get(url)
        if not page or page.fetch_state != "fetched" or not page.html or page.data.get("noindex"):
            continue
        canonicals = page.data.get("canonicals") or []
        if len(canonicals) != 1 or canonicals[0] == url:
            continue
        target = cd.pages.get(canonicals[0])
        if target and target.fetch_state == "fetched" and target.indexable and len(target.data.get("canonicals") or []) <= 1:
            yield Hit(url, [url], [cd.ev(url, "in_sitemap", True, "sitemap_membership"),
                                   cd.ev(url, "canonical", target.url, "canonical_tag"),
                                   cd.ev(target.url, "indexable", True, "canonical_target_indexability")],
                      f"The XML sitemap lists {url}, but that page declares {target.url} as its preferred URL.")


# ---------------------------------------------------------------- HTTP status / redirects


@rule("HTTP-001", category="links", title="Broken internal link (4xx)", severity="high", fix_risk="amber",
      recommendation="Update the linking pages to a live URL, or redirect the broken URL to its closest replacement.",
      validation="Re-fetch the target (expect 200 or a redirect to 200) and re-crawl linking pages.")
def broken_links(cd: CrawlData):
    for u, p in sorted(cd.pages.items()):
        if p.status and 400 <= p.status < 500 and u in cd.inlinks:
            sources = sorted({s for s, _ in cd.inlinks[u]})
            yield Hit(u, sources, [cd.ev(u, "status", p.status, "http_status")] + [cd.ev(s, "links_to", u, "anchor") for s in sources[:20]],
                      f"{len(sources)} page(s) link to {u}, which returns HTTP {p.status}.")


@rule("HTTP-002", category="links", title="Server error (5xx)", severity="high", fix_risk="red", effort="medium",
      recommendation="Investigate server logs for this URL; persistent 5xx responses cause crawlers to slow down and drop pages.",
      validation="Re-fetch the URL several times; expect a stable 200.",
      false_positives="Transient outages: confirm with a re-crawl before acting.", confidence=0.8)
def server_errors(cd: CrawlData):
    for u, p in sorted(cd.pages.items()):
        if p.status and p.status >= 500:
            yield Hit(u, [u], [cd.ev(u, "status", p.status, "http_status")], f"URL returned HTTP {p.status}.",
                      severity="critical" if u == cd.start_url else None)


@rule("HTTP-003", category="links", title="Redirect chain (2+ hops)", severity="medium", fix_risk="amber",
      recommendation="Redirect the first URL straight to the final destination and update internal links to the final URL.",
      validation="Re-fetch the first URL; expect at most one redirect hop.")
def redirect_chains(cd: CrawlData):
    redirect_targets = {p.location for p in cd.pages.values() if p.location}
    for u, p in sorted(cd.pages.items()):
        if not p.location or u in redirect_targets:
            continue  # report each chain once, from its first hop
        hops, outcome = cd.chain(u)
        if outcome == "ok" and len(hops) >= 3:
            yield Hit(u, [u], [cd.ev(h, "location", cd.pages[h].location, "redirect_hop") for h in hops[:-1]],
                      f"{len(hops) - 1} redirect hops: {' -> '.join(hops)}.")


@rule("HTTP-004", category="links", title="Redirect loop", severity="high", fix_risk="red",
      recommendation="Fix the redirect rules so the URL resolves to a 200 page.", validation="Re-fetch; the chain must end in 200.")
def redirect_loops(cd: CrawlData):
    reported: set[frozenset] = set()
    for u, p in sorted(cd.pages.items()):
        if p.location:
            hops, outcome = cd.chain(u)
            loop = frozenset(hops)
            if outcome == "loop" and loop not in reported:
                reported.add(loop)
                yield Hit(min(loop), sorted(loop), [cd.ev(h, "location", cd.pages[h].location, "redirect_hop") for h in hops[:-1] if h in cd.pages],
                          f"Redirect loop: {' -> '.join(hops)}.")


@rule("HTTP-005", category="links", title="Internal links point to a redirect", severity="low", fix_risk="amber",
      recommendation="Update internal links to point at the final destination URL.",
      validation="Re-crawl linking pages; links should resolve without a redirect.")
def links_to_redirects(cd: CrawlData):
    for u, p in sorted(cd.pages.items()):
        if p.location and u in cd.inlinks and cd.chain(u)[1] == "ok":
            sources = sorted({s for s, _ in cd.inlinks[u]})
            yield Hit(u, sources, [cd.ev(u, "location", p.location, "redirect_hop")] + [cd.ev(s, "links_to", u, "anchor") for s in sources[:20]],
                      f"{len(sources)} page(s) link to {u}, which redirects to {p.location}.")


# ---------------------------------------------------------------- on-page

TITLE_MIN, TITLE_MAX = 15, 65


@rule("ONP-001", category="on_page", title="Missing title tag", severity="medium",
      recommendation="Add a unique, descriptive <title> that matches the page's purpose.", validation="Re-crawl; <title> must be present and non-empty.")
def missing_title(cd: CrawlData):
    for p in cd.indexable_pages():
        if not p.data.get("title"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "title", p.data.get("title"), "title_present")], "Indexable page has no <title> text.")


@rule("ONP-002", category="on_page", title="Duplicate title across pages", severity="medium",
      recommendation="Give each page a title that describes its unique content (often a template fix).",
      validation="Re-crawl; titles in the group must differ.",
      false_positives="Paginated series and parameter variants that should canonicalise to one URL.")
def duplicate_titles(cd: CrawlData):
    for title, urls in sorted(_groups(cd.indexable_pages(), lambda p: (p.data.get("title") or "").strip().lower() or None).items()):
        yield Hit(f"title:{title}", urls, [cd.ev(u, "title", cd.pages[u].data["title"], "duplicate_title") for u in urls[:20]],
                  f"{len(urls)} indexable pages share the title “{cd.pages[urls[0]].data['title']}”.")


@rule("ONP-003", category="on_page", title="Title length outside guidance", severity="info", confidence=0.6,
      recommendation=f"Guidance only (not a ranking rule): titles of roughly {TITLE_MIN}-{TITLE_MAX} characters are less likely to be truncated or rewritten.",
      validation="Re-crawl and measure title length.", false_positives="Brand-only titles on homepages are often fine.")
def title_length(cd: CrawlData):
    for p in cd.indexable_pages():
        t = p.data.get("title") or ""
        if t and not TITLE_MIN <= len(t) <= TITLE_MAX:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "title_length", len(t), "title_length_guidance")], f"Title is {len(t)} characters.")


@rule("ONP-004", category="on_page", title="Missing meta description", severity="low", confidence=0.9,
      recommendation="Add a concise summary. Search engines may still generate their own snippet; a description is a hint, not a guarantee.",
      validation="Re-crawl; meta description must be present.")
def missing_description(cd: CrawlData):
    for p in cd.indexable_pages():
        if not p.data.get("meta_description") and not p.data.get("js_shell"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "meta_description", None, "description_present")], "No meta description.")


@rule("ONP-005", category="on_page", title="Duplicate meta description", severity="low",
      recommendation="Write page-specific descriptions.", validation="Re-crawl; descriptions in the group must differ.")
def duplicate_descriptions(cd: CrawlData):
    for desc, urls in sorted(_groups(cd.indexable_pages(), lambda p: (p.data.get("meta_description") or "").strip().lower() or None).items()):
        yield Hit(f"description:{desc[:200]}", urls, [cd.ev(u, "meta_description", desc[:300], "duplicate_description") for u in urls[:20]],
                  f"{len(urls)} indexable pages share one meta description.")


@rule("ONP-006", category="on_page", title="No H1 heading", severity="low", confidence=0.8,
      recommendation="Add one clear heading describing the page topic. A single H1 is good practice, not an absolute ranking law.",
      validation="Re-crawl; at least one non-empty H1.")
def missing_h1(cd: CrawlData):
    for p in cd.indexable_pages():
        if not any(p.data.get("h1", [])) and not p.data.get("js_shell"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "h1", p.data.get("h1"), "h1_present")], "No non-empty H1 found in raw HTML.")


@rule("ONP-007", category="on_page", title="Multiple H1 headings", severity="info", confidence=0.6,
      recommendation="Usually harmless; consider one H1 for clarity if the headings compete.", validation="Re-crawl and count H1s.")
def multiple_h1(cd: CrawlData):
    for p in cd.indexable_pages():
        if len(p.data.get("h1", [])) > 1:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "h1", p.data["h1"], "h1_count")], f"{len(p.data['h1'])} H1 headings.")


@rule("ONP-008", category="on_page", title="Missing html lang attribute", severity="low",
      recommendation="Declare the page language, e.g. <html lang=\"en\">. Helps accessibility and language detection.",
      validation="Re-crawl; <html lang> must be set.")
def missing_lang(cd: CrawlData):
    for p in cd.indexable_pages():
        if not p.data.get("lang"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "lang", None, "html_lang")], "No lang attribute on <html>.")


@rule("ONP-009", category="mobile", title="Missing viewport meta tag", severity="medium",
      recommendation="Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"> so the page renders for mobile.",
      validation="Re-crawl; viewport meta must be present. (One HTML check, not a full device test.)")
def missing_viewport(cd: CrawlData):
    for p in cd.indexable_pages():
        if not p.data.get("viewport"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "viewport", None, "viewport_meta")], "No viewport meta tag.")


@rule("ONP-010", category="images", title="Images missing alt attribute", severity="low",
      recommendation="Add descriptive alt text to informative images. Decorative images should keep an empty alt=\"\" (not flagged).",
      validation="Re-crawl; every <img> must have an alt attribute.")
def images_missing_alt(cd: CrawlData):
    for p in cd.indexable_pages():
        missing = [i["src"] for i in p.data.get("images", []) if i.get("alt") is None]
        if missing:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "img_without_alt", missing[:20], "img_alt_attribute")], f"{len(missing)} image(s) have no alt attribute.")


# ---------------------------------------------------------------- architecture

MAX_CLICK_DEPTH = 4


@rule("LNK-001", category="links", title="Orphan sitemap page (no internal links found)", severity="medium", confidence=0.7,
      recommendation="Link to the page from relevant hub or navigation pages, or remove it from the sitemap if obsolete.",
      validation="Re-crawl; at least one crawled page must link to it.",
      false_positives="Pages linked only from uncrawled areas (crawl limit, JavaScript navigation). Check coverage before acting.")
def orphans(cd: CrawlData):
    for u in sorted(cd.sitemap_urls):
        p = cd.pages.get(u)
        if p and p.indexable and u != cd.start_url and u not in cd.inlinks:
            yield Hit(u, [u], [cd.ev(u, "inlinks", 0, "internal_inlinks"), cd.ev(u, "in_sitemap", True, "sitemap_membership")],
                      "Listed in the sitemap but no crawled page links to it (within this crawl's scope).")


@rule("LNK-002", category="links", title="Deep page (more than 4 clicks from start)", severity="low", confidence=0.8,
      recommendation="Surface important pages through hub pages or navigation so they are reachable in fewer clicks.",
      validation="Re-crawl and recompute click depth.")
def deep_pages(cd: CrawlData):
    for p in cd.indexable_pages():
        d = cd.depth.get(p.url)
        if d is not None and d > MAX_CLICK_DEPTH:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "click_depth", d, "click_depth_bfs")], f"Click depth {d} from the start URL.")


# ---------------------------------------------------------------- security


@rule("SEC-001", category="security", title="HTTP homepage does not redirect to HTTPS", severity="high", fix_risk="red", effort="medium",
      recommendation="Permanently redirect (301/308) every http:// URL to its https:// equivalent.",
      validation="Fetch http:// homepage; expect a 301/308 to https://.")
def no_https_redirect(cd: CrawlData):
    hr = cd.https_redirect
    if hr and hr.get("status") and not (hr["status"] in (301, 308, 302, 307) and (hr.get("location") or "").startswith("https://")):
        yield Hit("site", [], [{"source": "crawler", "observed_at": hr.get("fetched_at"), "url": hr["url"], "field": "status",
                                "value": hr["status"], "test": "http_to_https_redirect"}],
                  f"{hr['url']} returned HTTP {hr['status']} without redirecting to HTTPS.")


@rule("SEC-002", category="security", title="Mixed content on HTTPS page", severity="medium",
      recommendation="Load every resource over https://. Browsers block active mixed content (scripts, iframes).",
      validation="Re-crawl; no http:// resource URLs on https pages.")
def mixed_content(cd: CrawlData):
    for p in cd.pages.values():
        mixed = p.data.get("mixed_content") if p.html else None
        if mixed:
            active = any(m["tag"] in ("script", "iframe", "link", "object", "embed") for m in mixed)
            yield Hit(p.url, [p.url], [cd.ev(p.url, "mixed_content", mixed[:20], "insecure_resource")],
                      f"{len(mixed)} insecure resource(s) on an HTTPS page{' (includes active content)' if active else ''}.",
                      severity="high" if active else None)


# ---------------------------------------------------------------- structured data

# Google rich-result required properties (subset). Source: developers.google.com/search/docs/appearance/structured-data
# (reviewed 2026-11). Schema.org validity != rich-result eligibility != guaranteed display.
RICH_RESULT_RULES_VERSION = "google-2026-11"
REQUIRED_PROPS = {
    "Product": [("name",), ("offers", "review", "aggregateRating")],
    "BreadcrumbList": [("itemListElement",)],
    "FAQPage": [("mainEntity",)],
    "Event": [("name",), ("startDate",), ("location",)],
    "LocalBusiness": [("name",), ("address",)],
    "Recipe": [("name",), ("image",)],
    "JobPosting": [("title",), ("description",), ("datePosted",), ("hiringOrganization",)],
    "VideoObject": [("name",), ("thumbnailUrl",), ("uploadDate",)],
}


def _nodes(node) -> Iterable[dict]:
    if isinstance(node, list):
        for n in node:
            yield from _nodes(n)
    elif isinstance(node, dict):
        yield node
        yield from _nodes(node.get("@graph", []))


@rule("SD-001", category="structured_data", title="Invalid JSON-LD", severity="medium", confidence=1.0,
      recommendation="Fix the JSON syntax; invalid blocks are ignored entirely by parsers.", validation="Re-crawl; every JSON-LD block must parse.")
def jsonld_invalid(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and p.data.get("jsonld_errors"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "jsonld_errors", p.data["jsonld_errors"], "json_parse")],
                      f"{len(p.data['jsonld_errors'])} JSON-LD block(s) fail to parse.")


@rule("SD-002", category="structured_data", title="Structured data missing rich-result required properties", severity="medium",
      confidence=0.9, recommendation="Add the missing properties from verified page content only - never invent prices, ratings or reviews.",
      validation=f"Re-check against the required-property table ({RICH_RESULT_RULES_VERSION}). Eligibility does not guarantee display.")
def jsonld_missing_props(cd: CrawlData):
    for p in cd.pages.values():
        if not p.html:
            continue
        missing = []
        for node in _nodes(p.data.get("jsonld", [])):
            types = node.get("@type")
            for t in [types] if isinstance(types, str) else types if isinstance(types, list) else []:
                for alternatives in REQUIRED_PROPS.get(t, []):
                    if not any(node.get(a) for a in alternatives):
                        missing.append(f"{t}.{'|'.join(alternatives)}")
        if missing:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "missing_properties", missing, f"rich_result_required_{RICH_RESULT_RULES_VERSION}")],
                      f"Missing required properties: {', '.join(missing)}.")


# ---------------------------------------------------------------- content quality (heuristics: labelled "suspected")

THIN_WORDS = 100
NEAR_DUP_BITS = 4


@rule("CNT-001", category="content", title="Exact duplicate content", severity="medium", effort="medium",
      recommendation="Consolidate: keep one URL, redirect or canonicalise the others, or make each page genuinely distinct.",
      validation="Re-crawl and compare main-content hashes.", false_positives="Pages that already canonicalise to one URL are excluded.")
def exact_duplicates(cd: CrawlData):
    for h, urls in sorted(_groups(cd.indexable_pages(), lambda p: p.data.get("text_hash")).items()):
        yield Hit(f"text:{h[:16]}", urls, [cd.ev(u, "text_hash", h[:16], "main_content_sha256") for u in urls[:20]],
                  f"{len(urls)} indexable pages have identical main content.")


@rule("CNT-002", category="content", title="Near-duplicate content (suspected)", severity="low", confidence=0.6, effort="medium",
      recommendation="Review the pair: merge, differentiate, or canonicalise. Do not merge automatically.",
      validation=f"Simhash distance <= {NEAR_DUP_BITS} bits over 3-word shingles; human review required.",
      false_positives="Template-heavy short pages; product variants.")
def near_duplicates(cd: CrawlData):
    pages = [p for p in cd.indexable_pages() if p.data.get("simhash") is not None]
    # ponytail: O(n^2) pair scan, fine to ~5k pages per crawl; switch to banded LSH beyond that.
    for i, a in enumerate(pages):
        for b in pages[i + 1:]:
            if a.data["text_hash"] == b.data["text_hash"]:
                continue
            dist = bin(a.data["simhash"] ^ b.data["simhash"]).count("1")
            if dist <= NEAR_DUP_BITS:
                pair = sorted([a.url, b.url])
                yield Hit(f"near:{pair[0]}|{pair[1]}", pair, [cd.ev(pair[0], "simhash_distance", dist, "simhash_3shingle")],
                          f"Main content is near-identical (simhash distance {dist}/64).")


@rule("CNT-003", category="content", title="Thin content (suspected)", severity="low", confidence=0.5, effort="high",
      recommendation="Check whether the page satisfies its intent. Expand with genuinely useful detail, merge, or noindex - word count alone is not a quality verdict.",
      validation=f"Main-content word count < {THIN_WORDS}; human review required.",
      false_positives="Contact, login and tool pages are often short by design.")
def thin_content(cd: CrawlData):
    for p in cd.indexable_pages():
        wc = p.data.get("word_count", 0)
        if wc < THIN_WORDS and p.url != cd.start_url and not p.data.get("js_shell") and not p.data.get("soft404_signal"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "word_count", wc, "main_content_words")], f"Main content has {wc} words.")


@rule("CNT-004", category="content", title="Soft 404 (suspected)", severity="medium", confidence=0.7,
      recommendation="Return a real 404/410 status for missing content, or restore the content.",
      validation="Re-fetch; status must match content (404 for not-found pages).")
def soft_404(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and p.data.get("soft404_signal") and p.data.get("word_count", 0) < 300:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "title", p.data.get("title"), "soft404_pattern"), cd.ev(p.url, "status", 200, "http_status")],
                      "Page returns 200 but its title/heading says the content was not found.")


@rule("JS-001", category="rendering", title="Content likely requires JavaScript (suspected)", severity="medium", confidence=0.6, effort="high",
      recommendation="Server-render or pre-render primary content and links so non-rendering crawlers and answer engines can read them.",
      validation="Compare raw HTML with the optional bounded browser snapshot; record unavailable/blocked resources and review differences.")
def js_dependent(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and p.data.get("js_shell"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "word_count", p.data.get("word_count"), "raw_html_words"),
                                       cd.ev(p.url, "script_count", p.data.get("script_count"), "script_tags")],
                      "Raw HTML is an app shell with almost no text; content probably appears only after JavaScript runs.")


# ---------------------------------------------------------------- international

ISO639_1 = set("aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu".split())
ISO3166_1 = set("ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bl bm bn bo bq br bs bt bv bw by bz ca cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg eh er es et fi fj fk fm fo fr ga gb gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq ir is it je jm jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mf mg mh mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs ru rw sa sb sc sd se sg sh si sj sk sl sm sn so sr ss st sv sx sy sz tc td tf tg th tj tk tl tm tn to tr tt tv tw tz ua ug um us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw".split())
_HREFLANG = re.compile(r"^([a-z]{2})(?:-([a-z]{4}))?(?:-([a-z]{2}))?$")


def hreflang_valid(code: str) -> bool:
    c = code.strip().lower()
    if c == "x-default":
        return True
    m = _HREFLANG.match(c)
    return bool(m) and m[1] in ISO639_1 and (m[3] is None or m[3] in ISO3166_1)


@rule("INTL-001", category="international", title="Invalid hreflang code", severity="medium", confidence=1.0,
      recommendation="Use ISO 639-1 language codes with optional ISO 3166-1 region codes (e.g. en-GB, not en-UK), or x-default.",
      validation="Re-crawl and validate every hreflang value.")
def hreflang_invalid(cd: CrawlData):
    for p in cd.pages.values():
        bad = [h["lang"] for h in p.data.get("hreflang", []) if p.html and not hreflang_valid(h["lang"])]
        if bad:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "hreflang", bad, "hreflang_iso_codes")], f"Invalid hreflang value(s): {', '.join(bad)}.")


@rule("INTL-002", category="international", title="Missing hreflang return link", severity="medium",
      recommendation="Every page in an hreflang cluster must reference every alternate, including back to this page.",
      validation="Re-crawl both pages; each must list the other as an alternate.",
      false_positives="Only checked when the alternate page was crawled in this run.")
def hreflang_return(cd: CrawlData):
    for p in sorted(cd.pages.values(), key=lambda x: x.url):
        if not p.html:
            continue
        missing = []
        for h in p.data.get("hreflang", []):
            alt = cd.pages.get(h["href"])
            if h["href"] == p.url or alt is None or not alt.html:
                continue
            if p.url not in {x["href"] for x in alt.data.get("hreflang", [])}:
                missing.append(h["href"])
        if missing:
            yield Hit(p.url, [p.url] + missing, [cd.ev(m, "hreflang_return", "absent", "hreflang_reciprocity") for m in missing],
                      f"{len(missing)} alternate page(s) do not link back to this page.")


# ---------------------------------------------------------------- head metadata, social previews, links


def _home(cd: CrawlData) -> PageView | None:
    """The fetched HTML page the start URL resolves to (site-wide header/config checks are judged there)."""
    p = cd.pages.get(cd.chain(cd.start_url)[0][-1])
    return p if p and p.html else None


@rule("ONP-011", category="on_page", title="Meta refresh redirect or reload", severity="low", fix_risk="amber",
      recommendation="Replace meta refresh with a server-side 301/308 redirect, or remove the timed reload.",
      validation="Re-crawl; no <meta http-equiv=\"refresh\"> on indexable pages.")
def meta_refresh(cd: CrawlData):
    for p in cd.indexable_pages():
        if p.data.get("meta_refresh"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "meta_refresh", p.data["meta_refresh"], "meta_http_equiv_refresh")],
                      f"Page declares meta refresh “{p.data['meta_refresh']}”.")


@rule("ONP-012", category="on_page", title="Character encoding not declared", severity="low",
      recommendation="Declare UTF-8 in the Content-Type header and with <meta charset=\"utf-8\"> as the first head element.",
      validation="Re-crawl; a charset must be present in the header or a meta element.")
def missing_charset(cd: CrawlData):
    for p in cd.indexable_pages():
        if "charset" in p.data and not p.data["charset"]:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "charset", None, "charset_declared")], "No charset in Content-Type header or meta tags.")


@rule("ONP-013", category="on_page", title="Missing DOCTYPE (quirks-mode rendering)", severity="info", confidence=0.9,
      recommendation="Start the document with <!doctype html> so browsers use standards mode.",
      validation="Re-crawl; the document must declare a doctype.")
def missing_doctype(cd: CrawlData):
    for p in cd.indexable_pages():
        if "doctype" in p.data and not p.data["doctype"]:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "doctype", None, "doctype_declared")], "No DOCTYPE declaration.")


@rule("ONP-014", category="on_page", title="Deprecated HTML elements", severity="low", confidence=1.0,
      recommendation="Replace obsolete elements (font, center, marquee, frame...) with semantic HTML and CSS.",
      validation="Re-crawl; no obsolete elements in the document.")
def deprecated_tags(cd: CrawlData):
    for p in cd.indexable_pages():
        if tags := p.data.get("deprecated_tags"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "deprecated_tags", tags, "obsolete_html_elements")], f"Obsolete elements: {', '.join(tags)}.")


DESC_MAX = 160


@rule("ONP-015", category="on_page", title="Meta description longer than guidance", severity="info", confidence=0.6,
      recommendation=f"Guidance only: descriptions over roughly {DESC_MAX} characters are usually truncated in result snippets.",
      validation="Re-crawl and measure description length.", false_positives="Search engines often write their own snippet anyway.")
def long_description(cd: CrawlData):
    for p in cd.indexable_pages():
        if len(d := p.data.get("meta_description") or "") > DESC_MAX:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "description_length", len(d), "description_length_guidance")], f"Meta description is {len(d)} characters.")


INLINE_STYLE_LIMIT = 30


@rule("ONP-016", category="on_page", title="Heavy use of inline CSS", severity="info", confidence=0.6, effort="medium",
      recommendation="Move repeated inline style attributes into a stylesheet; it reduces HTML weight and eases maintenance.",
      validation=f"Re-crawl; fewer than {INLINE_STYLE_LIMIT} elements with a style attribute.")
def inline_css(cd: CrawlData):
    for p in cd.indexable_pages():
        if (n := p.data.get("inline_styles", 0)) >= INLINE_STYLE_LIMIT:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "inline_styles", n, "style_attribute_count")], f"{n} elements carry inline style attributes.")


SOCIAL_REQUIRED = ("og:title", "og:description", "og:image", "twitter:card")


@rule("SOC-001", category="social", title="Social preview metadata incomplete (Open Graph / Twitter card)", severity="info",
      confidence=0.9, recommendation="Add og:title, og:description, og:image and twitter:card so shared links show a controlled preview.",
      validation="Re-crawl; all four properties present.", false_positives="Pages never meant to be shared.")
def social_preview(cd: CrawlData):
    for p in cd.indexable_pages():
        if "open_graph" not in p.data:
            continue
        have = {f"og:{k}" for k, v in p.data["open_graph"].items() if v} | {f"twitter:{k}" for k, v in p.data.get("twitter_card", {}).items() if v}
        if missing := [k for k in SOCIAL_REQUIRED if k not in have]:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "missing_social_properties", missing, "open_graph_twitter_card")], f"Missing: {', '.join(missing)}.")


@rule("SITE-001", category="on_page", title="No favicon declared on the homepage", severity="info", confidence=0.8,
      recommendation="Declare an icon with <link rel=\"icon\" href=\"...\">; search results and browser tabs display it.",
      validation="Re-crawl the homepage; a rel=icon link must be present.",
      false_positives="A /favicon.ico at the root may still be picked up without a declaration.")
def missing_favicon(cd: CrawlData):
    if (p := _home(cd)) and "favicons" in p.data and not p.data["favicons"]:
        yield Hit("site", [p.url], [cd.ev(p.url, "favicons", [], "link_rel_icon")], "Homepage declares no favicon.")


@rule("LNK-003", category="links", title="External links open a new tab without rel=noopener", severity="info", confidence=0.6,
      recommendation="Add rel=\"noopener\" (or noreferrer) to target=\"_blank\" links to other origins.",
      validation="Re-crawl; external target=_blank links carry noopener or noreferrer.",
      false_positives="Current browsers imply noopener for target=_blank; older browsers do not.")
def unsafe_blank(cd: CrawlData):
    for p in cd.indexable_pages():
        if links := p.data.get("unsafe_blank_links"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "unsafe_blank_links", links[:20], "target_blank_rel")], f"{len(links)} external new-tab link(s) lack noopener.")


@rule("HTTP-006", category="indexability", title="Missing pages do not return 404", severity="medium", fix_risk="red", effort="medium",
      recommendation="Return HTTP 404 (or 410) for URLs that do not exist instead of 200 or a redirect to the homepage.",
      validation="Request a random non-existent URL; expect 404/410.")
def not_found_handling(cd: CrawlData):
    nf = cd.stats.get("not_found_probe") or {}
    if nf.get("status") and nf["status"] not in (404, 410):
        yield Hit("site", [], [{"source": "crawler", "observed_at": nf.get("fetched_at"), "url": nf["url"], "field": "status",
                                "value": nf["status"], "test": "random_url_404_probe"}],
                  f"A random non-existent URL returned HTTP {nf['status']}{' to ' + nf['location'] if nf.get('location') else ''}.")


@rule("IDX-008", category="images", title="Images excluded from indexing (noimageindex)", severity="info", fix_risk="red", confidence=1.0,
      recommendation="Confirm this is intended. noimageindex in meta robots or X-Robots-Tag keeps the page's images out of image search.",
      validation="Re-crawl; check meta robots and X-Robots-Tag for noimageindex.")
def no_image_index(cd: CrawlData):
    for p in cd.indexable_pages():
        if p.data.get("noimageindex"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "meta_robots", p.data.get("meta_robots"), "noimageindex_directive")], "Page sets noimageindex.")


@rule("AEO-002", category="aeo", title="llms.txt is missing or malformed (optional)", severity="info", confidence=0.5, fix_risk="green",
      recommendation="Optional: publish /llms.txt as a markdown index of your key pages (llmstxt.org). It is a voluntary proposal; "
                     "no answer engine has documented that it affects crawling, inclusion or citation.",
      validation="Re-fetch /llms.txt; expect 200 text with one H1 and H2 sections of markdown links.",
      false_positives="Choosing not to publish llms.txt is a valid decision; accept the risk.")
def llms_txt(cd: CrawlData):
    rec = cd.stats.get("llms_txt")
    if not rec:
        return
    check = rec.get("check")
    if not check or not check["valid"]:
        obs = f"/llms.txt returned HTTP {rec.get('status')}" if not check else f"/llms.txt has format problems: {'; '.join(check['problems'][:3])}"
        yield Hit("site", [], [{"source": "crawler", "observed_at": rec.get("fetched_at"), "url": rec["url"], "field": "llms_txt",
                                "value": check["problems"] if check else rec.get("status"), "test": "llms_txt_format"}], obs + ".")


# ---------------------------------------------------------------- performance (single-fetch evidence, not field data)

HTML_MAX_BYTES, DOM_MAX, SLOW_MS, LAZY_MIN_IMAGES = 500_000, 1500, 1500, 6


@rule("PERF-001", category="performance", title="Large HTML document", severity="low", effort="medium",
      recommendation="Reduce HTML weight: remove inlined data, repeated markup and unused embedded scripts/styles.",
      validation=f"Re-crawl; decoded HTML under {HTML_MAX_BYTES // 1000} kB.")
def large_html(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and p.data.get("html_bytes", 0) > HTML_MAX_BYTES:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "html_bytes", p.data["html_bytes"], "decoded_html_size")], f"HTML is {p.data['html_bytes'] // 1000} kB.")


@rule("PERF-002", category="performance", title="Excessive DOM size", severity="low", effort="high", confidence=0.8,
      recommendation="Simplify the page structure; very large DOMs slow rendering and interaction.",
      validation=f"Re-crawl; fewer than {DOM_MAX} elements (Lighthouse warns at about 1,400).")
def dom_size(cd: CrawlData):
    for p in cd.indexable_pages():
        if p.data.get("dom_elements", 0) > DOM_MAX:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "dom_elements", p.data["dom_elements"], "element_count")], f"{p.data['dom_elements']} DOM elements.")


@rule("PERF-003", category="performance", title="Render-blocking scripts in <head>", severity="low", effort="medium", confidence=0.8,
      recommendation="Add defer or async to head scripts that do not need to run before first paint, or move them to the end of body.",
      validation="Re-crawl; head scripts with src carry defer/async or type=module.")
def render_blocking(cd: CrawlData):
    for p in cd.indexable_pages():
        if scripts := p.data.get("render_blocking_scripts"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "render_blocking_scripts", scripts[:20], "head_script_defer_async")], f"{len(scripts)} blocking script(s) in head.")


@rule("PERF-004", category="performance", title="HTML served without compression", severity="medium", fix_risk="amber", effort="low",
      recommendation="Enable gzip or Brotli compression for text responses at the server or CDN.",
      validation="Re-fetch the homepage with Accept-Encoding; expect Content-Encoding gzip/br/zstd.")
def no_compression(cd: CrawlData):
    p = _home(cd)
    if p and "response_headers" in p.data and p.data.get("html_bytes", 0) > 1400 and not p.data["response_headers"].get("content_encoding"):
        yield Hit("site", [p.url], [cd.ev(p.url, "content_encoding", None, "response_compression")],
                  f"Homepage ({p.data['html_bytes'] // 1000} kB) returned without Content-Encoding.")


@rule("PERF-005", category="performance", title="Slow server response (single sample)", severity="low", effort="high", confidence=0.5,
      recommendation="Investigate server time (caching, database, hosting). Confirm with PageSpeed/CrUX field data before acting.",
      validation=f"Re-crawl; full HTML response under {SLOW_MS} ms.", false_positives="One sample from the crawler's network; transient load.")
def slow_response(cd: CrawlData):
    for p in cd.indexable_pages():
        if (ms := p.data.get("elapsed_ms") or 0) > SLOW_MS:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "elapsed_ms", ms, "crawler_response_time")], f"HTML response took {ms} ms.")


@rule("IMG-001", category="images", title="Many images and none lazy-loaded", severity="info", confidence=0.6,
      recommendation="Add loading=\"lazy\" to below-the-fold images; keep the main above-the-fold image eager.",
      validation=f"Re-crawl; pages with {LAZY_MIN_IMAGES}+ images use loading=lazy on some of them.")
def no_lazy_images(cd: CrawlData):
    for p in cd.indexable_pages():
        n = len(p.data.get("images", []))
        if n >= LAZY_MIN_IMAGES and "lazy_images" in p.data and not p.data["lazy_images"]:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "images", n, "img_loading_lazy")], f"{n} images, none with loading=lazy.")



LARGE_IMAGE_PX = 1200


@rule("IMG-002", category="images", title="Likely main image is lazy-loaded", severity="low", confidence=0.6,
      recommendation="Load the first, above-the-fold image eagerly and consider fetchpriority=\"high\"; keep lazy loading for images further down.",
      validation="Re-crawl; the first image on the page has no loading=lazy (or is marked fetchpriority=high).")
def main_image_lazy(cd: CrawlData):
    for p in cd.indexable_pages():
        imgs = p.data.get("images") or []
        first = imgs[0] if imgs else None
        if first and first.get("loading") == "lazy" and first.get("fetchpriority") != "high":
            yield Hit(p.url, [p.url], [cd.ev(p.url, "images[0]", first.get("src"), "first_img_not_lazy")],
                      f"The first image ({first.get('src')}) is lazy-loaded, which can delay the largest visible element.")


@rule("IMG-003", category="images", title="Large images without responsive variants", severity="info", confidence=0.6,
      recommendation="Serve srcset/sizes (or <picture>) for wide images so phones download a smaller file; keep the original as the largest variant.",
      validation=f"Re-crawl; images declared {LARGE_IMAGE_PX}px or wider carry srcset or sit in a <picture> element.")
def large_without_srcset(cd: CrawlData):
    for p in cd.indexable_pages():
        wide = []
        for i in p.data.get("images") or []:
            w = str(i.get("width") or "")
            if w.isdigit() and int(w) >= LARGE_IMAGE_PX and not i.get("srcset"):
                wide.append(i.get("src"))
        if wide:
            yield Hit(p.url, [p.url], [cd.ev(p.url, "images", wide[:5], "wide_img_has_srcset")],
                      f"{len(wide)} image(s) at least {LARGE_IMAGE_PX}px wide have no srcset.")

# ---------------------------------------------------------------- security headers and exposure

_VERSIONED = re.compile(r"/\s*\d")


@rule("SEC-003", category="security", title="HSTS header missing on HTTPS homepage", severity="low", fix_risk="red", effort="low",
      recommendation="Send Strict-Transport-Security (e.g. max-age=31536000) after confirming every subdomain serves HTTPS.",
      validation="Re-fetch the homepage; expect a Strict-Transport-Security header.")
def no_hsts(cd: CrawlData):
    p = _home(cd)
    if p and p.url.startswith("https://") and "response_headers" in p.data and not p.data["response_headers"].get("strict_transport_security"):
        yield Hit("site", [p.url], [cd.ev(p.url, "strict-transport-security", None, "hsts_header")], "No HSTS header on the HTTPS homepage.")


@rule("SEC-004", category="security", title="Recommended security headers missing", severity="info", fix_risk="red", confidence=0.8,
      recommendation="Consider Content-Security-Policy, Referrer-Policy and X-Content-Type-Options: nosniff. Test CSP in report-only mode first.",
      validation="Re-fetch the homepage and inspect response headers.")
def security_headers(cd: CrawlData):
    p = _home(cd)
    if not p or "response_headers" not in p.data:
        return
    h = p.data["response_headers"]
    missing = [n for n, ok in (("Content-Security-Policy", h.get("content_security_policy")), ("Referrer-Policy", h.get("referrer_policy")),
                                ("X-Content-Type-Options", h.get("x_content_type_options"))) if not ok]
    if missing:
        yield Hit("site", [p.url], [cd.ev(p.url, "missing_headers", missing, "security_response_headers")], f"Missing: {', '.join(missing)}.")


@rule("SEC-005", category="security", title="Server software version disclosed", severity="info", fix_risk="amber", confidence=0.9,
      recommendation="Remove version numbers from the Server header and drop X-Powered-By to reduce fingerprinting.",
      validation="Re-fetch the homepage; Server has no version and X-Powered-By is absent.")
def server_signature(cd: CrawlData):
    p = _home(cd)
    h = p.data.get("response_headers", {}) if p else {}
    exposed = {k: v for k, v in (("server", h.get("server")), ("x-powered-by", h.get("x_powered_by")))
               if v and (k == "x-powered-by" or _VERSIONED.search(v))}
    if exposed:
        yield Hit("site", [p.url], [cd.ev(p.url, "headers", exposed, "server_signature")], f"Headers disclose {exposed}.")


@rule("SEC-006", category="security", title="Form submits over insecure HTTP", severity="medium", fix_risk="amber",
      recommendation="Point form actions at https:// URLs and serve login forms only over HTTPS.",
      validation="Re-crawl; no form action uses http:// and no password field on an http page.")
def insecure_forms(cd: CrawlData):
    for p in cd.pages.values():
        if p.html and (forms := p.data.get("insecure_forms")):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "insecure_forms", forms, "form_action_scheme")], f"{len(forms)} form(s) submit insecurely.",
                      severity="high" if any(f["password"] for f in forms) else None)


@rule("SEC-007", category="security", title="Plain-text email addresses in page content", severity="info", confidence=0.7,
      recommendation="Use a contact form or obfuscate addresses if spam harvesting is a concern.",
      validation="Re-crawl; no raw email addresses in visible main content.", false_positives="Publishing an address is often intentional.")
def plaintext_emails(cd: CrawlData):
    for p in cd.indexable_pages():
        if emails := p.data.get("plaintext_emails"):
            yield Hit(p.url, [p.url], [cd.ev(p.url, "emails", emails[:10], "visible_email_pattern")], f"{len(emails)} plain-text email address(es).")


# ---------------------------------------------------------------- runner


def run_rules(cd: CrawlData) -> tuple[list[tuple[Rule, Hit]], dict[str, str]]:
    hits, errors = [], {}
    for r in RULES.values():
        try:
            hits += [(r, h) for h in r.fn(cd)]
        except Exception as e:  # one broken rule must not sink the audit; surfaced in run stats
            errors[r.id] = f"{type(e).__name__}: {e}"
    return hits, errors


def catalogue() -> list[dict]:
    return [{k: v for k, v in r.__dict__.items() if k != "fn"} for r in RULES.values()]
