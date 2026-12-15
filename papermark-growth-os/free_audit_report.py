"""Free audit report: turns crawl findings, Search Console, GA4 and PageSpeed data into one interpreted report.

Pure functions only (no I/O), so every number on the report can be tested. Nothing here calls an LLM: every sentence
is a fixed template filled with measured numbers, and every score has a written formula (see PILLARS).
"""
from __future__ import annotations

from collections import Counter
from urllib.parse import urlsplit

CTR = [31.7, 24.7, 18.7, 13.6, 9.5, 6.2, 4.2, 3.1, 3.0, 2.8]  # typical organic click rate (%) by position 1-10, as in rank_routes
SAMPLE_URLS = 5  # the full affected-URL list is part of the paid product

# ---------------- plain-English fields (static, written once) ----------------
SEV = {  # severity -> what it means for the business owner
    "critical": ("Critical", "Can stop Google from showing your site at all. Fix first."),
    "high": ("High", "Costs you rankings or visitors on the pages affected."),
    "medium": ("Medium", "Weakens your pages against competitors."),
    "low": ("Low", "Small polish item: worth fixing when convenient."),
    "info": ("Info", "Good to know. May be intentional."),
}
EFFORT = {"low": "Quick fix (under an hour)", "medium": "A few hours of developer time", "high": "A development project"}
AREAS = {  # the questions a business owner actually asks; every rule category and data check falls into one
    "found": ("Can Google find your pages?", "If search engines cannot reach or index a page, it can never rank or bring visitors.",
              ("crawlability", "indexability", "links", "rendering", "international")),
    "click": ("Will people click your result?", "Titles, descriptions and content decide whether a searcher picks you over the result above.",
              ("on_page", "content", "images", "social", "structured_data")),
    "trust": ("Is your site fast, safe and mobile-friendly?", "Google ranks slow, insecure or broken-on-mobile pages lower, and visitors leave them.",
              ("performance", "security", "mobile")),
    "ai": ("Are you ready for AI answers?", "ChatGPT, Perplexity and Google AI Overviews can only recommend sites their crawlers can read.",
           ("aeo",)),
    "results": ("Is search bringing you results?", "Being indexed isn't enough: people need to see you, click, and stay.", ()),
}
AREA_OF = {cat: a for a, (_, _, cats) in AREAS.items() for cat in cats}
PLAIN = {  # rule id -> headline a non-SEO understands; the engine's own title is kept as the technical name
    "IDX-007": "Search engines can't read your robots.txt, so they may skip your whole site",
    "CRAWL-001": "Your robots.txt tells Google not to visit your homepage",
    "AEO-001": "AI assistants (ChatGPT, Perplexity, Claude) are blocked from reading your site",
    "IDX-001": "Pages you ask Google to index are also marked 'do not index'",
    "IDX-002": "Pages in your sitemap are blocked from Google",
    "IDX-003": "Your sitemap lists pages that are broken or redirected",
    "IDX-004": "Pages point Google to a 'main version' that can't be indexed",
    "IDX-005": "Pages give Google mixed signals about their main version",
    "IDX-006": "Your sitemap lists an alternate instead of its preferred page",
    "HTTP-001": "Broken links: visitors and Google hit 'page not found'",
    "HTTP-002": "Pages are crashing with server errors",
    "HTTP-003": "Links bounce through several redirects before loading",
    "HTTP-004": "Pages redirect in an endless loop and never load",
    "HTTP-005": "Your own links point to old addresses that redirect",
    "ONP-001": "Pages have no title in Google results",
    "ONP-002": "Several pages share the same title, so Google can't tell them apart",
    "ONP-003": "Page titles are too short or get cut off in Google",
    "ONP-004": "Pages have no description for Google to show",
    "ONP-005": "Several pages share the same Google description",
    "ONP-006": "Pages have no main heading",
    "ONP-007": "Pages have more than one main heading",
    "ONP-008": "Pages don't say which language they are in",
    "ONP-009": "Pages are not set up for mobile screens",
    "ONP-010": "Images have no text description (hurts Google Images and accessibility)",
    "LNK-001": "Pages exist but nothing on your site links to them",
    "LNK-002": "Pages are buried too many clicks deep",
    "SEC-001": "The insecure http:// version of your site doesn't switch to https://",
    "SEC-002": "Secure pages load insecure files (browser warnings)",
    "SD-001": "Your rich-result code (schema) is broken",
    "SD-002": "Your schema is missing details Google needs for star ratings, FAQs and similar results",
    "CNT-001": "Pages are exact copies of each other",
    "CNT-002": "Pages are almost identical to each other",
    "CNT-003": "Pages have too little content to rank",
    "CNT-004": "'Not found' pages pretend to be normal pages",
    "JS-001": "Content only appears after JavaScript runs, so some crawlers see a blank page",
    "INTL-001": "Language and country tags use invalid codes",
    "INTL-002": "Language versions of pages don't link back to each other",
    "ONP-011": "Pages use an old-style automatic redirect or refresh",
    "ONP-012": "Pages don't declare their text encoding (characters may display wrong)",
    "ONP-013": "Pages are missing the HTML declaration browsers expect",
    "ONP-014": "Pages use outdated HTML tags",
    "ONP-015": "Google descriptions are too long and get cut off",
    "ONP-016": "Heavy inline styling slows pages down",
    "SOC-001": "Links shared on social media show no proper preview",
    "SITE-001": "Your site has no browser-tab icon (favicon)",
    "LNK-003": "External links open in a new tab without a safety attribute",
    "HTTP-006": "Missing pages don't return a proper 'not found' response",
    "IDX-008": "Your images are hidden from Google Images",
    "AEO-002": "No llms.txt guide for AI assistants (optional)",
    "PERF-001": "Pages are very heavy to download",
    "PERF-002": "Pages are built from too many elements, which slows browsers",
    "PERF-003": "Scripts block the page from showing quickly",
    "PERF-004": "Pages are sent uncompressed, so they load slower",
    "PERF-005": "Your server is slow to respond",
    "IMG-001": "All images load at once instead of as visitors scroll",
    "IMG-002": "The main image is set to load late, which delays the page",
    "IMG-003": "Large images are sent at full size to phones",
    "SEC-003": "Browsers aren't told to always use your secure connection",
    "SEC-004": "Recommended security protections are missing",
    "SEC-005": "Your server reveals its software version to attackers",
    "SEC-006": "A form sends visitor data without encryption",
    "SEC-007": "Email addresses are exposed to spam bots",
}


def grade(score: float | None) -> str:
    if score is None:
        return "?"
    for cut, letter in ((90, "A"), (75, "B"), (60, "C"), (40, "D")):
        if score >= cut:
            return letter
    return "F"



# ---------------- helpers ----------------
SEV_ORDER = list(SEV)
PENALTY = {"critical": 25, "high": 10, "medium": 4, "low": 1.5, "info": 0}
SCORING_VERSION = 2
STRICT_PENALTY = {"critical": 40, "high": 20, "medium": 8, "low": 4, "info": 0}
STRICT_FORMULA = (
    "Start at 100. Deduct up to 40 points per critical problem, 20 per high, 8 per medium, and 4 per low. "
    "Info costs 0. Page-level problems count for 75% of the deduction plus up to 25% based on the share of "
    "checked URLs affected. Sitewide problems count in full. Round the result and keep it at or above zero."
)


def sev_rank(s: str) -> int:
    return SEV_ORDER.index(s) if s in SEV_ORDER else 9


def path_of(u: str) -> str:
    """URL or GA4 landing path -> comparable path, so Search Console pages, GA4 pages and crawled URLs line up."""
    p = urlsplit(u if "//" in u else "https://x" + (u if u.startswith("/") else "/" + u))
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def expected_ctr(position: float) -> float:
    return CTR[max(1, round(position)) - 1] if position and position <= 10 else 0.0


def issue(rule: str, *, source: str, severity: str, area: str, headline: str, technical: str, found: str, fix: str,
          effort: str = "low", count: int = 1, unit: str = "page", examples=(), sitewide: bool = False, priority: float = 0.0) -> dict:
    sev_label, impact = SEV[severity]
    return {
        "id": rule, "rule": rule, "source": source, "headline": headline, "technical_name": technical,
        "severity": severity, "severity_label": sev_label, "impact": impact,
        "area": area, "area_label": AREAS[area][0], "why_it_matters": AREAS[area][1],
        "what_we_found": found, "how_to_fix": fix, "effort": EFFORT.get(effort, effort),
        "pages_affected": count, "unit": unit, "sitewide": sitewide, "sample_urls": list(examples)[:SAMPLE_URLS],
        "examples_label": "Where" if unit == "page" else "Searches", "priority": priority, "traffic": None,
    }


# ---------------- crawl findings -> plain issues ----------------
def plain_issue(f: dict) -> dict:
    urls = f["affected_urls"] or ([] if f["target"] == "site" else [f["target"]])
    i = issue(f["rule_id"], source="crawl", severity=f["severity"] if f["severity"] in SEV else "info",
              area=AREA_OF.get(f["category"], "click"), headline=PLAIN.get(f["rule_id"], f["title"]), technical=f["title"],
              found=f["observation"], fix=f["recommendation"], effort=f["effort"], count=f["affected_count"] or (0 if f["target"] == "site" else 1),
              examples=urls, sitewide=f["target"] == "site", priority=f["priority"])
    i["id"] = f["fingerprint"]
    return i


def group_by_rule(findings: list[dict], clicks: dict | None = None, sessions: dict | None = None) -> list[dict]:
    """The engine stores one finding per URL; a buyer wants one problem per rule with the pages it touches,
    and, when Google data is connected, the search traffic those pages get."""
    groups: dict[str, list[dict]] = {}
    for f in findings:
        groups.setdefault(f["rule_id"], []).append(f)
    out = []
    for fs in groups.values():
        fs.sort(key=lambda f: -f["priority"])
        sev = min((f["severity"] for f in fs), key=sev_rank)
        sitewide = any(f["target"] == "site" for f in fs)
        urls = list(dict.fromkeys(u for f in fs for u in (f["affected_urls"] or ([] if f["target"] == "site" else [f["target"]]))))
        i = plain_issue({**fs[0], "severity": sev})
        i.update(
            pages_affected=len(urls) or (0 if sitewide else len(fs)),
            sitewide=sitewide and not urls,
            sample_urls=urls[:SAMPLE_URLS],
            what_we_found=fs[0]["observation"] + (f" The same problem appears on {len(fs) - 1} more page(s)." if len(fs) > 1 else ""),
        )
        if clicks is not None or sessions is not None:
            paths = {path_of(u) for u in urls}
            i["traffic"] = {"clicks": round(sum((clicks or {}).get(p, 0) for p in paths)),
                            "sessions": round(sum((sessions or {}).get(p, 0) for p in paths))}
        out.append(i)
    return out


# ---------------- Google data -> summaries ----------------
def gsc_summary(totals: dict, pages: list[dict], queries: list[dict], sitemaps: list[dict], inspections: list[dict], start_url: str) -> dict:
    low_ctr, near = [], []
    for q in queries:
        pos, imp, ctr = q["position"], q["impressions"], q["ctr"] * 100
        exp = expected_ctr(pos)
        if imp >= 100 and pos <= 10 and ctr < exp / 2:
            low_ctr.append({"query": q["keys"][0], "position": round(pos, 1), "impressions": imp, "ctr": round(ctr, 1),
                            "expected_ctr": exp, "missed_clicks": round(imp * (exp - ctr) / 100)})
        elif 10 < pos <= 20 and imp >= 50:
            near.append({"query": q["keys"][0], "position": round(pos, 1), "impressions": imp, "ctr": round(ctr, 1)})
    q_imp = sum(q["impressions"] for q in queries)
    home = path_of(start_url)
    return {
        "status": "ok",
        "totals": {"clicks": round(totals.get("clicks", 0)), "impressions": round(totals.get("impressions", 0)),
                   "ctr": round(totals.get("ctr", 0) * 100, 1), "position": round(totals.get("position", 0), 1)},
        "page1_share": round(100 * sum(q["impressions"] for q in queries if q["position"] <= 10) / q_imp, 1) if q_imp else 0.0,
        "inspected": len(inspections),
        "indexed": sum(i["verdict"] == "PASS" for i in inspections),
        "home_indexed": all(i["verdict"] == "PASS" for i in inspections if path_of(i["url"]) == home),
        "not_indexed": [i for i in inspections if i["verdict"] != "PASS"],
        "canonical_mismatch": [i for i in inspections if i.get("google_canonical") and i.get("user_canonical")
                               and i["google_canonical"] != i["user_canonical"]],
        "low_ctr": sorted(low_ctr, key=lambda x: -x["missed_clicks"])[:10],
        "almost_page_one": sorted(near, key=lambda x: -x["impressions"])[:10],
        "sitemap_problems": [s for s in sitemaps if s["errors"] or s["warnings"]],
        "top_pages": [{"url": p["keys"][0], "clicks": round(p["clicks"]), "impressions": round(p["impressions"]), "position": round(p["position"], 1)}
                      for p in sorted(pages, key=lambda p: -p["clicks"])[:10]],
        "page_clicks": {path_of(p["keys"][0]): round(p["clicks"]) for p in pages if p["clicks"]},
    }


def ga_summary(channels: dict[str, float], landing: list[dict]) -> dict:
    total = sum(channels.values())
    organic = channels.get("Organic Search", 0)
    s = sum(p["sessions"] for p in landing)
    return {
        "status": "ok", "sessions": round(total), "organic_sessions": round(organic),
        "organic_share": round(100 * organic / total, 1) if total else 0.0,
        "engagement": round(sum(p["sessions"] * p["engagement_rate"] for p in landing) / s, 1) if s else None,
        "top_organic_pages": landing[:10],
        "low_engagement": [p for p in landing if p["sessions"] >= 20 and p["engagement_rate"] < 40][:10],
        "landing_sessions": {path_of(p["page"]): p["sessions"] for p in landing},
    }


def _rate(value, good, poor):
    if value is None:
        return None
    return "good" if value <= good else "poor" if value > poor else "needs work"


def speed_summary(p: dict) -> dict:
    """PageSpeed (aeo_routes.psi output) rated with Google's Core Web Vitals thresholds."""
    lab, field = p["lab"], p["field"]
    lcp, cls, tbt = lab.get("largest-contentful-paint"), lab.get("cumulative-layout-shift"), lab.get("total-blocking-time")
    inp = (field.get("INTERACTION_TO_NEXT_PAINT") or {}).get("p75")

    def m(key, name, raw, shown, good, poor, hint):
        return {"key": key, "name": name, "raw": raw, "value": shown, "rating": _rate(raw, good, poor), "hint": hint}

    return {
        "status": "ok", "score": p["scores"].get("performance"), "seo_score": p["scores"].get("seo"), "real_users": bool(field),
        "metrics": [
            m("lcp", "Main content shows (LCP)", lcp, None if lcp is None else f"{lcp / 1000:.1f}s", 2500, 4000, "Good is under 2.5 seconds"),
            m("cls", "Layout jumping (CLS)", cls, None if cls is None else f"{cls:.2f}", 0.1, 0.25, "Good is under 0.10"),
            m("tbt", "Page frozen while loading (TBT)", tbt, None if tbt is None else f"{tbt:.0f}ms", 200, 600, "Good is under 200ms"),
            m("inp", "Reacts to taps, real users (INP)", inp, None if inp is None else f"{inp}ms", 200, 500, "Good is under 200ms"),
        ],
        "opportunities": [{"title": o["title"], "saves": o["display"]} for o in p["opportunities"][:5]],
    }


# ---------------- Google data and speed -> issues ----------------
COVERAGE_FIX = (  # Google's coverage wording -> what to do about it
    ("crawled - currently not indexed", "Google visited the page but decided it isn't worth indexing yet. Make the content more substantial and "
                                        "unique, and link to it from your important pages."),
    ("discovered - currently not indexed", "Google knows the page exists but hasn't visited it. Link to it from your homepage or menu and "
                                           "make sure it is in your sitemap."),
    ("duplicate", "Google treats the page as a copy of another. Make the content unique, or point a canonical tag at the main version."),
    ("noindex", "The page tells Google not to index it. Remove the noindex tag if it should appear in search."),
    ("robots.txt", "robots.txt blocks Google from the page. Remove that rule if the page should appear in search."),
    ("redirect", "This address redirects. Link to, and list in your sitemap, the final address instead."),
    ("soft 404", "Google thinks the page is empty or an error page. Add real content, or return a proper 404."),
    ("not found", "The page returns 'not found'. Restore it, or redirect it to the closest live page."),
    ("server error", "Your server failed when Google visited. Check your hosting error logs for this address."),
    ("unknown to google", "Google has never seen this page. Add it to your sitemap and link to it from pages Google already knows."),
)


def coverage_fix(reason: str) -> str:
    r = reason.lower()
    return next((fix for key, fix in COVERAGE_FIX if key in r), "Open this page in Search Console's URL Inspection tool and follow Google's guidance.")


SPEED_TEXT = {  # metric -> (headline, fix)
    "lcp": ("Your main content takes {v} to appear on mobile",
            "Compress and resize the main image, serve it as WebP or AVIF, preload it, and remove render-blocking scripts."),
    "cls": ("Your page layout jumps around while it loads",
            "Give images, videos and ads fixed width and height, and don't insert content above what's already shown."),
    "tbt": ("Your page freezes for {v} while loading on mobile",
            "Remove unused JavaScript, delay third-party scripts (chat, trackers) until after load, and split large bundles."),
    "inp": ("Your page reacts slowly when real visitors tap ({v})",
            "Break up long JavaScript tasks and reduce the work done on each click or tap."),
}


def _gsc_issues(gsc: dict, domain: str, start_url: str) -> list[dict]:
    out = []
    if not gsc["totals"]["impressions"]:
        out.append(issue("GSC-INVISIBLE", source="search_console", severity="critical", area="found",
                         headline="Google hasn't shown your site for a single search in 28 days", technical="Zero impressions",
                         found="Search Console recorded 0 impressions for the last 28 days.",
                         fix=f"Check the site is indexed (search 'site:{domain}' on Google), submit your sitemap in Search Console, "
                             "and fix the critical problems below first.", sitewide=True, count=0, priority=100))
    reasons: dict[str, list[str]] = {}
    for i in gsc["not_indexed"]:
        reasons.setdefault(i["coverage"] or "Not indexed", []).append(i["url"])
    for reason, urls in reasons.items():
        home = any(path_of(u) == path_of(start_url) for u in urls)
        out.append(issue("GSC-IDX:" + reason, source="search_console", severity="critical" if home else "high", area="found",
                         headline=(f"Google isn't indexing your homepage: “{reason}”" if home else
                                   f"Google isn't indexing {len(urls)} page{'s' if len(urls) > 1 else ''}: “{reason}”"),
                         technical=f"URL Inspection: {reason}",
                         found=f"We asked Google about {gsc['inspected']} of your pages. For {len(urls)}, Google's answer was “{reason}”.",
                         fix=coverage_fix(reason), effort="medium", count=len(urls), examples=urls, priority=100 if home else 70))
    if gsc["canonical_mismatch"]:
        cm = gsc["canonical_mismatch"]
        out.append(issue("GSC-CANON", source="search_console", severity="medium", area="found",
                         headline=f"Google ignores your chosen main version on {len(cm)} page(s)",
                         technical="Google-selected canonical differs from user-declared canonical",
                         found="; ".join(f"{i['url']}: you said {i['user_canonical']}, Google chose {i['google_canonical']}" for i in cm[:3]),
                         fix="Make the canonical tag, internal links and sitemap all point to the same address, and remove near-duplicate copies.",
                         effort="medium", count=len(cm), examples=[i["url"] for i in cm], priority=30))
    for s in gsc["sitemap_problems"]:
        out.append(issue("GSC-SITEMAP:" + s["path"], source="search_console", severity="high" if s["errors"] else "medium", area="found",
                         headline="Google found errors in your sitemap", technical="Sitemap errors reported by Search Console",
                         found=f"{s['path']}: {s['errors']} error(s) and {s['warnings']} warning(s) when Google last read it.",
                         fix="Open Sitemaps in Search Console to see each error. List only live, indexable, final URLs, then resubmit.",
                         examples=[s["path"]], priority=50))
    if gsc["low_ctr"]:
        q = gsc["low_ctr"]
        missed = sum(x["missed_clicks"] for x in q)
        out.append(issue("GSC-CTR", source="search_console", severity="medium", area="results",
                         headline=f"You rank on page 1 for {len(q)} searches, but people rarely click",
                         technical="Click-through rate below half the typical rate for the position",
                         found=f"For example “{q[0]['query']}”: position {q[0]['position']}, {q[0]['ctr']}% clicked, where about "
                               f"{q[0]['expected_ctr']}% is typical. Across these searches that is about {missed:,} missed clicks in 28 days.",
                         fix="Rewrite the page title and meta description for these searches: match what people searched, add a clear "
                             "benefit or number, and add structured data so you qualify for richer results.",
                         count=len(q), unit="search", examples=[x["query"] for x in q], priority=40 + missed / 10))
    if gsc["almost_page_one"]:
        q = gsc["almost_page_one"]
        out.append(issue("GSC-NEAR", source="search_console", severity="low", area="results",
                         headline=f"{len(q)} searches where you're just off page 1",
                         technical="Average position 11-20 with meaningful impressions",
                         found=f"For example “{q[0]['query']}”: position {q[0]['position']}, shown {q[0]['impressions']:,} times. "
                               "Page 2 gets very few clicks.",
                         fix="Improve the page that ranks for each search: answer the question more completely, link to it from your "
                             "strongest pages, and earn a few relevant links.",
                         effort="medium", count=len(q), unit="search", examples=[x["query"] for x in q], priority=20))
    return out


def _ga_issues(ga: dict) -> list[dict]:
    out = []
    if ga["sessions"] >= 100 and ga["organic_share"] < 20:
        out.append(issue("GA-ORGANIC", source="analytics", severity="medium", area="results",
                         headline=f"Only {ga['organic_share']}% of your visitors come from search engines",
                         technical="Organic Search share of sessions below 20%",
                         found=f"{ga['organic_sessions']:,} of {ga['sessions']:,} visits in 28 days came from organic search.",
                         fix="Fix the indexing and click-rate problems in this report first, then publish pages that answer the "
                             "questions your customers search for.", effort="high", sitewide=True, count=0, priority=35))
    if ga["low_engagement"]:
        p = ga["low_engagement"]
        out.append(issue("GA-ENGAGE", source="analytics", severity="medium", area="results",
                         headline=f"Search visitors leave {len(p)} page(s) quickly",
                         technical="GA4 engagement rate below 40% for organic landing pages",
                         found=f"For example {p[0]['page']}: {p[0]['sessions']:,} search visits, only {p[0]['engagement_rate']}% engaged.",
                         fix="Check each page matches what people searched for: put the answer near the top, speed up loading, "
                             "and add a clear next step.", effort="medium", count=len(p), examples=[x["page"] for x in p], priority=30))
    return out


def _speed_issues(speed: dict, start_url: str) -> list[dict]:
    tips = "; ".join(f"{o['title']} ({o['saves']})" if o["saves"] else o["title"] for o in speed["opportunities"][:3])
    out = []
    for m in speed["metrics"]:
        if m["rating"] in ("poor", "needs work"):
            head, fix = SPEED_TEXT[m["key"]]
            out.append(issue("PSI-" + m["key"].upper(), source="pagespeed", severity="high" if m["rating"] == "poor" else "medium",
                             area="trust", headline=head.format(v=m["value"]), technical=m["name"],
                             found=f"Google measured {m['value']} on your homepage ({m['hint'].lower()}). Rated: {m['rating']}.",
                             fix=fix + (f" Google's top suggestions: {tips}." if tips else ""), effort="medium",
                             examples=[start_url], priority=55 if m["rating"] == "poor" else 25))
    return out


def data_issues(gsc: dict | None, ga: dict | None, speed: dict | None, domain: str, start_url: str) -> list[dict]:
    out = []
    if gsc and gsc["status"] == "no_property":
        out.append(issue("GSC-SETUP", source="search_console", severity="high", area="found",
                         headline="Your site isn't set up in Google Search Console", technical="No verified Search Console property",
                         found=f"The Google account you connected has no verified Search Console property for {domain}.",
                         fix="Add and verify the site at search.google.com/search-console (a DNS record is the most reliable method). "
                             "It is free, and it is how Google reports problems to you.", sitewide=True, count=0, priority=60))
    if gsc and gsc["status"] == "ok":
        out += _gsc_issues(gsc, domain, start_url)
    if ga and ga["status"] == "no_property":
        out.append(issue("GA-SETUP", source="analytics", severity="medium", area="results",
                         headline="No Google Analytics tracking found for this site", technical="No GA4 web stream for the domain",
                         found=f"None of the Google Analytics 4 properties in your account has a web stream for {domain}.",
                         fix="Create a GA4 property and add its tag (or Google Tag Manager) to every page, so you can see which "
                             "visitors arrive from search and what they do.", sitewide=True, count=0, priority=30))
    if ga and ga["status"] == "ok":
        out += _ga_issues(ga)
    if speed and speed.get("status") == "ok":
        out += _speed_issues(speed, start_url)
    return out


# ---------------- scores ----------------
PILLARS = {  # key: (label, weight, formula shown on the report)
    "technical": ("Technical health", 30, "100 minus points per crawl problem (critical 25, high 10, medium 4, low 1.5), scaled by the share of pages affected."),
    "indexing": ("Indexing", 25, "Share of checked pages Google has indexed, minus 10 per sitemap with errors. Capped at 20 if the homepage isn't indexed."),
    "visibility": ("Search visibility", 20, "Half from your click rate versus the typical rate for your average position, half from the share of your appearances on page 1."),
    "speed": ("Mobile speed", 15, "Google PageSpeed performance score on mobile."),
    "engagement": ("Visitor engagement", 10, "Engagement rate of visitors from search; 60% or more scores 100."),
    "authority": ("Link authority", 10, "Ahrefs Domain Rating or Semrush Authority Score, doubled and capped at 100 (50+ is strong for most businesses)."),
}
NOT_MEASURED = {
    "indexing": "Not measured: connect Google to measure this.",
    "visibility": "Not measured: connect Google to measure this.",
    "speed": "Not measured: Google's speed test didn't return a result.",
    "engagement": "Not measured: needs Google Analytics 4 data from search visitors.",
    "authority": "Not measured: add an Ahrefs or Semrush key to measure this.",
}


def pillars(crawl_issues: list[dict], pages_checked: int, gsc: dict | None, ga: dict | None, speed: dict | None,
            backlinks: dict | None = None, *, strict: bool = False, html_pages: int | None = None) -> list[dict]:
    got: dict[str, tuple[int, str]] = {}
    penalties, base = (STRICT_PENALTY, 0.75) if strict else (PENALTY, 0.5)
    pen = 0.0
    for i in crawl_issues:
        share = 1 if i["sitewide"] or not pages_checked else min(1, i["pages_affected"] / pages_checked)
        deduction = penalties[i["severity"]] * (base + (1 - base) * share)
        pen += deduction
        if strict and html_pages != 0:
            i["technical_deduction"] = round(deduction, 2)
    serious = sum(i["severity"] in ("critical", "high") for i in crawl_issues)
    got["technical"] = (max(0, round(100 - pen)),
                        f"{len(crawl_issues)} technical problems on the {pages_checked} pages we crawled, {serious} of them serious."
                        if crawl_issues else f"No technical problems on the {pages_checked} pages we crawled.")
    if gsc and gsc["status"] == "ok":
        if gsc["inspected"]:
            s = 100 * gsc["indexed"] / gsc["inspected"] - 10 * len(gsc["sitemap_problems"])
            s = s if gsc["home_indexed"] else min(s, 20)
            got["indexing"] = (max(0, round(s)), f"Google has indexed {gsc['indexed']} of the {gsc['inspected']} pages we asked it about.")
        t = gsc["totals"]
        if not t["impressions"]:
            got["visibility"] = (0, "Google didn't show your site for any search in the last 28 days.")
        else:
            exp = expected_ctr(t["position"])
            s = 50 * min(1, t["ctr"] / exp) + gsc["page1_share"] / 2 if exp else gsc["page1_share"]
            got["visibility"] = (round(s), f"{gsc['page1_share']}% of your appearances in Google are on page 1, and {t['ctr']}% of searchers click.")
    if speed and speed.get("status") == "ok" and speed["score"] is not None:
        lcp = next((m["value"] for m in speed["metrics"] if m["key"] == "lcp"), None)
        got["speed"] = (speed["score"], f"Speed score {speed['score']}/100 on mobile" + (f"; main content appears after {lcp}." if lcp else "."))
    if ga and ga["status"] == "ok" and ga["engagement"] is not None:
        got["engagement"] = (min(100, round(ga["engagement"] / 60 * 100)), f"{ga['engagement']}% of visitors from search engage with your pages.")
    if backlinks and backlinks.get("status") == "ok" and backlinks.get("authority") is not None:
        a = backlinks["authority"]
        got["authority"] = (min(100, round(a * 2)), f"{backlinks['provider']} {backlinks['metric']} is {a}/100"
                            + (f", from {backlinks['refdomains']:,} linking domains." if backlinks.get("refdomains") is not None else "."))
    if strict and html_pages == 0:
        got["technical"] = (None, "Not measured: the crawl could not inspect any HTML pages.")
    return [{"key": k, "label": label, "weight": w, "formula": STRICT_FORMULA if strict and k == "technical" else formula,
             "score": got[k][0] if k in got else None,
             "summary": got[k][1] if k in got else NOT_MEASURED.get(k, "Not measured.")} for k, (label, w, formula) in PILLARS.items()]


def overall(ps: list[dict]) -> int | None:
    m = [p for p in ps if p["score"] is not None]
    return round(sum(p["score"] * p["weight"] for p in m) / sum(p["weight"] for p in m)) if m else None


def opportunity(gsc: dict | None) -> dict | None:
    """Predicted extra clicks per 28 days: missed clicks on page-1 searches, plus page-2 searches reaching position 8."""
    if not gsc or gsc["status"] != "ok":
        return None
    a = sum(q["missed_clicks"] for q in gsc["low_ctr"])
    b = round(sum(q["impressions"] * max(0.0, CTR[7] - q["ctr"]) / 100 for q in gsc["almost_page_one"]))
    if not a + b:
        return None
    return {"clicks": a + b, "from_ctr": a, "from_near": b, "current": gsc["totals"]["clicks"],
            "method": "Clicks missed on page-1 searches with a below-typical click rate, plus the clicks page-2 searches would get at "
                      "position 8 (3.1% click rate). Based on your last 28 days of Search Console data."}


def insights(score, letter, ps, gsc, ga, speed, crawl_issues, pages_checked, opp, *, strict=False) -> list[dict]:
    """Interpretation: fixed sentence templates filled with measured numbers, most important first."""
    out: list[dict] = []

    def say(text, source, tone="neutral"):
        out.append({"text": text, "source": source, "tone": tone})

    measured = [p for p in ps if p["score"] is not None]
    if score is not None and measured:
        weak = min(measured, key=lambda p: p["score"])
        if not strict or len(measured) > 1:
            say(f"Overall health is {score}/100 (grade {letter}). The weakest area is {weak['label'].lower()} at {weak['score']}/100.",
                "analysis", "bad" if score < 60 else "warn" if score < 85 else "good")
    if gsc and gsc["status"] == "ok":
        t = gsc["totals"]
        tail = " Most of your visibility is on page 2 or lower, where few people look." if gsc["page1_share"] < 50 else ""
        say(f"In the last 28 days Google showed your site {t['impressions']:,} times and sent {t['clicks']:,} clicks "
            f"({t['ctr']}% click rate). {gsc['page1_share']}% of those appearances were on page 1.{tail}",
            "search_console", "warn" if tail else "neutral")
        if gsc["inspected"]:
            reasons = Counter(i["coverage"] for i in gsc["not_indexed"])
            extra = f" The most common reason Google gave: “{reasons.most_common(1)[0][0]}”." if reasons else ""
            say(f"Google has indexed {gsc['indexed']} of the {gsc['inspected']} pages we asked it about.{extra}",
                "search_console", "bad" if gsc["indexed"] < gsc["inspected"] else "good")
    elif gsc and gsc["status"] == "no_property":
        say("This site isn't in your Google Search Console, so Google has no channel to report its problems to you.", "search_console", "bad")
    hot = [i for i in crawl_issues if i["severity"] in ("critical", "high", "medium") and (i.get("traffic") or {}).get("clicks")]
    if hot:
        top = max(hot, key=lambda i: i["traffic"]["clicks"])
        say(f"“{top['headline']}” affects pages that brought {top['traffic']['clicks']:,} clicks from Google in 28 days. "
            "Fixing it protects traffic you already have, so do it first.", "analysis", "warn")
    if opp:
        say(f"Prediction: better titles on {len(gsc['low_ctr'])} page-1 searches and moving {len(gsc['almost_page_one'])} page-2 searches "
            f"into the top 10 could bring about {opp['clicks']:,} extra clicks every 28 days, on top of today's {opp['current']:,}.",
            "analysis", "good")
    if speed and speed.get("status") == "ok":
        lcp = next((m for m in speed["metrics"] if m["key"] == "lcp"), None)
        if lcp and lcp["rating"] in ("poor", "needs work"):
            say(f"On mobile, your main content appears after {lcp['value']} (good is under 2.5s). Many visitors leave before then."
                + (" Google's data from real Chrome visitors confirms it." if speed["real_users"] else ""), "pagespeed", "bad")
        elif lcp and lcp["rating"] == "good":
            say(f"Mobile loading is fast: main content appears after {lcp['value']}.", "pagespeed", "good")
    if ga and ga["status"] == "ok":
        low = f" On {len(ga['low_engagement'])} page(s), fewer than 40% of search visitors engage." if ga["low_engagement"] else ""
        say(f"{ga['organic_share']}% of your {ga['sessions']:,} visits come from search engines.{low}", "analytics", "warn" if low else "neutral")
    serious = sum(i["severity"] in ("critical", "high") for i in crawl_issues)
    say(f"We crawled {pages_checked} pages and found {len(crawl_issues)} technical problems, {serious} of them serious.", "crawl",
        "bad" if serious else "good" if not crawl_issues else "neutral")
    return out


# ---------------- the report ----------------
def verdict(score, issues, *, strict=False) -> str:
    if strict:
        urgent = sum(i["severity"] in ("critical", "high") for i in issues)
        fixes = sum(i["severity"] in ("medium", "low") for i in issues)
        if urgent:
            return f"Fix the {urgent} critical or high-priority {'issue' if urgent == 1 else 'issues'} first."
        if fixes:
            return f"{fixes} {'issue needs' if fixes == 1 else 'issues need'} attention. Start with the fixes below."
        if score is None:
            return "The audit could not collect enough data for a score."
        return "The audit found no issues above informational severity in the checks it could run."
    if any(i["severity"] == "critical" for i in issues):
        return "Search engines may not be able to show your site properly. Fix the critical issues first."
    if score is None:
        return "Some problems are holding your site back." if issues else "No problems found on the pages we checked."
    if score >= 85:
        return "In good shape, with a few improvements left."
    if score >= 60:
        return "A solid base, but several problems are holding your rankings back."
    return "Serious problems are holding your site back in search."


BING_ERRORS = {
    "4xx": ("high", "Bing received client errors from these pages",
            "Check each URL. Restore pages that should exist and update links to pages that moved."),
    "5xx": ("high", "Bing received server errors from these pages",
            "Check your hosting logs and fix the server errors before asking Bing to crawl again."),
    "robots": ("medium", "Your robots.txt blocks pages Bing tried to crawl",
               "Check which pages should appear in Bing and allow Bingbot to crawl them."),
    "dns": ("high", "Bing could not resolve addresses on your site",
            "Check your DNS records and hosting configuration for the affected URLs."),
    "timeout": ("medium", "Bing timed out waiting for these pages",
                "Check server response times and look for blocking or rate limiting in your logs."),
    "malware": ("critical", "Bing flagged possible malware on your site",
                "Investigate the flagged pages with your hosting provider, remove any malicious content and request a review."),
}


def ai_teaser(ai: dict | None) -> dict | None:
    """Free report: score, risk and what could go wrong; the solutions are the paid product."""
    return {k: v for k, v in ai.items() if k != "solutions"} if ai else None


def build_report(run: dict, findings: list[dict], google: dict | None = None, speed: dict | None = None,
                 sources: dict | None = None, limit: int = 25, *, data: dict | None = None, extra_issues=()) -> dict:
    """extra_issues (the paid AI review) are listed, counted and filtered like any finding, but never scored."""
    card = run.get("scorecard") or {}
    cov = card.get("coverage") or {}
    pages_checked = cov.get("urls_recorded", run.get("pages", 0))
    strict = run.get("free_audit_scoring") == SCORING_VERSION
    html_pages = (card.get("indexability") or {}).get("html_pages", pages_checked)
    gsc, ga = (google or {}).get("search_console"), (google or {}).get("analytics")
    gsc_ok, ga_ok = bool(gsc and gsc["status"] == "ok"), bool(ga and ga["status"] == "ok")
    crawl = group_by_rule(findings, gsc["page_clicks"] if gsc_ok else None, ga["landing_sessions"] if ga_ok else None)
    issues = crawl + data_issues(gsc, ga, speed, run["domain"], run["start_url"]) + list(extra_issues)
    data = data or {}
    bing = data.get("bing") or {}
    backlinks = data.get("ahrefs") or data.get("semrush") or {}
    provider_insights = []
    if bing.get("status") == "ok":
        for kind, urls in bing["errors"].items():
            severity, headline, fix = BING_ERRORS[kind]
            area = "trust" if kind == "malware" else "found"
            issues.append(issue(f"BING-{kind.upper()}", source="bing", severity=severity, area=area,
                                headline=headline, technical="Bing Webmaster crawl issue", found=f"Bing reported {len(urls):,} URLs.",
                                fix=fix, count=len(urls), examples=urls))
        parts = []
        if bing["in_index"] is not None:
            parts.append(f"Bing has {bing['in_index']:,} of your pages in its index")
        if bing.get("impressions") is not None:
            parts.append(f"showed your site {bing['impressions']:,} times and sent {bing['clicks']:,} clicks in the last {bing['days']} days")
        if parts:
            provider_insights.append({"source": "bing", "tone": "neutral",
                                      "text": " and ".join(parts) + ". Bing's index also feeds Copilot and ChatGPT search."})
    if backlinks.get("status") == "ok":
        broken = sorted({b["to"] for b in backlinks["broken"] if b.get("to")})
        if broken:
            issues.append(issue("AHREFS-BROKEN", source="ahrefs", severity="medium", area="found",
                                headline="Other websites link to broken pages on your site", technical="Broken inbound backlinks",
                                found=f"{backlinks['provider']} found broken backlinks to {len(broken):,} distinct URLs in its sample.",
                                fix="Restore these pages or redirect them to a relevant live page.", count=len(broken), examples=broken))
        if backlinks.get("authority") is not None and backlinks["authority"] < 20:
            issues.append(issue("LINKS-WEAK", source=backlinks["provider"].lower(), severity="medium", area="trust",
                                headline="Few trusted websites link to you", technical=f"Low {backlinks['metric']}",
                                found=f"{backlinks['provider']} rates your site {backlinks['authority']}/100 for link authority.",
                                fix="Earn links from relevant sites: supplier and partner pages, local directories, industry "
                                    "associations, and guides others want to cite.", effort="high", count=0, sitewide=True, priority=20))
        if backlinks["refdomains"] is not None:
            provider_insights.append({"source": backlinks["provider"].lower(), "tone": "neutral",
                                      "text": f"{backlinks['provider']} found {backlinks['refdomains']:,} domains linking to this site."})
    issues.sort(key=lambda i: (sev_rank(i["severity"]), -((i["traffic"] or {}).get("clicks") or 0), -i["priority"]))
    ps = pillars(crawl, pages_checked, gsc, ga, speed, backlinks, strict=strict, html_pages=html_pages)
    score = overall(ps)
    opp = opportunity(gsc)
    by_sev = Counter(i["severity"] for i in issues)
    areas = []
    for key, (label, why, _) in AREAS.items():
        mine = [i for i in issues if i["area"] == key]
        worst = next((s for s in SEV if any(i["severity"] == s for i in mine)), None)
        areas.append({"key": key, "label": label, "why": why, "issues": len(mine), "worst": worst})
    based_on = [f"{pages_checked} pages crawled"]
    if gsc_ok:
        based_on.append(f"28 days of Search Console data ({gsc['totals']['impressions']:,} appearances)")
        if gsc["inspected"]:
            based_on.append(f"{gsc['inspected']} pages checked with Google's URL Inspection")
    if ga_ok:
        based_on.append(f"{ga['sessions']:,} Analytics visits")
    if speed and speed.get("status") == "ok":
        based_on.append("Google PageSpeed (mobile)")
    if bing.get("status") == "ok":
        based_on.append("Bing Webmaster Tools")
    if backlinks.get("status") == "ok":
        based_on.append(backlinks["provider"])

    def public(d, internal):  # the path->traffic lookup maps stay server-side
        return {k: v for k, v in d.items() if k != internal} if d else d

    return {
        "domain": run["domain"], "url": run["start_url"], "checked_at": run.get("finished_at"),
        "score": score, "grade": grade(score), "verdict": verdict(score, issues, strict=strict),
        "pillars": ps, "insights": insights(score, grade(score), ps, gsc, ga, speed, crawl, pages_checked, opp,
                                          strict=strict) + provider_insights,
        "opportunity": opp, "ai_content": ai_teaser(run.get("ai_content")), "authorized_sources": sorted(data), "bing": bing or None, "backlinks": backlinks or None,
        "counts": {s: by_sev.get(s, 0) for s in SEV}, "areas": areas, "issues": issues,
        "search_console": public(gsc, "page_clicks"), "analytics": public(ga, "landing_sessions"), "speed": speed,
        "sources": sources or {}, "based_on": based_on,
        "coverage": {"pages_checked": pages_checked, "limit": limit, "limit_reached": bool(cov.get("limit_reached")),
                      "rules_checked": len(PLAIN),
                      **({"html_pages": html_pages, "urls_pending": cov.get("not_crawled", 0)} if strict else {})},
    }


METHOD = {"oauth": "Google sign-in (read-only OAuth)", "key": "Your API key, checked live with the provider",
          "server": "Run by Papermark (no account access needed)", "public": "Public crawl of the live website"}


def provenance(run: dict, google: dict | None, data: dict, speed: dict | None, sources: dict, fetched_at: float | None) -> list[dict]:
    """Where every number in the report came from: one row per source, with how access was authorized."""
    rows = [{"source": "crawl", "method": "public", "property": run["start_url"], "status": run.get("state"), "at": run.get("finished_at")}]
    if speed:
        rows.append({"source": "pagespeed", "method": "key" if "speed" in data else "server", "property": run["start_url"],
                     "status": speed.get("status"), "at": fetched_at if "speed" in data else run.get("finished_at")})
    for name in ("search_console", "analytics"):
        d = (google or {}).get(name)
        if d:
            rows.append({"source": name, "method": "oauth", "property": d.get("property"), "status": d["status"], "at": google.get("at")})
    for name in ("bing", "ahrefs", "semrush"):
        d = data.get(name)
        if d:
            rows.append({"source": name, "method": "key", "property": d.get("site") or run["domain"], "status": d["status"], "at": fetched_at})
    for r in rows:
        r["method_label"] = METHOD[r["method"]]
    return rows
