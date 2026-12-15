"""Backend routes ported from the previous product (sve): safe crawling, sitemaps, status/redirect chains,
image audit, PageSpeed, GA4, and the AEO toolkit (AI-crawler access, deep page audit, llms.txt,
crawler-log analysis, Wikidata sameAs, IndexNow). The sve engine is imported, not copied.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Body, HTTPException, Request

from sve import aeo, bot_probes, crawler, parse
from sve.errors import AppError
from sve.net import Fetcher, normalize_url

router = APIRouter()
srv = None  # set by server.py: keys_for, need, country, gpost, windows, store, save_store, ids
UA = "PapermarkBot/1.0 (+SEO audit run by the site owner)"
TOKEN = "papermarkbot"
_tl = threading.local()
_robots: dict = {}


def fx() -> Fetcher:
    """One SSRF-safe fetcher per thread (private IPs, metadata endpoints and unsafe redirects are blocked)."""
    if not hasattr(_tl, "f"):
        _tl.f = Fetcher(UA)
    return _tl.f


def host_of(value: str) -> str:
    v = value.strip().lower()
    h = urlsplit(v if "//" in v else "https://" + v).hostname or ""
    if not h or "." not in h:
        raise HTTPException(422, "Give a domain such as example.com.au")
    return h


def robots_for(origin: str):
    hit = _robots.get(origin)
    if hit and hit[2] > time.time() - 600:
        return hit[0], hit[1]
    rb, rec = crawler.load_robots(fx(), origin)
    _robots[origin] = (rb, rec, time.time())
    return rb, rec


def origin_of(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def allowed(url: str) -> bool:
    return robots_for(origin_of(url))[0].can_fetch(TOKEN, url)


def page(url: str):
    u = normalize_url(url)
    if not u:
        raise HTTPException(422, "Invalid URL")
    if not allowed(u):
        raise HTTPException(403, "robots.txt disallows this URL for crawlers")
    r = fx().follow(u)
    if r.blocked:
        raise HTTPException(400, r.error)
    if r.error:
        raise HTTPException(502, r.error)
    return r


def app_error(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except AppError as e:
        raise HTTPException(e.status if hasattr(e, "status") else 400, getattr(e, "message", str(e))) from e


# ---------------- crawl / sitemap / status / images ----------------
@router.get("/api/crawl")
def crawl(url: str):
    r = page(url)
    return {"html": r.body.decode(r.charset or "utf-8", errors="replace"), "status": r.status, "url": r.url, "hops": r.hops}


@router.get("/api/sitemap")
def sitemap(domain: str):
    host = host_of(domain)
    origin = "https://" + host
    rb, _ = robots_for(origin)
    scope = crawler.scope_hosts(host)
    report = crawler.discover_sitemaps(fx(), origin, rb, lambda u: urlsplit(u).hostname in scope)
    urls = report.pop("urls")
    return {"urls": [{"url": u, "lastmod": lm} for u, lm in urls.items()], "report": report}


def chain(u: str) -> dict:
    hops, seen, cur, xr = [], set(), normalize_url(u), ""
    for _ in range(10):
        if not cur:
            break
        if cur in seen:
            hops.append({"url": cur, "status": "loop"})
            break
        seen.add(cur)
        if not allowed(cur):
            hops.append({"url": cur, "status": None, "error": "blocked by robots.txt"})
            break
        r = fx().get(cur, body_for=lambda _r: False)
        if r.blocked or r.error:
            hops.append({"url": cur, "status": None, "error": r.error})
            break
        hops.append({"url": cur, "status": r.status})
        xr = r.headers.get("x-robots-tag", "")
        if r.status in (301, 302, 303, 307, 308) and r.location:
            cur = normalize_url(r.location, cur)
            continue
        break
    last = hops[-1] if hops else {"url": u, "status": None}
    return {"url": u, "status": hops[0]["status"] if hops else None, "final": last["url"], "final_status": last["status"],
            "chain": hops, "x_robots_tag": xr}


@router.post("/api/status")
def status(urls: list[str] = Body(..., embed=True)):
    with ThreadPoolExecutor(4) as pool:  # ponytail: fixed 4 workers per call; per-host pacing like sve's PoliteFetcher if sites complain
        return {"rows": list(pool.map(chain, urls[:500]))}


@router.post("/api/images")
def images(urls: list[str] = Body(..., embed=True)):
    found = []
    for u in urls[:50]:
        try:
            r = page(u)
        except HTTPException:
            continue
        d = parse.extract(r.body, r.url, r.headers, r.charset)
        found += [(r.url, i) for i in d.get("images", [])[:40]]
    found = found[:400]
    sizes: dict = {}

    def size(src):
        if src not in sizes:
            x = fx().get(src, body_for=lambda _r: False)
            cl = x.headers.get("content-length", "")
            sizes[src] = (int(cl) if cl.isdigit() else None, x.content_type or None)
        return sizes[src]

    with ThreadPoolExecutor(4) as pool:
        meta = list(pool.map(lambda pi: size(pi[1]["src"]), found))
    return {"rows": [{"page": p, "src": i["src"], "alt": i.get("alt"), "bytes": b, "type": t or i.get("format_hint")}
                     for (p, i), (b, t) in zip(found, meta)]}


# ---------------- PageSpeed / GA4 ----------------
@router.get("/api/psi")
def psi(req: Request, url: str, strategy: str = "mobile"):
    return fetch_psi(url, strategy, srv.keys_for(req).get("PSI_KEY"))


def fetch_psi(url: str, strategy: str, key: str | None = None):
    params = [("url", url), ("strategy", strategy)] + [("category", c) for c in ("performance", "seo", "accessibility", "best-practices")]
    if key:
        params.append(("key", key))
    r = httpx.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed", params=params, timeout=120)
    if r.status_code != 200:
        raise HTTPException(502, f"PageSpeed returned HTTP {r.status_code}")
    j = r.json()
    lh = j["lighthouseResult"]
    a = lh["audits"]
    return {
        "scores": {c: round((v.get("score") or 0) * 100) for c, v in lh["categories"].items()},
        "lab": {m: a.get(m, {}).get("numericValue") for m in
                ("largest-contentful-paint", "cumulative-layout-shift", "total-blocking-time", "first-contentful-paint")},
        "field": {m: {"p75": v.get("percentile"), "category": v.get("category")}
                  for m, v in (j.get("loadingExperience", {}).get("metrics") or {}).items()},
        "opportunities": [{"id": i, "title": x.get("title"), "savings_ms": (x.get("details") or {}).get("overallSavingsMs"),
                           "savings_bytes": (x.get("details") or {}).get("overallSavingsBytes"), "display": x.get("displayValue", "")}
                          for i, x in a.items() if (x.get("details") or {}).get("type") == "opportunity" and (x.get("score") or 1) < 0.9],
    }


GA4_COUNTRY = {"au": "Australia", "nz": "New Zealand", "uk": "United Kingdom", "gb": "United Kingdom", "us": "United States",
               "ca": "Canada", "in": "India", "sg": "Singapore"}


def ga4(k, start, end, dim, metrics, local_only):
    body = {"dateRanges": [{"startDate": str(start), "endDate": str(end)}], "dimensions": [{"name": dim}],
            "metrics": [{"name": m} for m in metrics], "limit": "10000"}
    c = GA4_COUNTRY.get(srv.country(k))
    if local_only and c:
        body["dimensionFilter"] = {"filter": {"fieldName": "country", "stringFilter": {"value": c}}}
    prop = srv.need(k, "GA4_PROPERTY").removeprefix("properties/")
    j = srv.gpost(k, f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport", body)
    return {r["dimensionValues"][0]["value"]: [float(m["value"]) for m in r["metricValues"]] for r in j.get("rows", [])}


@router.get("/api/ga4/landing")
def ga4_landing(req: Request, days: int = 28):
    k = srv.keys_for(req)
    cur, prev = srv.windows(days)
    a, b = ga4(k, *cur, "landingPage", ["sessions"], True), ga4(k, *prev, "landingPage", ["sessions"], True)
    rows = [{"page": p, "sessions": (a.get(p) or [0])[0], "sessions_prev": (b.get(p) or [0])[0]} for p in a.keys() | b.keys()]
    return {"rows": sorted(rows, key=lambda r: -(r["sessions"] + r["sessions_prev"]))}


@router.get("/api/ga4/geo")
def ga4_geo(req: Request, dimension: str = "city", days: int = 28):
    if dimension not in ("city", "country"):
        raise HTTPException(422, "dimension must be city or country")
    k = srv.keys_for(req)
    cur, prev = srv.windows(days)
    m = ["sessions", "totalUsers"]
    a, b = ga4(k, *cur, dimension, m, dimension == "city"), ga4(k, *prev, dimension, m, dimension == "city")
    z = [0, 0]
    rows = [{"key": x, "sessions": (a.get(x) or z)[0], "sessions_prev": (b.get(x) or z)[0],
             "users": (a.get(x) or z)[1], "users_prev": (b.get(x) or z)[1]} for x in a.keys() | b.keys()]
    return {"rows": sorted(rows, key=lambda r: -r["sessions"])}


# ---------------- AEO toolkit ----------------
@router.get("/api/aeo/crawlers")
def ai_crawlers(domain: str):
    origin = "https://" + host_of(domain)
    rb, rec = robots_for(origin)
    out = {"robots": {k: rec.get(k) for k in ("url", "status", "mode", "error")},
           "bots": [{"token": t, "purpose": p, "allowed": rb.can_fetch(t, origin + "/")} for t, p in aeo.LOG_TOKENS.items()]}
    try:
        out["probes"] = bot_probes.collect(origin + "/", fx())
    except AppError as e:
        out["probes"] = {"error": getattr(e, "message", str(e))}
    return out


def findings_for(d: dict) -> list[dict]:
    f = []

    def add(sev, title, detail=""):
        f.append({"sev": sev, "title": title, "detail": (", ".join(map(str, detail)) if isinstance(detail, list) else str(detail or ""))[:400]})

    if d.get("parse_error"):
        add("P1", "Page could not be parsed", d["parse_error"])
        return f
    if d.get("noindex"):
        add("P1", "Page is noindex (meta robots or X-Robots-Tag)", d.get("meta_robots"))
    if not d.get("title"):
        add("P1", "Missing <title>")
    elif d.get("title_count", 0) > 1:
        add("P2", f"{d['title_count']} <title> tags")
    if not d.get("meta_description"):
        add("P2", "Missing meta description")
    h1 = d.get("h1") or []
    if not h1:
        add("P2", "No H1 heading")
    elif len(h1) > 1:
        add("P3", f"{len(h1)} H1 headings", h1[:3])
    if len(set(d.get("canonicals") or [])) > 1:
        add("P1", "Conflicting canonical tags", d["canonicals"][:3])
    if d.get("mixed_content"):
        add("P1", f"Mixed content: {len(d['mixed_content'])} insecure resource(s)", [x["url"] for x in d["mixed_content"][:3]])
    if d.get("insecure_forms"):
        add("P1", f"{len(d['insecure_forms'])} form(s) submit over HTTP", [x["action"] for x in d["insecure_forms"][:3]])
    if d.get("soft404_signal"):
        add("P2", "Suspected soft 404: error-like content on a page that returns 200")
    if d.get("js_shell"):
        add("P2", "Content needs JavaScript: crawlers that do not render (most AI bots) may see an empty page")
    if not d.get("viewport"):
        add("P2", "No mobile viewport meta tag")
    if d.get("meta_refresh"):
        add("P2", "Meta refresh redirect", d["meta_refresh"])
    errs = (d.get("jsonld_errors") or []) + (d.get("inline_schema_errors") or [])
    if errs:
        add("P2", f"{len(errs)} structured data error(s)", errs[:3])
    for i in (d.get("structured_review") or {}).get("issues", [])[:5]:
        add("P3", f"Schema {i.get('property', '')} needs review: {i['kind'].replace('_', ' ')}", i.get("value") or i.get("identity"))
    imgs = d.get("images") or []
    noalt = [i["src"] for i in imgs if not i.get("alt") and not i.get("decorative")]
    if noalt:
        add("P2", f"{len(noalt)} image(s) without alt text", noalt[:3])
    nodim = [i["src"] for i in imgs if not i.get("has_dims")]
    if nodim:
        add("P3", f"{len(nodim)} image(s) without width/height (layout shift)", nodim[:3])
    rb = d.get("render_blocking_scripts") or []
    if len(rb) > 2:
        add("P3", f"{len(rb)} render-blocking scripts in <head>", rb[:3])
    if d.get("unsafe_blank_links"):
        add("P3", f"{len(d['unsafe_blank_links'])} target=_blank link(s) without rel=noopener", d["unsafe_blank_links"][:3])
    if d.get("deprecated_tags"):
        add("P3", "Deprecated HTML tags", d["deprecated_tags"][:5])
    if d.get("plaintext_emails"):
        add("P3", "Plain-text email addresses (easy for spam bots to harvest)")
    if not d.get("lang"):
        add("P3", "No lang attribute on <html>")
    if not d.get("open_graph"):
        add("P3", "No Open Graph tags (poor link previews when shared)")
    for c in (d.get("answer_readiness") or {}).get("criteria", {}).values():
        if c.get("state") == "not_observed":
            add("P3", "AEO: " + c["question"])
    return f


@router.get("/api/aeo/audit")
def deep_audit(url: str):
    r = page(url)
    d = parse.extract(r.body, r.url, r.headers, r.charset)
    return {"url": r.url, "status": r.status, "findings": findings_for(d),
            "answer_readiness": d.get("answer_readiness"), "hreflang": d.get("hreflang"),
            "schema": {"json_ld": d.get("jsonld_types"), "microdata": d.get("microdata_types"), "rdfa": d.get("rdfa_types"),
                       "review": d.get("structured_review")},
            "content": d.get("content_stats"), "word_count": d.get("word_count")}


@router.get("/api/aeo/llms")
def llms_check(domain: str):
    url = f"https://{host_of(domain)}/llms.txt"
    r = fx().follow(url, max_bytes=500_000)
    text = r.body.decode("utf-8", errors="replace") if r.status == 200 else ""
    exists = bool(text.strip()) and not text.lstrip().lower().startswith(("<!doctype", "<html"))
    return {"url": url, "status": r.status, "exists": exists, "text": text[:20000] if exists else "",
            "validation": aeo.validate_llms_txt(text) if exists else None, "note": aeo.LLMS_NOTE}


@router.post("/api/aeo/llms/generate")
def llms_generate(name: str = Body(...), summary: str = Body(""), pages: list[dict] = Body(...)):
    pages = [p for p in pages if isinstance(p, dict) and p.get("url")]
    text = aeo.generate_llms_txt(name, summary, pages)
    return {"text": text, "validation": aeo.validate_llms_txt(text), "note": aeo.LLMS_NOTE}


@router.post("/api/aeo/logs")
def crawler_logs(domain: str = Body(...), log: str = Body(..., max_length=20_000_000)):
    rb, _ = robots_for("https://" + host_of(domain))
    return aeo.analyse_crawler_logs(log, rb)


def same_as_of(nodes) -> list[str]:
    out, stack = set(), list(nodes or [])
    while stack:
        n = stack.pop()
        if isinstance(n, list):
            stack += n
        elif isinstance(n, dict):
            v = n.get("sameAs")
            out.update([v] if isinstance(v, str) else [x for x in (v or []) if isinstance(x, str)])
            stack += [x for x in n.values() if isinstance(x, (dict, list))]
    return sorted(out)


@router.get("/api/aeo/wikidata")
def wikidata(qid: str, domain: str):
    obs = app_error(aeo.wikidata_observation, qid.strip().upper(), fx())
    r = page(f"https://{host_of(domain)}/")
    declared = same_as_of(parse.extract(r.body, r.url, r.headers, r.charset).get("jsonld"))
    return {"wikidata": obs, "declared": declared, "gaps": aeo.same_as_gaps({"same_as": declared}, obs)}


def indexnow_key(req: Request) -> str:
    k = srv.keys_for(req)
    if k.get("INDEXNOW_KEY"):
        return k["INDEXNOW_KEY"]
    import secrets

    company, project = srv.ids(req)
    if not project:
        raise HTTPException(400, "Open a project first")
    s = srv.store()
    key = secrets.token_hex(16)
    s["project"].setdefault(srv.pkey(company, project), {})["INDEXNOW_KEY"] = key
    srv.save_store(s)
    return key


def key_file_ok(host: str, key: str) -> bool:
    r = fx().follow(f"https://{host}/{key}.txt", max_bytes=10_000)
    return r.status == 200 and r.body.decode("utf-8", errors="replace").strip() == key


@router.get("/api/aeo/indexnow")
def indexnow_status(req: Request, domain: str):
    host, key = host_of(domain), indexnow_key(req)
    return {"key": key, "key_file_url": f"https://{host}/{key}.txt", "key_file_content": key,
            "verified": key_file_ok(host, key),
            "note": "Upload a file named as shown, containing only the key, to the site root. IndexNow notifies Bing, Yandex, "
                    "Seznam and Naver; it does not guarantee indexing, and Google does not use it."}


@router.post("/api/aeo/indexnow")
def indexnow_submit(req: Request, domain: str = Body(...), urls: list[str] = Body(...)):
    host, key = host_of(domain), indexnow_key(req)
    if not key_file_ok(host, key):
        raise HTTPException(409, "Key file not found on the site yet")
    hosts = {host, host.removeprefix("www."), "www." + host.removeprefix("www.")}
    clean = [u for u in (normalize_url(x) for x in urls[:10_000]) if u and urlsplit(u).hostname in hosts]
    if not clean:
        raise HTTPException(422, "No URLs on this site")
    r = httpx.post(aeo.INDEXNOW_ENDPOINT, timeout=30,
                   json={"host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt", "urlList": clean})
    return {"submitted": len(clean), "http_status": r.status_code, "accepted": r.status_code in (200, 202)}
