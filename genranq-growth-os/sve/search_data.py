"""Licensed search data: keyword ideas, SERP positions, competitor discovery, backlinks and authority metrics, unlinked
mentions, local rank grids, content decay, web plagiarism and directory (citation) monitoring.

Every third-party number is labelled with its provider. Provider authority scores (DataForSEO Rank, Moz DA/PA, Ahrefs DR)
are proprietary estimates, not Google signals; positions are one sample for one location, device and moment.
"""
from __future__ import annotations

import base64
import math
import os
import re
from datetime import date, timedelta
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import tenancy
from .auth import utcnow
from .deps import api_ctx, get_db, get_fetcher
from .errors import AppError

router = APIRouter(prefix="/api/v1/t/{tenant_id}", tags=["search data"])
DFS = "https://api.dataforseo.com/v3"
PROVIDER_NOTE = "Licensed third-party estimate; not a Google metric and not a guarantee of ranking or traffic."


def _dfs_connection(db, ctx, connection_id, site_id):
    from .integrations import get_connection, require_connection

    c = get_connection(db, ctx, connection_id, site_id=site_id)
    if not c.provider.startswith("dataforseo"):
        raise AppError(422, "Use a DataForSEO connection")
    require_connection(c)
    return c


def _dfs(c, path: str, task: dict, http) -> dict:
    from .integrations import connection_secrets

    s = connection_secrets(c)
    token = base64.b64encode(f"{s['login']}:{s['password']}".encode()).decode()
    body = http.request("POST", f"{DFS}/{path}", headers={"Authorization": f"Basic {token}"}, json=[task]).json()
    t = (body.get("tasks") or [{}])[0]
    if t.get("status_code") != 20000:
        raise AppError(502, f"DataForSEO task failed: {t.get('status_code')} {t.get('status_message', '')}"[:300])
    return (t.get("result") or [{}])[0] or {}


def _location(c, country: str) -> int:
    code = (c.config.get("location_codes") or {}).get(country.upper())
    if not code:
        raise AppError(422, f"Add a DataForSEO location code for {country.upper()} on the connection")
    return int(code)


def _host(u: str) -> str:
    return (urlsplit(u if "//" in u else f"//{u}").hostname or "").lower().removeprefix("www.")


# ---------------------------------------------------------------- keywords, SERP, competitors


def keyword_ideas(c, seed: str, country: str, language: str, http, limit: int = 100) -> dict:
    r = _dfs(c, "dataforseo_labs/google/keyword_suggestions/live", {
        "keyword": seed, "location_code": _location(c, country), "language_code": language, "limit": min(limit, 1000),
        "include_serp_info": False, "include_seed_keyword": True}, http)
    rows = [(r.get("seed_keyword_data") or {}) | {"keyword": seed}] if r.get("seed_keyword_data") else []
    rows += r.get("items") or []
    return {"seed": seed, "country": country, "language": language, "provider": "DataForSEO Labs", "note": PROVIDER_NOTE,
            "keywords": [{"keyword": i.get("keyword"), "search_volume": (i.get("keyword_info") or {}).get("search_volume"),
                          "cpc": (i.get("keyword_info") or {}).get("cpc"), "competition": (i.get("keyword_info") or {}).get("competition_level"),
                          "difficulty": (i.get("keyword_properties") or {}).get("keyword_difficulty"),
                          "intent": (i.get("search_intent_info") or {}).get("main_intent")} for i in rows]}


def serp_check(c, keyword: str, domain: str, country: str, language: str, device: str, http) -> dict:
    if device not in ("desktop", "mobile"):
        raise AppError(422, "Device must be desktop or mobile")
    r = _dfs(c, "serp/google/organic/live/advanced", {"keyword": keyword, "location_code": _location(c, country),
                                                      "language_code": language, "device": device, "depth": 100}, http)
    items = r.get("items") or []
    organic = [i for i in items if i.get("type") == "organic"]
    target = _host(domain)
    mine = [i for i in organic if _host(i.get("url", "")) == target or _host(i.get("url", "")).endswith("." + target)]
    return {"keyword": keyword, "domain": target, "country": country, "language": language, "device": device,
            "position": mine[0].get("rank_group") if mine else None, "url": mine[0].get("url") if mine else None,
            "absolute_position": mine[0].get("rank_absolute") if mine else None, "searched_depth": 100,
            "serp_features": sorted({i.get("type") for i in items} - {"organic"}),
            "top_10": [{"position": i.get("rank_group"), "domain": _host(i.get("url", "")), "url": i.get("url"), "title": i.get("title")}
                       for i in organic[:10]],
            "checked_at": utcnow().isoformat(), "note": "One live sample for this location and device; personalisation is not represented."}


def competitors(c, domain: str, country: str, language: str, http) -> dict:
    r = _dfs(c, "dataforseo_labs/google/competitors_domain/live", {"target": _host(domain), "location_code": _location(c, country),
                                                                   "language_code": language, "limit": 25, "exclude_top_domains": True}, http)
    return {"domain": _host(domain), "provider": "DataForSEO Labs", "note": PROVIDER_NOTE + " Review relevance: shared keywords "
            "do not make a business a direct competitor.",
            "competitors": [{"domain": i.get("domain"), "shared_keywords": i.get("intersections"), "avg_position": i.get("avg_position"),
                             "estimated_traffic": ((i.get("full_domain_metrics") or {}).get("organic") or {}).get("etv")}
                            for i in r.get("items") or [] if i.get("domain") != _host(domain)]}


# ---------------------------------------------------------------- backlinks and authority


def backlinks(c, target: str, http, limit: int = 100) -> dict:
    t = _host(target)
    summary = _dfs(c, "backlinks/summary/live", {"target": t, "include_subdomains": True}, http)
    links = _dfs(c, "backlinks/backlinks/live", {"target": t, "mode": "one_per_domain", "limit": min(limit, 1000),
                                                 "order_by": ["rank,desc"]}, http)
    return {"target": t, "provider": "DataForSEO Backlinks", "note": PROVIDER_NOTE,
            "summary": {k: summary.get(k) for k in ("backlinks", "referring_domains", "referring_main_domains", "rank",
                                                     "backlinks_spam_score", "broken_backlinks", "first_seen")},
            "backlinks": [{"source_url": i.get("url_from"), "target_url": i.get("url_to"), "anchor": i.get("anchor"),
                           "dofollow": i.get("dofollow"), "domain_rank": i.get("domain_from_rank"), "first_seen": i.get("first_seen"),
                           "lost": bool(i.get("is_lost"))} for i in links.get("items") or []]}


def authority_metrics(db, ctx, site_id, targets: list[str], connection_ids: list, http) -> dict:
    """Provider authority scores side by side; each keeps its own name because the scales are not comparable."""
    from .integrations import connection_secrets, get_connection, require_connection

    hosts = [_host(t) for t in targets[:50] if _host(t)]
    if not hosts:
        raise AppError(422, "Enter at least one domain")
    out: dict[str, dict] = {h: {} for h in hosts}
    for cid in connection_ids[:3]:
        c = get_connection(db, ctx, cid, site_id=site_id)
        require_connection(c)
        if c.provider.startswith("dataforseo"):
            r = _dfs(c, "backlinks/bulk_ranks/live", {"targets": hosts}, http)
            for i in r.get("items") or []:
                out.setdefault(_host(i.get("target", "")), {})["dataforseo_rank"] = i.get("rank")
        elif c.provider == "moz":
            s = connection_secrets(c)
            body = http.request("POST", "https://lsapi.seomoz.com/v2/url_metrics", auth=(s["access_id"], s["secret_key"]),
                                json={"targets": hosts}).json()
            for h, row in zip(hosts, body.get("results", []), strict=False):
                out[h].update(moz_domain_authority=row.get("domain_authority"), moz_page_authority=row.get("page_authority"))
        elif c.provider == "ahrefs":
            s = connection_secrets(c)
            for h in hosts:
                body = http.request("GET", "https://api.ahrefs.com/v3/site-explorer/domain-rating", params={
                    "target": h, "date": utcnow().date().isoformat()}, headers={"Authorization": f"Bearer {s['api_key']}"}).json()
                out[h]["ahrefs_domain_rating"] = (body.get("domain_rating") or {}).get("domain_rating")
        else:
            raise AppError(422, "Authority metrics support DataForSEO, Moz and Ahrefs connections")
    return {"metrics": out, "checked_at": utcnow().isoformat(),
            "note": "Each score is the provider's proprietary estimate on its own scale. None is used by Google; do not average them."}


def unlinked_mentions(c, brand: str, brand_domains: list[str], http, fetcher, limit: int = 30) -> dict:
    """Pages mentioning the brand (provider content index) re-fetched to confirm whether they link to the brand's domains."""
    r = _dfs(c, "content_analysis/search/live", {"keyword": brand, "limit": min(limit, 100), "search_mode": "as_is"}, http)
    domains = {_host(d) for d in brand_domains}
    out = []
    for item in (r.get("items") or [])[:limit]:
        url = item.get("url")
        if not url or _host(url) in domains:
            continue
        page = fetcher.follow(url, max_bytes=2_000_000)
        if page.status != 200 or not page.is_html:
            out.append({"url": url, "state": "unavailable", "status": page.status})
            continue
        html = page.body.decode("utf-8", errors="replace")
        links = {_host(m) for m in re.findall(r'href=["\'](https?://[^"\']+)', html, re.I)}
        mentioned = re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", html, re.I) is not None
        out.append({"url": url, "title": (item.get("content_info") or {}).get("title"), "state": "verified",
                    "brand_text_present": mentioned, "links_to_brand": bool(links & domains or any(h.endswith("." + d) for h in links for d in domains)),
                    "checked_at": utcnow().isoformat()})
    return {"brand": brand, "provider": "DataForSEO Content Analysis + live verification",
            "unlinked": [o for o in out if o.get("state") == "verified" and o["brand_text_present"] and not o["links_to_brand"]],
            "all_checked": out, "note": "Outreach must be personal and relevant; never request paid or manipulative links."}


# ---------------------------------------------------------------- local rank grid


def grid_points(lat: float, lng: float, size: int, spacing_km: float) -> list[tuple[float, float]]:
    if size not in (3, 5, 7) or not 0.1 <= spacing_km <= 20:
        raise AppError(422, "Grid size must be 3, 5 or 7 and spacing 0.1-20 km")
    half = size // 2
    dlat = spacing_km / 110.574
    if not math.isfinite(lat) or not math.isfinite(lng) or abs(lat) + half * dlat >= 90 or abs(lng) > 180:
        raise AppError(422, "The grid must have valid coordinates and stay clear of the poles")
    dlng = spacing_km / (111.320 * math.cos(math.radians(lat)))
    return [(round(lat + (half - r) * dlat, 6), round((lng + (cc - half) * dlng + 180) % 360 - 180, 6))
            for r in range(size) for cc in range(size)]


def local_rank_grid(c, keyword: str, business: str, lat: float, lng: float, size: int, spacing_km: float, language: str,
                    device: str, http) -> dict:
    cells = []
    target = business.casefold().strip()
    for plat, plng in grid_points(lat, lng, size, spacing_km):
        try:
            r = _dfs(c, "serp/google/maps/live/advanced", {"keyword": keyword, "location_coordinate": f"{plat},{plng},14z",
                                                           "language_code": language, "device": device, "depth": 20}, http)
            items = r.get("items") or []
            rank = next((i.get("rank_group") for i in items if (i.get("title") or "").casefold().strip() == target), None)
            cells.append({"lat": plat, "lng": plng, "rank": rank, "status": "observed" if rank else "not_found", "depth": 20})
        except AppError as e:
            cells.append({"lat": plat, "lng": plng, "rank": None, "status": "failed", "error": e.message})
    found = [x["rank"] for x in cells if x["rank"]]
    return {"keyword": keyword, "business": business, "grid": size, "spacing_km": spacing_km, "device": device, "cells": cells,
            "found_in": f"{len(found)}/{len(cells)}", "average_rank_where_found": round(sum(found) / len(found), 2) if found else None,
            "checked_at": utcnow().isoformat(), "note": "Exact business-name match in Google Maps results at each point; one sample per point."}


# ---------------------------------------------------------------- content decay (from connected Search Console data)


def content_decay(db, ctx, site_id, *, days: int = 28, min_clicks: int = 20, drop: float = 0.3) -> dict:
    from .integrations_models import MetricPoint

    tenancy.get_site(db, ctx, site_id)
    if not 7 <= days <= 180:
        raise AppError(422, "Window must be 7-180 days")
    latest = db.scalar(select(func.max(MetricPoint.period_end)).where(MetricPoint.site_id == site_id, MetricPoint.metric == "gsc.clicks"))
    if not latest:
        return {"state": "unavailable", "reason": "Sync Search Console with the page dimension first", "pages": []}
    cur_start, prev_start = latest - timedelta(days=days - 1), latest - timedelta(days=2 * days - 1)

    def window(a: date, b: date) -> dict[str, float]:
        rows = db.execute(select(MetricPoint.dimensions["page"].astext, func.sum(MetricPoint.value)).where(
            MetricPoint.site_id == site_id, MetricPoint.metric == "gsc.clicks", MetricPoint.period_start >= a, MetricPoint.period_end <= b,
            MetricPoint.dimensions.has_key("page")).group_by(text("1")))
        return {p: v for p, v in rows if p}
    cur, prev = window(cur_start, latest), window(prev_start, cur_start - timedelta(days=1))
    pages = []
    for page, before in prev.items():
        after = cur.get(page, 0.0)
        if before >= min_clicks and (before - after) / before >= drop:
            pages.append({"page": page, "clicks_previous": before, "clicks_current": after, "change": round((after - before) / before, 3)})
    pages.sort(key=lambda x: x["clicks_previous"] - x["clicks_current"], reverse=True)
    return {"state": "ok", "window_days": days, "current": [cur_start, latest], "previous": [prev_start, cur_start - timedelta(days=1)],
            "pages": pages[:200], "note": "Equal consecutive windows; check seasonality, tracking changes and SERP changes before refreshing content."}


# ---------------------------------------------------------------- web plagiarism (Copyscape, operator key)


def plagiarism_check(text: str, fetcher_http) -> dict:
    user, key = os.environ.get("SVE_COPYSCAPE_USER"), os.environ.get("SVE_COPYSCAPE_KEY")
    if not (user and key):
        raise AppError(409, "Web plagiarism checks need SVE_COPYSCAPE_USER and SVE_COPYSCAPE_KEY (Copyscape Premium API)")
    if len(text.split()) < 15:
        raise AppError(422, "Provide at least 15 words")
    body = fetcher_http.request("POST", "https://www.copyscape.com/api/", data={"u": user, "k": key, "o": "csearch", "e": "UTF-8",
                                                                               "t": text[:30_000], "f": "json", "c": "10"}).json()
    if body.get("error"):
        raise AppError(502, f"Copyscape: {body['error']}")
    return {"matches": [{"url": r.get("url"), "title": r.get("title"), "words_matched": r.get("minwordsmatched"),
                         "percent_matched": r.get("percentmatched")} for r in body.get("result", [])],
            "words_checked": body.get("querywords"), "cost_usd": body.get("cost"), "checked_at": utcnow().isoformat(),
            "note": "Matches need review: quotations, syndicated content and your own copies elsewhere are legitimate."}


# ---------------------------------------------------------------- directory / citation monitoring


def _digits(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def check_listing(url: str, canonical: dict, fetcher, robots_agent: str = "artificiabot") -> dict:
    """Fetch one supplied directory listing (respecting that site's robots.txt) and check name, phone and address."""
    from . import robots

    p = urlsplit(url)
    rb_resp = fetcher.get(f"{p.scheme}://{p.netloc}/robots.txt", max_bytes=500_000)
    rb = robots.from_status(rb_resp.status if not rb_resp.error else None, rb_resp.body.decode("utf-8", errors="replace"))
    if not rb.can_fetch(robots_agent, url):
        return {"url": url, "state": "blocked_robots"}
    r = fetcher.follow(url, max_bytes=3_000_000)
    if r.status != 200:
        return {"url": url, "state": "unavailable", "status": r.status, "error": r.error}
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.body.decode("utf-8", errors="replace"))).casefold()
    phone = _digits(canonical.get("telephone", ""))
    addr_tokens = [t for t in re.findall(r"\w{3,}", (canonical.get("address") or "").casefold())]
    found = {"name": bool(canonical.get("name")) and canonical["name"].casefold() in text,
             "telephone": bool(phone) and phone[-9:] in _digits(text),
             "address": bool(addr_tokens) and sum(t in text for t in addr_tokens) / len(addr_tokens) >= 0.8}
    return {"url": r.url, "state": "checked", "found": found, "consistent": all(found.values()), "checked_at": utcnow().isoformat()}


# ---------------------------------------------------------------- routes

def _http():
    from .integrations import AdapterHTTP
    return AdapterHTTP()


def _log(db, ctx, action, site_id, **detail):
    tenancy.log(db, ctx, action, "site", site_id, **detail)
    db.commit()


@router.post("/sites/{site_id}/research/keywords")
def r_keywords(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        out = keyword_ideas(c, str(body["seed"])[:200], body.get("country", "US"), body.get("language", "en"), http, int(body.get("limit", 100)))
    _log(db, ctx, "research.keywords", site_id, seed=out["seed"], count=len(out["keywords"]))
    return out


@router.post("/sites/{site_id}/research/serp")
def r_serp(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        out = serp_check(c, str(body["keyword"])[:300], body.get("domain") or site.domain, body.get("country", "US"),
                         body.get("language", "en"), body.get("device", "desktop"), http)
    _log(db, ctx, "research.serp", site_id, keyword=out["keyword"], position=out["position"], device=out["device"], country=out["country"])
    return out


@router.post("/sites/{site_id}/research/competitors")
def r_competitors(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        return competitors(c, site.domain, body.get("country", "US"), body.get("language", "en"), http)


@router.post("/sites/{site_id}/research/backlinks")
def r_backlinks(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        out = backlinks(c, body.get("target") or site.domain, http, int(body.get("limit", 100)))
    _log(db, ctx, "research.backlinks", site_id, target=out["target"], **{k: out["summary"].get(k) for k in ("backlinks", "referring_domains")})
    return out


@router.post("/sites/{site_id}/research/authority")
def r_authority(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    with _http() as http:
        return authority_metrics(db, ctx, site_id, body.get("targets", []), [UUID(x) for x in body.get("connection_ids", [])], http)


@router.post("/sites/{site_id}/research/unlinked-mentions")
def r_unlinked(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db),
               fetcher=Depends(get_fetcher)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        out = unlinked_mentions(c, str(body["brand"])[:200], body.get("domains") or [site.domain], http, fetcher)
    _log(db, ctx, "research.unlinked_mentions", site_id, brand=out["brand"], unlinked=len(out["unlinked"]))
    return out


@router.post("/sites/{site_id}/research/local-grid")
def r_grid(site_id: UUID, body: dict = Body(...), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    c = _dfs_connection(db, ctx, UUID(body["connection_id"]), site_id)
    with _http() as http:
        out = local_rank_grid(c, str(body["keyword"])[:300], str(body["business"])[:300], float(body["lat"]), float(body["lng"]),
                              int(body.get("size", 5)), float(body.get("spacing_km", 1)), body.get("language", "en"),
                              body.get("device", "mobile"), http)
    _log(db, ctx, "research.local_grid", site_id, **{k: out[k] for k in ("keyword", "grid", "spacing_km", "found_in", "cells")})
    return out


@router.get("/sites/{site_id}/research/local-grid")
def r_grid_history(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from .models import AuditEvent

    tenancy.get_site(db, ctx, site_id)
    rows = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id, AuditEvent.action == "research.local_grid",
                                               AuditEvent.object_id == str(site_id)).order_by(AuditEvent.created_at.desc()).limit(50))
    return [{"observed_at": r.created_at, **r.detail} for r in rows]


@router.get("/sites/{site_id}/content-decay")
def r_decay(site_id: UUID, days: int = 28, min_clicks: int = 20, drop: float = 0.3, ctx: tenancy.Ctx = Depends(api_ctx),
            db: Session = Depends(get_db)):
    return content_decay(db, ctx, site_id, days=days, min_clicks=min_clicks, drop=drop)


@router.post("/content/{asset_id}/plagiarism")
def r_plagiarism(asset_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from .intelligence import scoped
    from .intelligence_models import ContentAsset

    ctx.require("site.manage")
    asset = scoped(db, ctx, ContentAsset, asset_id)
    with _http() as http:
        out = plagiarism_check(asset.body, http)
    tenancy.log(db, ctx, "content.plagiarism_checked", "content", asset.id, matches=len(out["matches"]))
    from .execution import meter_usage
    meter_usage(db, ctx.tenant.id, "plagiarism_checks", 1, source="copyscape", key=f"plagiarism:{asset.id}:{utcnow():%Y%m%d%H%M%S}",
                cost_usd=float(out.get("cost_usd") or 0))
    db.commit()
    return out


@router.post("/entities/{entity_id}/listings/check")
def r_listings(entity_id: UUID, urls: list[str] = Body(..., embed=True, max_length=50), ctx: tenancy.Ctx = Depends(api_ctx),
               db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    from .config import get_settings
    from .intelligence import compare_entity, event, scoped
    from .intelligence_models import EntityProfile
    from .net import normalize_url

    ctx.require("site.manage")
    obj = scoped(db, ctx, EntityProfile, entity_id)
    results = []
    for u in urls:
        if not (n := normalize_url(u)):
            raise AppError(422, f"Invalid listing URL: {u[:100]}")
        results.append(check_listing(n, obj.canonical, fetcher, get_settings().robots_token.lower()))
    checked = [r for r in results if r["state"] == "checked"]
    observations = [{"source": {"url": r["url"], "observed_at": r["checked_at"], "method": "directory listing fetch"},
                     "authorized": True, "fields": {"listing_check": r["found"]}} for r in checked]
    obj.observations = [o for o in obj.observations if "listing_check" not in o.get("fields", {})][:4900] + observations
    obj.analysis = {**compare_entity(obj.canonical, obj.observations),
                    "listings": {"checked": len(checked), "consistent": sum(r["consistent"] for r in checked), "results": results}}
    event(db, ctx, "entity.listings_checked", obj, checked=len(checked))
    db.commit()
    return obj.analysis["listings"]
