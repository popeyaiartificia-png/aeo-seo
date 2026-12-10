"""AEO helpers: llms.txt check/generation, AI-crawler log comparison and Wikidata entity evidence.

llms.txt is a community proposal (llmstxt.org). No major answer engine has documented that it reads the file,
so its presence is reported as optional hygiene, never as an inclusion or citation factor.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import robots, tenancy
from .auth import utcnow
from .crawler import robots_from_record
from .deps import api_ctx, get_db, get_fetcher
from .errors import AppError
from .models import CrawlRun, Page
from .rules import AI_CRAWLERS

router = APIRouter(prefix="/api/v1/t/{tenant_id}", tags=["answer-engine optimisation"])
LLMS_NOTE = ("llms.txt is a voluntary proposal (llmstxt.org). Publishing it is optional; no answer engine has documented "
             "that it changes crawling, inclusion or citation.")

# ---------------------------------------------------------------- llms.txt

_LINK_ITEM = re.compile(r"^\s*[-*]\s*\[([^\]]+)\]\(([^)\s]+)\)(?::\s*(.*))?$")


def validate_llms_txt(text: str) -> dict:
    """Structure check against the llmstxt.org format: one H1, optional blockquote summary, H2 sections of link lists."""
    lines = text.splitlines()
    problems, sections, links = [], [], 0
    h1 = [ln for ln in lines if ln.startswith("# ")]
    if not text.strip():
        problems.append("File is empty")
    elif not lines[0].startswith("# "):
        problems.append("The first line must be an H1 title (# Name)")
    if len(h1) > 1:
        problems.append("Only one H1 heading is allowed")
    current = None
    for ln in lines:
        if ln.startswith("## "):
            current = ln[3:].strip()
            sections.append({"name": current, "links": 0})
        elif m := _LINK_ITEM.match(ln):
            links += 1
            if current is None:
                problems.append(f"Link outside an H2 section: {m[1][:80]}")
            else:
                sections[-1]["links"] += 1
            if not urlsplit(m[2]).scheme and not m[2].startswith("/"):
                problems.append(f"Link target is not a URL: {m[2][:120]}")
    return {"valid": not problems, "problems": problems[:20], "title": h1[0][2:].strip() if h1 else None,
            "has_summary": any(ln.startswith("> ") for ln in lines[:10]), "sections": sections[:50], "links": links, "note": LLMS_NOTE}


def generate_llms_txt(site_name: str, summary: str, pages: list[dict], limit: int = 200) -> str:
    """Draft from crawl evidence: indexable pages grouped by first path segment. Human editing is expected."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for p in pages[:limit]:
        seg = [s for s in urlsplit(p["url"]).path.split("/") if s]
        groups["Main pages" if not seg or len(seg) == 1 and p.get("depth", 9) <= 1 else seg[0].replace("-", " ").title()].append(p)
    out = [f"# {site_name}", ""]
    if summary:
        out += [f"> {' '.join(summary.split())}", ""]
    for name in sorted(groups, key=lambda g: (g != "Main pages", g)):
        out.append(f"## {name}")
        for p in sorted(groups[name], key=lambda x: x["url"]):
            desc = " ".join((p.get("description") or "").split())[:200]
            out.append(f"- [{(p.get('title') or p['url']).strip()[:120]}]({p['url']})" + (f": {desc}" if desc else ""))
        out.append("")
    return "\n".join(out)


def _latest_run(db, site_id):
    return db.scalar(select(CrawlRun).where(CrawlRun.site_id == site_id, CrawlRun.state.in_(("completed", "partial")))
                     .order_by(CrawlRun.created_at.desc()).limit(1))


@router.get("/sites/{site_id}/llms-txt", response_class=PlainTextResponse)
def llms_txt_draft(site_id: UUID, summary: str = "", ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    site = tenancy.get_site(db, ctx, site_id)
    run = _latest_run(db, site.id)
    if not run:
        raise AppError(409, "Complete a crawl first; the draft is built from crawled indexable pages")
    pages = []
    for url, depth, data in db.execute(select(Page.url, Page.depth, Page.data).where(Page.run_id == run.id, Page.status_code == 200)):
        data = data or {}
        canon = (data.get("canonicals") or [url])[0]
        if "title" in data and not data.get("noindex") and canon == url:
            pages.append({"url": url, "title": data.get("title"), "description": data.get("meta_description"), "depth": depth})
    return generate_llms_txt(site.name or site.domain, summary[:500], pages)


@router.post("/tools/llms-txt/validate")
def llms_txt_validate(text: str = Body(..., embed=True, max_length=500_000), ctx: tenancy.Ctx = Depends(api_ctx)):
    return validate_llms_txt(text)


# ---------------------------------------------------------------- AI crawler log comparison

_COMBINED = re.compile(r'^(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<method>[A-Z]+) (?P<path>\S+)[^"]*" (?P<status>\d{3}) \S+'
                       r'(?: "[^"]*" "(?P<ua>[^"]*)")?')
LOG_TOKENS = {**AI_CRAWLERS, "googlebot": "Google search crawler"}
LOG_NOTE = ("User-Agent strings can be spoofed; verify provider IP ranges before treating a hit as genuine. Raw log lines and IP "
            "addresses are not stored; only aggregate counts are returned.")


def analyse_crawler_logs(text: str, robots_rules: robots.Robots, *, max_lines: int = 500_000) -> dict:
    """Compare observed AI-crawler requests with robots.txt policy (combined/common log format)."""
    hits: dict[str, Counter] = defaultdict(Counter)
    violations: dict[str, Counter] = defaultdict(Counter)
    statuses: dict[str, Counter] = defaultdict(Counter)
    parsed = unparsed = 0
    for i, line in enumerate(text.splitlines()):
        if i >= max_lines:
            break
        m = _COMBINED.match(line)
        if not m:
            unparsed += bool(line.strip())
            continue
        parsed += 1
        ua = (m["ua"] or "").lower()
        token = next((t for t in LOG_TOKENS if t in ua), None)
        if not token:
            continue
        path = m["path"][:300]
        hits[token][path] += 1
        statuses[token][m["status"]] += 1
        if robots_rules.mode == "rules" and not robots_rules.can_fetch(token, path):
            violations[token][path] += 1
    bots = []
    for token, purpose in LOG_TOKENS.items():
        allowed_home = robots_rules.can_fetch(token, "/")
        total = sum(hits[token].values())
        bots.append({"token": token, "purpose": purpose, "robots_allows_homepage": allowed_home, "requests": total,
                     "unique_paths": len(hits[token]), "status_codes": dict(statuses[token]),
                     "top_paths": [{"path": p, "requests": n} for p, n in hits[token].most_common(10)],
                     "requests_to_disallowed_paths": sum(violations[token].values()),
                     "disallowed_examples": [p for p, _ in violations[token].most_common(5)],
                     "assessment": ("fetching disallowed paths: verify IPs (possible spoofing or policy not yet re-read)"
                                    if violations[token] else "allowed but not observed in this log sample" if allowed_home and not total
                                    else "blocked and not observed" if not allowed_home and not total else "consistent with robots.txt")})
    return {"lines_parsed": parsed, "lines_unparsed": unparsed, "truncated": i + 1 > max_lines if text else False,
            "bots": bots, "robots_mode": robots_rules.mode, "note": LOG_NOTE, "analysed_at": utcnow().isoformat()}


@router.post("/sites/{site_id}/crawler-logs")
def crawler_logs(site_id: UUID, log: str = Body(..., embed=True, max_length=20_000_000), ctx: tenancy.Ctx = Depends(api_ctx),
                 db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    run = _latest_run(db, site.id)
    if not run or not run.robots:
        raise AppError(409, "Complete a crawl first so the log can be compared with the observed robots.txt")
    result = analyse_crawler_logs(log, robots_from_record(run.robots))
    result["robots_observed_at"] = run.robots.get("fetched_at")
    tenancy.log(db, ctx, "site.crawler_logs_analysed", "site", site.id, lines=result["lines_parsed"],
                bots_seen=sum(b["requests"] > 0 for b in result["bots"]))
    db.commit()
    return result


# ---------------------------------------------------------------- Wikidata entity evidence

WIKIDATA = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
SAME_AS_PROPERTIES = {"P856": "{}", "P2002": "https://x.com/{}", "P2013": "https://www.facebook.com/{}",
                      "P4264": "https://www.linkedin.com/company/{}", "P2397": "https://www.youtube.com/channel/{}",
                      "P2003": "https://www.instagram.com/{}", "P2037": "https://github.com/{}", "P2671": "https://www.google.com/search?kgmid={}"}


def wikidata_observation(qid: str, fetcher) -> dict:
    """Read one public Wikidata item and express it as an entity observation (label, website, profile links)."""
    if not re.fullmatch(r"Q\d{1,12}", qid):
        raise AppError(422, "Use a Wikidata item id such as Q42")
    r = fetcher.follow(WIKIDATA.format(qid=qid), max_bytes=5_000_000)
    if r.status != 200 or r.error:
        raise AppError(502, f"Wikidata returned {r.status or r.error}")
    import json

    entity = json.loads(r.body).get("entities", {}).get(qid, {})
    claims = entity.get("claims", {})

    def values(prop):
        return [c["mainsnak"]["datavalue"]["value"] for c in claims.get(prop, [])
                if c.get("mainsnak", {}).get("datavalue") and isinstance(c["mainsnak"]["datavalue"]["value"], str)]
    same_as = sorted({tpl.format(v) for prop, tpl in SAME_AS_PROPERTIES.items() for v in values(prop)} |
                     {f"https://www.wikidata.org/wiki/{qid}"})
    label = (entity.get("labels", {}).get("en") or next(iter(entity.get("labels", {}).values()), {})).get("value")
    website = values("P856")
    return {"source": {"url": f"https://www.wikidata.org/wiki/{qid}", "observed_at": utcnow().isoformat(),
                       "method": "Wikidata EntityData JSON", "excerpt": (label or "")[:300]},
            "authorized": True, "fields": {k: v for k, v in {"name": label, "url": website[0] if website else None}.items() if v},
            "same_as": same_as, "description": (entity.get("descriptions", {}).get("en") or {}).get("value")}


def same_as_gaps(canonical: dict, observation: dict) -> dict:
    declared = {u.rstrip("/").lower() for u in canonical.get("same_as", [])}
    found = {u.rstrip("/").lower() for u in observation.get("same_as", [])}
    return {"listed_on_wikidata_not_declared": sorted(found - declared), "declared_not_on_wikidata": sorted(declared - found),
            "note": "Review before adding sameAs: only profiles the organisation controls or that describe it should be declared."}


@router.post("/entities/{entity_id}/wikidata")
def entity_wikidata(entity_id: UUID, qid: str = Body(..., embed=True, max_length=20), ctx: tenancy.Ctx = Depends(api_ctx),
                    db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    from .intelligence import compare_entity, event, record_dict, scoped
    from .intelligence_models import EntityProfile

    ctx.require("site.manage")
    obj = scoped(db, ctx, EntityProfile, entity_id)
    obs = wikidata_observation(qid, fetcher)
    obj.observations = [o for o in obj.observations if "wikidata.org" not in o["source"]["url"]][:99] + [obs]
    obj.analysis = {**compare_entity(obj.canonical, obj.observations), "same_as": same_as_gaps(obj.canonical, obs), "wikidata": qid}
    event(db, ctx, "entity.wikidata_compared", obj, qid=qid)
    db.commit()
    return record_dict(obj)


# ---------------------------------------------------------------- IndexNow (Bing, Yandex, Seznam, Naver; shared between engines)

INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"


def indexnow_setup(db, ctx, site) -> dict:
    import secrets as _secrets

    ctx.require("site.manage")
    profile = dict(site.profile or {})
    if not profile.get("indexnow_key"):
        profile["indexnow_key"] = _secrets.token_hex(16)
        profile.pop("indexnow_verified_at", None)
        site.profile = profile
        tenancy.log(db, ctx, "site.indexnow_key_created", "site", site.id)
        db.commit()
    key = profile["indexnow_key"]
    return {"key": key, "key_file_url": f"https://{site.domain}/{key}.txt", "key_file_content": key,
            "verified_at": profile.get("indexnow_verified_at"),
            "note": "Host the key file at the site root, then verify. IndexNow notifies participating engines; "
                    "it does not guarantee indexing."}


def indexnow_verify(db, ctx, site, fetcher) -> dict:
    ctx.require("site.manage")
    key = (site.profile or {}).get("indexnow_key")
    if not key:
        raise AppError(409, "Create an IndexNow key first")
    r = fetcher.follow(f"https://{site.domain}/{key}.txt", max_bytes=10_000)
    if r.status != 200 or r.body.decode("utf-8", errors="replace").strip() != key:
        raise AppError(409, f"Key file not found or content differs (HTTP {r.status or r.error})")
    site.profile = {**site.profile, "indexnow_verified_at": utcnow().isoformat()}
    tenancy.log(db, ctx, "site.indexnow_verified", "site", site.id)
    db.commit()
    return indexnow_setup(db, ctx, site)


def indexnow_submit(site, urls: list[str], *, http=None) -> dict:
    from .integrations import AdapterHTTP, ProviderFailure
    from .net import normalize_url

    profile = site.profile or {}
    if not profile.get("indexnow_verified_at"):
        raise AppError(409, "Verify the IndexNow key file first")
    hosts = {site.domain, f"www.{site.domain}"}
    clean = [u for u in (normalize_url(x) for x in urls[:10_000]) if u and urlsplit(u).hostname in hosts]
    if not clean:
        raise AppError(422, "No URLs on this site")
    key = profile["indexnow_key"]
    client = http or AdapterHTTP()
    try:
        r = client.request("POST", INDEXNOW_ENDPOINT, json={"host": urlsplit(clean[0]).hostname, "key": key,
                                                             "keyLocation": f"https://{site.domain}/{key}.txt", "urlList": clean})
    except ProviderFailure as e:
        raise AppError(502, f"IndexNow: {e}") from e
    finally:
        if http is None:
            client.close()
    return {"submitted": len(clean), "http_status": r.status_code, "submitted_at": utcnow().isoformat()}


def indexnow_notify(db, ctx, site, urls, *, reason: str) -> dict | None:
    """Best-effort post-publish ping; failures are logged, never raised into the deployment path."""
    if not (site.profile or {}).get("indexnow_verified_at"):
        return None
    try:
        result = indexnow_submit(site, urls)
    except AppError as e:
        result = {"error": e.message}
    tenancy.log(db, ctx, "site.indexnow_submitted", "site", site.id, reason=reason, **result)
    db.commit()
    return result


@router.post("/sites/{site_id}/indexnow")
def indexnow_key(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return indexnow_setup(db, ctx, tenancy.get_site(db, ctx, site_id))


@router.post("/sites/{site_id}/indexnow/verify")
def indexnow_verify_route(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    return indexnow_verify(db, ctx, tenancy.get_site(db, ctx, site_id), fetcher)


@router.post("/sites/{site_id}/indexnow/submit")
def indexnow_submit_route(site_id: UUID, urls: list[str] = Body(..., embed=True, max_length=10_000), ctx: tenancy.Ctx = Depends(api_ctx),
                          db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    result = indexnow_submit(site, urls)
    tenancy.log(db, ctx, "site.indexnow_submitted", "site", site.id, reason="manual", **result)
    db.commit()
    return result
