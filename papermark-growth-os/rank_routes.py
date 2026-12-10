"""Rank tracking suite (Serpple parity), on the server.

- Rank tracker projects: keywords with tags and notes, daily Google SERP checks (DataForSEO), full position
  history, competitor positions from the same SERP, SERP features, featured-snippet ownership.
- Analytics: improved/declined rankings, cannibalization, visibility score per keyword and per domain,
  rank distribution, SERP feature summary, competitors discovered in the SERPs, search volume rise/drop.
- Keyword research (Google autocomplete, optional DataForSEO volumes), keyword clustering (SERP overlap,
  else word overlap), auto keyword suggestions for a domain.
- Google Search Console clicks/impressions per tracked keyword; index-status monitoring (URL Inspection API).
- Backlink monitoring: checks each linking page, records live/lost/nofollow/anchor changes and alerts on them.
- Custom CSV/PDF reports with chosen fields, white-label branding, email delivery (SMTP when configured),
  live report links that always show current data, drag-and-drop widget layout, bug reports.
"""

from __future__ import annotations

import base64
import html as html_lib
import io
import logging
import re
import secrets
import smtplib
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from urllib.parse import urljoin, urlsplit

import growth_routes as g
import httpx
import sve_routes
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from sve import crawler as sve_crawler
from sve.politeness import PoliteFetcher

log = logging.getLogger("papermark.rank")
router = APIRouter()
srv = None  # server module, set by server.py

MAX_KEYWORDS = 500  # per project: one SERP call per keyword per refresh
INDEX_BATCH = 200  # URL Inspection quota is 2,000/day per property
BACKLINK_DELAY_S = 1.0  # gap between requests to one linking site
SERP_WORKERS = 4
# Organic CTR by position (industry averages); the visibility score is CTR(position) / CTR(1).
CTR = [31.7, 24.7, 18.7, 13.6, 9.5, 6.2, 4.2, 3.1, 3.0, 2.8]
WIDGETS = ("summary", "distribution", "improved", "declined", "cannibalization", "features", "competitors", "discovered", "volume")
FIELDS = ("keyword", "tags", "position", "previous", "change", "best", "url", "volume", "score", "features", "snippet",
          "clicks", "impressions", "notes", "competitors", "checked")
DEFAULT_FIELDS = ("keyword", "position", "change", "url", "volume", "score")
STOP = set("a an and are as at be by for from how i in is it of on or the to vs what when where which who why with your my near".split())


# ================================================================ state


def _rank(ws: dict) -> dict:
    r = ws.setdefault("rank", {})
    for k, v in (("projects", {}), ("backlinks", []), ("index", {}), ("feedback", []), ("live", {})):
        r.setdefault(k, v)
    return r


def _project(ws: dict, pid: str) -> dict:
    p = _rank(ws)["projects"].get(pid)
    if not p:
        raise HTTPException(404, "Rank project not found")
    return p


def _host(u: str) -> str:
    u = u if "//" in u else "https://" + u
    return (urlsplit(u.strip()).hostname or "").lower().removeprefix("www.")


def _owns(host: str, domain: str) -> bool:
    return bool(domain) and (host == domain or host.endswith("." + domain))


def ctr_score(pos) -> float:
    if not pos:
        return 0.0
    c = CTR[pos - 1] if pos <= 10 else 1.0 if pos <= 20 else 0.0
    return round(100 * c / CTR[0], 1)


# ================================================================ SERP data


def parse_serp(items: list[dict]) -> dict:
    organic = [
        {"pos": i.get("rank_group"), "url": i.get("url") or "", "domain": _host(i.get("url") or ""), "title": i.get("title")}
        for i in items
        if i.get("type") == "organic" and i.get("url")
    ]
    snippet = next((i.get("url") for i in items if i.get("type") == "featured_snippet"), None)
    return {"organic": organic, "features": sorted({i.get("type") for i in items if i.get("type")} - {"organic"}), "snippet": snippet}


def fetch_serp(k: dict, keyword: str, country: str, language: str, device: str, default_loc: int = 2840) -> dict:
    conn, call = sve_routes._patch_dfs_secrets(k)
    loc = int((conn.config.get("location_codes") or {}).get(country.upper()) or default_loc)
    r = call("serp/google/organic/live/advanced",
             {"keyword": keyword, "location_code": loc, "language_code": language, "device": device, "depth": 100})
    return parse_serp(r.get("items") or [])


def fetch_volumes(k: dict, keywords: list[str], country: str, language: str) -> dict[str, int | None]:
    conn, call = sve_routes._patch_dfs_secrets(k)
    loc = int((conn.config.get("location_codes") or {}).get(country.upper()) or 2840)
    out: dict[str, int | None] = {}
    for i in range(0, len(keywords), 700):
        r = call("dataforseo_labs/google/keyword_overview/live",
                 {"keywords": keywords[i:i + 700], "location_code": loc, "language_code": language})
        for it in r.get("items") or []:
            out[(it.get("keyword") or "").lower()] = (it.get("keyword_info") or {}).get("search_volume")
    return out


def observe(serp: dict, domain: str, competitors: list[str], day: str) -> dict:
    org = serp["organic"]
    mine = [o for o in org if _owns(o["domain"], domain)]
    comp = {}
    for c in competitors:
        hit = next((o for o in org if _owns(o["domain"], c)), None)
        comp[c] = {"position": hit["pos"], "url": hit["url"]} if hit else {"position": None, "url": None}
    return {
        "date": day,
        "position": mine[0]["pos"] if mine else None,
        "url": mine[0]["url"] if mine else None,
        "urls": list(dict.fromkeys(o["url"] for o in mine)),
        "features": serp["features"],
        "snippet": serp["snippet"],
        "snippet_owned": bool(serp["snippet"] and _owns(_host(serp["snippet"]), domain)),
        "comp": comp,
        "top10": [{"pos": o["pos"], "domain": o["domain"], "url": o["url"]} for o in org[:10]],
    }


def _record(kw: dict, entry: dict) -> None:
    hist = [h for h in kw.setdefault("history", []) if h["date"] != entry["date"]]
    kw["history"] = (hist + [entry])[-400:]


# ================================================================ analytics (pure)


def _last(kw: dict, n: int = 1) -> dict | None:
    h = kw.get("history") or []
    return h[-n] if len(h) >= n else None


def keyword_row(kw: dict) -> dict:
    cur, prev = _last(kw), _last(kw, 2)
    pos = cur and cur["position"]
    ppos = prev and prev["position"]
    change = None if not cur or not prev else (ppos or 101) - (pos or 101) if (pos or ppos) else 0
    best = min((h["position"] for h in kw.get("history") or [] if h["position"]), default=None)
    gsc = kw.get("gsc") or {}
    return {
        "id": kw["id"],
        "keyword": kw["keyword"],
        "tags": kw.get("tags") or [],
        "notes": kw.get("notes") or "",
        "position": pos,
        "previous": ppos,
        "change": change,
        "best": best,
        "url": cur and cur["url"],
        "volume": kw.get("volume"),
        "score": ctr_score(pos),
        "features": (cur or {}).get("features") or [],
        "snippet": bool(cur and cur.get("snippet_owned")),
        "clicks": gsc.get("clicks"),
        "impressions": gsc.get("impressions"),
        "competitors": {c: v["position"] for c, v in ((cur or {}).get("comp") or {}).items()},
        "checked": cur and cur["date"],
    }


def movers(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    moved = [r for r in rows if r["change"]]
    up = sorted([r for r in moved if r["change"] > 0], key=lambda r: -r["change"])
    down = sorted([r for r in moved if r["change"] < 0], key=lambda r: r["change"])
    return up, down


def cannibalization(keywords: list[dict], days: int = 14) -> list[dict]:
    """Keywords where more than one of your URLs ranks now, or the ranking URL changed in the last `days` checks."""
    out = []
    for kw in keywords:
        hist = (kw.get("history") or [])[-days:]
        if not hist:
            continue
        now = hist[-1].get("urls") or []
        seen = list(dict.fromkeys(h["url"] for h in hist if h.get("url")))
        if len(now) > 1 or len(seen) > 1:
            out.append({"keyword": kw["keyword"], "id": kw["id"], "ranking_now": now, "urls_seen": seen,
                        "reason": "several of your pages rank together" if len(now) > 1 else "the ranking page keeps changing"})
    return out


def distribution(rows: list[dict]) -> dict:
    d = {"top3": 0, "top10": 0, "top20": 0, "top100": 0, "not_ranking": 0, "unchecked": 0}
    for r in rows:
        p = r["position"]
        if r["checked"] is None:
            d["unchecked"] += 1
        elif not p:
            d["not_ranking"] += 1
        else:
            d["top3" if p <= 3 else "top10" if p <= 10 else "top20" if p <= 20 else "top100"] += 1
    return d


def visibility(keywords: list[dict], domain: str, competitors: list[str]) -> dict:
    """Average visibility score (0-100) for you and each competitor on the latest check of every keyword."""
    checked = [_last(k) for k in keywords if _last(k)]
    if not checked:
        return {}
    out = {domain: round(sum(ctr_score(h["position"]) for h in checked) / len(checked), 1)}
    for c in competitors:
        out[c] = round(sum(ctr_score((h.get("comp", {}).get(c) or {}).get("position")) for h in checked) / len(checked), 1)
    return out


def trend(keywords: list[dict], domain: str, competitors: list[str], days: int = 30) -> list[dict]:
    by_day: dict[str, list[dict]] = defaultdict(list)
    for k in keywords:
        for h in (k.get("history") or [])[-days:]:
            by_day[h["date"]].append(h)
    out = []
    for day in sorted(by_day)[-days:]:
        hs = by_day[day]
        ranked = [h["position"] for h in hs if h["position"]]
        row = {"date": day, "avg_position": round(sum(ranked) / len(ranked), 1) if ranked else None,
               "visibility": {domain: round(sum(ctr_score(h["position"]) for h in hs) / len(hs), 1)}}
        for c in competitors:
            row["visibility"][c] = round(sum(ctr_score((h.get("comp", {}).get(c) or {}).get("position")) for h in hs) / len(hs), 1)
        out.append(row)
    return out


def feature_summary(keywords: list[dict]) -> list[dict]:
    seen, owned = Counter(), 0
    for k in keywords:
        h = _last(k)
        if h:
            seen.update(h.get("features") or [])
            owned += bool(h.get("snippet_owned"))
    return [{"feature": f, "keywords": n, **({"owned": owned} if f == "featured_snippet" else {})} for f, n in seen.most_common()]


def discovered_competitors(keywords: list[dict], domain: str, tracked: list[str], limit: int = 15) -> list[dict]:
    """Domains that appear most often in the top 10 of your keywords and that you are not tracking yet."""
    hits: dict[str, list[int]] = defaultdict(list)
    for k in keywords:
        h = _last(k)
        for o in (h or {}).get("top10") or []:
            d = o["domain"]
            if d and not _owns(d, domain) and not any(_owns(d, t) for t in tracked):
                hits[d].append(o["pos"])
    rows = [{"domain": d, "keywords": len(p), "avg_position": round(sum(p) / len(p), 1)} for d, p in hits.items()]
    return sorted(rows, key=lambda r: (-r["keywords"], r["avg_position"]))[:limit]


def volume_moves(keywords: list[dict]) -> dict:
    rise, drop = [], []
    for k in keywords:
        vh = k.get("volume_history") or []
        if len(vh) >= 2 and vh[-1]["v"] is not None and vh[-2]["v"]:
            pct = round(100 * (vh[-1]["v"] - vh[-2]["v"]) / vh[-2]["v"], 1)
            row = {"keyword": k["keyword"], "from": vh[-2]["v"], "to": vh[-1]["v"], "change_pct": pct}
            (rise if pct > 0 else drop if pct < 0 else []).append(row)
    return {"rise": sorted(rise, key=lambda r: -r["change_pct"]), "drop": sorted(drop, key=lambda r: r["change_pct"])}


def _tokens(s: str) -> set[str]:
    return {w.rstrip("s") if len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}


def cluster_keywords(keywords: list[str], serps: dict[str, list[str]] | None = None, min_shared: int = 3) -> list[dict]:
    """Group keywords. With SERP data, two keywords join when their top-10 URLs share `min_shared` results
    (Google treats them as one topic); otherwise when their meaningful words overlap (Jaccard >= 0.5)."""
    serps = {k.lower(): set(v) for k, v in (serps or {}).items()}
    clusters: list[dict] = []
    for kw in dict.fromkeys(k.strip() for k in keywords if k.strip()):
        t, urls = _tokens(kw), serps.get(kw.lower())
        best, best_s = None, 0.0
        for c in clusters:
            if urls and c["urls"]:
                s = len(urls & c["urls"]) / 10 if len(urls & c["urls"]) >= min_shared else 0
            else:
                s = len(t & c["tokens"]) / len(t | c["tokens"]) if t and c["tokens"] else 0
                s = s if s >= 0.5 else 0
            if s > best_s:
                best, best_s = c, s
        if best:
            best["keywords"].append(kw)
            best["tokens"] &= t or best["tokens"]
            best["urls"] = best["urls"] or (urls or set())
        else:
            clusters.append({"keywords": [kw], "tokens": set(t), "urls": urls or set()})
    out = []
    for c in clusters:
        name = " ".join(sorted(c["tokens"])) if c["tokens"] else min(c["keywords"], key=len)
        out.append({"name": name or c["keywords"][0], "keywords": c["keywords"], "method": "serp" if c["urls"] else "words"})
    return sorted(out, key=lambda c: -len(c["keywords"]))


# ================================================================ refresh


def _alerts_for(p: dict, before: dict[str, dict | None], kws: list[dict]) -> list[str]:
    rules = p.get("alerts") or {}
    drop, msgs = int(rules.get("drop_by") or 0), []
    for kw in kws:
        old, new = before.get(kw["id"]), _last(kw)
        if not new or not old:
            continue
        o, n = old["position"], new["position"]
        if drop and o and (n or 101) - o >= drop:
            msgs.append(f"“{kw['keyword']}” dropped from #{o} to {'#' + str(n) if n else 'outside the top 100'}")
        elif rules.get("top10_exit", True) and o and o <= 10 and (not n or n > 10):
            msgs.append(f"“{kw['keyword']}” left the top 10 (#{o} → {'#' + str(n) if n else 'not ranking'})")
        if old.get("snippet_owned") and not new.get("snippet_owned"):
            msgs.append(f"Lost the featured snippet for “{kw['keyword']}”")
    return msgs


def _fire(key: str, metric: str, messages: list[str]) -> list[dict]:
    fired = [{"id": g._id("AL"), "rule_id": "rank", "metric": metric, "at": g._now(), "deliveries": [], "message": m[:300]}
             for m in messages[:50]]
    if fired:
        with g._ws(key) as ws:
            ws["alerts"] = (fired + ws["alerts"])[:500]
        g._deliver_alerts(key, fired)
    return fired


def refresh_project(key: str, pid: str, keyword_ids: list[str] | None = None) -> dict:
    k = g._keys_for_ws(key)
    with g._ws(key) as ws:
        p = _project(ws, pid)
        kws = [dict(kw) for kw in p["keywords"].values() if not keyword_ids or kw["id"] in keyword_ids]
        p["refresh"] = {"state": "running", "done": 0, "total": len(kws), "started_at": g._now()}
        conf = {c: p[c] for c in ("domain", "competitors", "country", "language", "device")}
    day = str(datetime.now(UTC).date())
    before = {kw["id"]: _last(kw) for kw in kws}
    results: dict[str, dict] = {}
    errors: list[str] = []

    def one(kw):
        try:
            serp = fetch_serp(k, kw["keyword"], conf["country"], conf["language"], conf["device"])
            results[kw["id"]] = observe(serp, conf["domain"], conf["competitors"], day)
        except HTTPException as e:
            errors.append(f"{kw['keyword']}: {e.detail}")

    with ThreadPoolExecutor(SERP_WORKERS) as ex:
        list(ex.map(one, kws))
    volumes, gsc = {}, {}
    try:
        volumes = fetch_volumes(k, [kw["keyword"] for kw in kws], conf["country"], conf["language"]) if kws else {}
    except HTTPException as e:
        log.info("rank: volumes unavailable: %s", e.detail)
    if k.get("GSC_SITE") and (k.get("GSC_SERVICE_ACCOUNT") or k.get("GOOGLE_REFRESH_TOKEN")):
        try:
            end = date.today() - timedelta(days=3)
            for r in srv.gsc_query(k, end - timedelta(days=29), end, ["query"], row_limit=25000):
                gsc[r["keys"][0].lower()] = {"clicks": int(r["clicks"]), "impressions": int(r["impressions"]),
                                             "ctr": round(100 * r["ctr"], 2), "position": round(r["position"], 1), "at": g._now()}
        except (HTTPException, httpx.HTTPError, KeyError, ValueError) as e:
            log.info("rank: GSC unavailable: %s", getattr(e, "detail", e))
    with g._ws(key) as ws:
        p = _project(ws, pid)
        for kid, entry in results.items():
            kw = p["keywords"].get(kid)
            if kw:
                _record(kw, entry)
        for kw in p["keywords"].values():
            v = volumes.get(kw["keyword"].lower(), "missing")
            if v != "missing":
                kw["volume"] = v
                vh = [x for x in kw.setdefault("volume_history", []) if x["at"][:7] != day[:7]]
                kw["volume_history"] = (vh + [{"at": day, "v": v}])[-24:]
            if kw["keyword"].lower() in gsc:
                kw["gsc"] = gsc[kw["keyword"].lower()]
        state = "failed" if kws and not results else "partial" if errors else "completed"
        p["refresh"] = {"state": state, "done": len(results), "total": len(kws), "finished_at": g._now(), "errors": errors[:20]}
        updated = [p["keywords"][kid] for kid in results if kid in p["keywords"]]
        g._meter(ws, "serp_checks", len(results))
        msgs = _alerts_for(p, before, updated)
        name = p["name"]
    _fire(key, "rank_change", [f"{name}: {m}" for m in msgs])
    return {"state": state, "checked": len(results), "total": len(kws), "errors": errors[:20], "alerts": len(msgs)}


# ================================================================ projects & keywords


def _summary(p: dict) -> dict:
    kws = list(p["keywords"].values())
    rows = [keyword_row(k) for k in kws]
    up, down = movers(rows)
    ranked = [r["position"] for r in rows if r["position"]]
    return {
        "keywords": len(rows),
        "avg_position": round(sum(ranked) / len(ranked), 1) if ranked else None,
        "visibility": visibility(kws, p["domain"], p["competitors"]),
        "improved": len(up),
        "declined": len(down),
        "distribution": distribution(rows),
    }


def _public(p: dict) -> dict:
    return {k: v for k, v in p.items() if k != "keywords"} | {"summary": _summary(p)}


@router.get("/api/rank/projects")
def projects_list(req: Request):
    return {"projects": [_public(p) for p in _rank(g._read(g._key(req)))["projects"].values()]}


@router.post("/api/rank/projects")
def projects_create(req: Request, body: dict = Body(...)):
    domain = _host(str(body.get("domain") or ""))
    if not domain or "." not in domain:
        raise HTTPException(422, "Enter the website domain to track, e.g. example.com")
    p = {
        "id": g._id("RP"),
        "name": str(body.get("name") or domain)[:120],
        "domain": domain,
        "country": str(body.get("country") or "US").upper()[:2],
        "language": str(body.get("language") or "en")[:5],
        "device": "mobile" if body.get("device") == "mobile" else "desktop",
        "competitors": [c for c in dict.fromkeys(_host(c) for c in body.get("competitors") or []) if c and c != domain][:10],
        "keywords": {},
        "widgets": list(WIDGETS),
        "alerts": {"drop_by": 5, "top10_exit": True},
        "branding": {},
        "created_at": g._now(),
        "refresh": {"state": "never"},
    }
    with g._ws(g._key(req)) as ws:
        _rank(ws)["projects"][p["id"]] = p
    _add_keywords(g._key(req), p["id"], body.get("keywords") or [], body.get("tags") or [])
    return _public(g._read(g._key(req))["rank"]["projects"][p["id"]])


@router.patch("/api/rank/projects/{pid}")
def projects_update(req: Request, pid: str, body: dict = Body(...)):
    with g._ws(g._key(req)) as ws:
        p = _project(ws, pid)
        if "name" in body:
            p["name"] = str(body["name"])[:120] or p["name"]
        if "competitors" in body:
            p["competitors"] = [c for c in dict.fromkeys(_host(c) for c in body["competitors"]) if c and c != p["domain"]][:10]
        if "widgets" in body:
            order = [w for w in body["widgets"] if w in WIDGETS]
            p["widgets"] = order + [w for w in WIDGETS if w not in order] if order else list(WIDGETS)
        if "hidden_widgets" in body:
            p["hidden_widgets"] = [w for w in body["hidden_widgets"] if w in WIDGETS]
        if "alerts" in body:
            a = body["alerts"] or {}
            p["alerts"] = {"drop_by": max(0, min(int(a.get("drop_by") or 0), 100)), "top10_exit": bool(a.get("top10_exit", True))}
        if "branding" in body:
            b = body["branding"] or {}
            p["branding"] = {k: str(b.get(k) or "")[:300_000 if k == "logo_base64" else 200] for k in
                             ("company", "primary_color", "logo_base64", "footer", "email_intro")}
        if "device" in body:
            p["device"] = "mobile" if body["device"] == "mobile" else "desktop"
        return _public(p)


@router.delete("/api/rank/projects/{pid}")
def projects_delete(req: Request, pid: str):
    with g._ws(g._key(req)) as ws:
        r = _rank(ws)
        r["projects"].pop(pid, None)
        r["live"] = {t: v for t, v in r["live"].items() if v["project"] != pid}
        r["backlinks"] = [b for b in r["backlinks"] if b.get("project") != pid]
    return {"ok": True}


def _add_keywords(key: str, pid: str, keywords: list[str], tags: list[str]) -> dict:
    added = skipped = 0
    with g._ws(key) as ws:
        p = _project(ws, pid)
        have = {k["keyword"].lower() for k in p["keywords"].values()}
        for raw in keywords:
            kw = re.sub(r"\s+", " ", str(raw)).strip()[:200]
            if not kw or kw.lower() in have:
                skipped += bool(kw)
                continue
            if len(p["keywords"]) >= MAX_KEYWORDS:
                raise HTTPException(422, f"A project tracks up to {MAX_KEYWORDS} keywords. Remove some first.")
            kid = g._id("KW")
            p["keywords"][kid] = {"id": kid, "keyword": kw, "tags": [str(t)[:40] for t in tags][:10], "notes": "",
                                  "added_at": g._now(), "history": []}
            have.add(kw.lower())
            added += 1
    return {"added": added, "skipped": skipped}


@router.get("/api/rank/projects/{pid}")
def project_get(req: Request, pid: str, tag: str = ""):
    p = _project(g._read(g._key(req)), pid)
    kws = [k for k in p["keywords"].values() if not tag or tag in (k.get("tags") or [])]
    rows = [keyword_row(k) for k in kws]
    up, down = movers(rows)
    return _public(p) | {
        "rows": sorted(rows, key=lambda r: (r["position"] is None, r["position"] or 0, r["keyword"])),
        "tags": sorted({t for k in p["keywords"].values() for t in k.get("tags") or []}),
        "widgets_data": {
            "improved": up[:10],
            "declined": down[:10],
            "cannibalization": cannibalization(kws),
            "features": feature_summary(kws),
            "discovered": discovered_competitors(kws, p["domain"], p["competitors"]),
            "volume": volume_moves(kws),
            "trend": trend(kws, p["domain"], p["competitors"]),
        },
    }


@router.post("/api/rank/projects/{pid}/keywords")
def keywords_add(req: Request, pid: str, keywords: list[str] | str = Body(...), tags: list[str] = Body([])):
    if isinstance(keywords, str):
        keywords = keywords.splitlines()
    return _add_keywords(g._key(req), pid, keywords, tags)


@router.patch("/api/rank/projects/{pid}/keywords/{kid}")
def keyword_update(req: Request, pid: str, kid: str, body: dict = Body(...)):
    with g._ws(g._key(req)) as ws:
        kw = _project(ws, pid)["keywords"].get(kid)
        if not kw:
            raise HTTPException(404, "Keyword not found")
        if "notes" in body:
            kw["notes"] = str(body["notes"] or "")[:5000]
        if "tags" in body:
            kw["tags"] = [str(t).strip()[:40] for t in body["tags"] if str(t).strip()][:10]
        return keyword_row(kw)


@router.delete("/api/rank/projects/{pid}/keywords/{kid}")
def keyword_delete(req: Request, pid: str, kid: str):
    with g._ws(g._key(req)) as ws:
        _project(ws, pid)["keywords"].pop(kid, None)
    return {"ok": True}


@router.get("/api/rank/projects/{pid}/keywords/{kid}")
def keyword_detail(req: Request, pid: str, kid: str):
    kw = _project(g._read(g._key(req)), pid)["keywords"].get(kid)
    if not kw:
        raise HTTPException(404, "Keyword not found")
    return keyword_row(kw) | {"history": kw.get("history") or [], "volume_history": kw.get("volume_history") or [], "gsc": kw.get("gsc")}


@router.post("/api/rank/projects/{pid}/refresh")
def project_refresh(req: Request, pid: str, wait: bool = Body(False, embed=True)):
    key = g._key(req)
    p = _project(g._read(key), pid)
    if not p["keywords"]:
        raise HTTPException(422, "Add keywords to this project first")
    srv.need(g._keys_for_ws(key), "DATAFORSEO_LOGIN")
    if (p.get("refresh") or {}).get("state") == "running" and not wait:
        return {"state": "running"}
    if wait:
        return refresh_project(key, pid)
    threading.Thread(target=refresh_project, args=(key, pid), daemon=True).start()
    return {"state": "running", "total": len(p["keywords"])}


@router.get("/api/rank/projects/{pid}/suggested")
def keywords_suggested(req: Request, pid: str):
    """Keywords the domain already ranks for (Semrush, Ahrefs or DataForSEO Labs), minus the ones tracked."""
    key = g._key(req)
    p = _project(g._read(key), pid)
    k = g._keys_for_ws(key)
    have = {kw["keyword"].lower() for kw in p["keywords"].values()}
    rows, source = [], ""
    for prov, need in (("semrush", "SEMRUSH_KEY"), ("ahrefs", "AHREFS_KEY")):
        if k.get(need):
            rows, source = srv.positions(req, p["domain"], prov)["rows"], prov
            break
    if not source:
        conn, call = sve_routes._patch_dfs_secrets(k)
        loc = int((conn.config.get("location_codes") or {}).get(p["country"]) or 2840)
        r = call("dataforseo_labs/google/ranked_keywords/live",
                 {"target": p["domain"], "location_code": loc, "language_code": p["language"], "limit": 200})
        rows, source = [
            {"keyword": (i.get("keyword_data") or {}).get("keyword"),
             "position": (((i.get("ranked_serp_element") or {}).get("serp_item")) or {}).get("rank_group"),
             "volume": ((i.get("keyword_data") or {}).get("keyword_info") or {}).get("search_volume")}
            for i in r.get("items") or []
        ], "dataforseo"
    rows = [r for r in rows if r.get("keyword") and r["keyword"].lower() not in have]
    return {"source": source, "keywords": sorted(rows, key=lambda r: -(r.get("volume") or 0))[:200]}


# ================================================================ keyword research & clusters

QUESTION_PREFIXES = ("how", "what", "why", "best", "is", "can", "where", "vs")


def autocomplete(q: str, country: str = "US", language: str = "en") -> list[str]:
    try:
        r = httpx.get("https://suggestqueries.google.com/complete/search",
                      params={"client": "firefox", "q": q, "hl": language, "gl": country.lower()}, timeout=10)
        data = r.json() if r.status_code == 200 else []
        return [s for s in (data[1] if len(data) > 1 else []) if isinstance(s, str)]
    except (httpx.HTTPError, ValueError):
        return []


@router.post("/api/rank/research")
def research(req: Request, seed: str = Body(...), country: str = Body("US"), language: str = Body("en"), deep: bool = Body(True)):
    seed = seed.strip()
    if not seed:
        raise HTTPException(422, "Enter a seed keyword")
    queries = [seed]
    if deep:
        queries += [f"{seed} {c}" for c in "abcdefghijklmnopqrstuvwxyz"] + [f"{w} {seed}" for w in QUESTION_PREFIXES]
    with ThreadPoolExecutor(6) as ex:
        found = [s for batch in ex.map(lambda q: autocomplete(q, country, language), queries) for s in batch]
    ideas = list(dict.fromkeys([seed.lower()] + [s.lower() for s in found]))[:300]
    rows = [{"keyword": i, "volume": None, "source": "google_autocomplete",
             "question": i.split(" ", 1)[0] in ("how", "what", "why", "is", "can", "where", "when", "who", "which")} for i in ideas]
    k = srv.keys_for(req)
    if k.get("DATAFORSEO_LOGIN") and k.get("DATAFORSEO_PASSWORD"):
        try:
            vols = fetch_volumes(k, ideas, country, language)
            for r in rows:
                r["volume"] = vols.get(r["keyword"])
        except HTTPException as e:
            log.info("research: volumes unavailable: %s", e.detail)
    rows.sort(key=lambda r: -(r["volume"] or 0))
    return {"seed": seed, "ideas": rows, "clusters": cluster_keywords([r["keyword"] for r in rows]),
            "volume_source": "DataForSEO" if any(r["volume"] is not None for r in rows) else None}


@router.post("/api/rank/clusters")
def clusters(req: Request, keywords: list[str] | str = Body(...), project: str = Body("")):
    if isinstance(keywords, str):
        keywords = keywords.splitlines()
    serps = {}
    if project:
        for kw in _project(g._read(g._key(req)), project)["keywords"].values():
            h = _last(kw)
            if h and h.get("top10"):
                serps[kw["keyword"]] = [o["url"] for o in h["top10"]]
    return {"clusters": cluster_keywords(keywords, serps)}


# ================================================================ backlink monitoring


def _links_to(body: bytes, base: str, target: str) -> list[dict]:
    from lxml import html as lx

    try:
        doc = lx.fromstring(body)
    except (ValueError, TypeError) as e:  # empty or undecodable page
        log.info("backlinks: unparsable %s: %s", base, e)
        return []
    t_host, t_path = _host(target), urlsplit(target if "//" in target else "https://" + target).path.rstrip("/")
    meta = " ".join(doc.xpath("//meta[@name='robots']/@content")).lower()
    out = []
    for a in doc.xpath("//a[@href]"):
        u = urljoin(base, a.get("href"))
        if not _owns(_host(u), t_host) or (t_path and urlsplit(u).path.rstrip("/") != t_path):
            continue
        rel = sorted(set((a.get("rel") or "").lower().split()) & {"nofollow", "sponsored", "ugc"})
        out.append({"href": u, "anchor": " ".join(a.text_content().split())[:200], "rel": rel, "page_noindex": "noindex" in meta})
    return out


def check_backlinks(key: str, ids: list[str] | None = None, sleep=time.sleep) -> dict:
    with g._ws(key) as ws:
        todo = [dict(b) for b in _rank(ws)["backlinks"] if not ids or b["id"] in ids]
    robots: dict[str, object] = {}
    results: dict[str, dict] = {}
    raw = g._fetcher()
    fetchers: dict[str, PoliteFetcher] = {}
    for b in todo:
        src = b["source"]
        sp = urlsplit(src)
        origin = f"{sp.scheme}://{sp.netloc}"
        f = fetchers.get(origin) or fetchers.setdefault(
            origin, PoliteFetcher(raw, allowed=lambda u, h=sp.hostname: urlsplit(u).hostname == h, delay=BACKLINK_DELAY_S, sleep=sleep))
        if origin not in robots:
            robots[origin] = sve_crawler.load_robots(f, origin)[0]
        res = {"checked_at": g._now()}
        if not robots[origin].can_fetch(g.ROBOTS_TOKEN, src):
            res.update(status="blocked", detail="The linking site's robots.txt does not allow checking this page")
        else:
            r = f.follow(src, max_bytes=3_000_000)
            res["http"] = r.status
            if r.error or not r.status:
                res.update(status="source_error", detail=r.error or "no response")
            elif r.status >= 400:
                res.update(status="source_error", detail=f"Linking page returned HTTP {r.status}")
            else:
                links = _links_to(r.body, r.url, b["target"])
                if not links:
                    res.update(status="lost", detail="The page no longer links to your site")
                else:
                    best = next((x for x in links if not x["rel"]), links[0])
                    res.update(status="live", anchor=best["anchor"], rel=best["rel"], href=best["href"],
                               page_noindex=best["page_noindex"], links_found=len(links))
        results[b["id"]] = res
    for f in fetchers.values():
        f.finish()
    msgs = []
    with g._ws(key) as ws:
        for b in _rank(ws)["backlinks"]:
            res = results.get(b["id"])
            if not res:
                continue
            old = b.get("last") or {}
            change = _backlink_change(b, old, res)
            if change:
                msgs.append(change)
                res["change"] = change
            b["last"] = res
            b["status"] = res["status"]
            b["history"] = ([{k: res.get(k) for k in ("checked_at", "status", "http", "anchor", "rel")}] + b.get("history", []))[:90]
        g._meter(ws, "backlink_checks", len(results))
    _fire(key, "backlink_change", msgs)
    counts = Counter(r["status"] for r in results.values())
    return {"checked": len(results), "by_status": dict(counts), "changes": msgs}


def _backlink_change(b: dict, old: dict, new: dict) -> str | None:
    src = b["source"]
    if not old:
        return f"Backlink from {src} is not live ({new['status']})" if new["status"] in ("lost", "source_error") else None
    if old.get("status") == "live" and new["status"] != "live":
        return f"Lost backlink: {src} ({new.get('detail') or new['status']})"
    if old.get("status") != "live" and new["status"] == "live":
        return f"Backlink recovered: {src}"
    if new["status"] == "live" and old.get("status") == "live":
        if "nofollow" in (new.get("rel") or []) and "nofollow" not in (old.get("rel") or []):
            return f"Backlink from {src} changed to nofollow"
        if b.get("anchor") and new.get("anchor") and old.get("anchor") != new.get("anchor") and new["anchor"] != b["anchor"]:
            return f"Anchor text changed on {src}: “{old.get('anchor')}” → “{new['anchor']}”"
    return None


@router.get("/api/rank/backlinks")
def backlinks_list(req: Request, project: str = ""):
    rows = [b for b in _rank(g._read(g._key(req)))["backlinks"] if not project or b.get("project") == project]
    return {"backlinks": rows, "by_status": dict(Counter(b.get("status", "unchecked") for b in rows))}


@router.post("/api/rank/backlinks")
def backlinks_add(req: Request, links: list[dict] | str = Body(...), project: str = Body("")):
    """links: [{source, target, anchor?}] or text lines 'source_url target_url [expected anchor]'."""
    if isinstance(links, str):
        links = [dict(zip(("source", "target", "anchor"), (line.split(None, 2) + ["", ""])[:3], strict=True))
                 for line in links.splitlines() if line.strip()]
    added = 0
    with g._ws(g._key(req)) as ws:
        r = _rank(ws)
        if project:
            _project(ws, project)
        have = {(b["source"], b["target"]) for b in r["backlinks"]}
        for li in links:
            src, tgt = str(li.get("source") or "").strip(), str(li.get("target") or "").strip()
            if not src.startswith(("http://", "https://")) or not _host(tgt):
                continue
            if (src, tgt) in have:
                continue
            r["backlinks"].append({"id": g._id("BL"), "project": project, "source": src[:2000], "target": tgt[:2000],
                                   "anchor": str(li.get("anchor") or "")[:200], "status": "unchecked", "added_at": g._now(), "history": []})
            have.add((src, tgt))
            added += 1
        if len(r["backlinks"]) > 5000:
            raise HTTPException(422, "Backlink monitoring holds up to 5,000 links per workspace")
    return {"added": added}


@router.delete("/api/rank/backlinks/{bid}")
def backlinks_delete(req: Request, bid: str):
    with g._ws(g._key(req)) as ws:
        r = _rank(ws)
        r["backlinks"] = [b for b in r["backlinks"] if b["id"] != bid]
    return {"ok": True}


@router.post("/api/rank/backlinks/check")
def backlinks_check(req: Request, ids: list[str] | None = Body(None, embed=True)):
    return check_backlinks(g._key(req), ids)


# ================================================================ index status monitoring


def _index_urls(ws: dict, domain: str) -> list[str]:
    site = ws["sites"].get(domain) or {}
    return [p["url"] for p in site.get("pages") or [] if p.get("status") == 200]


def check_index(key: str, urls: list[str] | None = None) -> dict:
    k = g._keys_for_ws(key)
    site_url = srv.need(k, "GSC_SITE")
    with g._ws(key) as ws:
        idx = _rank(ws)["index"]
        if urls:
            for u in urls:
                idx.setdefault(u, {"url": u, "added_at": g._now(), "history": []})
        todo = sorted(idx.values(), key=lambda r: r.get("checked_at") or "")[:INDEX_BATCH]
        todo = [r["url"] for r in todo]
    results, errors = {}, []
    for u in todo:
        try:
            j = srv.gpost(k, "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", {"inspectionUrl": u, "siteUrl": site_url})
            s = (j.get("inspectionResult") or {}).get("indexStatusResult") or {}
            results[u] = {"verdict": s.get("verdict"), "coverage": s.get("coverageState"), "indexing": s.get("indexingState"),
                          "robots": s.get("robotsTxtState"), "fetch": s.get("pageFetchState"), "last_crawl": s.get("lastCrawlTime"),
                          "google_canonical": s.get("googleCanonical"), "user_canonical": s.get("userCanonical")}
        except HTTPException as e:
            errors.append(f"{u}: {e.detail}")
            if e.status_code in (400, 429):
                break  # bad key or quota: stop instead of burning the rest of the batch
    msgs = []
    with g._ws(key) as ws:
        idx = _rank(ws)["index"]
        for u, res in results.items():
            rec = idx.setdefault(u, {"url": u, "history": []})
            if rec.get("verdict") == "PASS" and res["verdict"] != "PASS":
                msgs.append(f"Page dropped out of Google's index: {u} ({res['coverage']})")
            elif rec.get("verdict") and rec.get("verdict") != "PASS" and res["verdict"] == "PASS":
                msgs.append(f"Page is indexed again: {u}")
            if rec.get("coverage") != res["coverage"]:
                rec["history"] = ([{"at": g._now(), "coverage": res["coverage"], "verdict": res["verdict"]}] + rec["history"])[:30]
            rec.update(res, checked_at=g._now())
        g._meter(ws, "index_checks", len(results))
    _fire(key, "index_change", msgs)
    return {"checked": len(results), "errors": errors[:20], "changes": msgs}


@router.get("/api/rank/index")
def index_list(req: Request):
    rows = list(_rank(g._read(g._key(req)))["index"].values())
    return {"urls": sorted(rows, key=lambda r: (r.get("verdict") == "PASS", r["url"])),
            "by_coverage": dict(Counter(r.get("coverage") or "Not checked yet" for r in rows))}


@router.post("/api/rank/index")
def index_add(req: Request, urls: list[str] | str = Body([]), from_audit: str = Body("")):
    if isinstance(urls, str):
        urls = urls.splitlines()
    key = g._key(req)
    with g._ws(key) as ws:
        found = [u.strip() for u in urls if u.strip().startswith(("http://", "https://"))]
        if from_audit:
            found += _index_urls(ws, _host(from_audit))
        idx = _rank(ws)["index"]
        new = [u for u in dict.fromkeys(found) if u not in idx]
        for u in new:
            idx[u] = {"url": u, "added_at": g._now(), "history": []}
    return {"added": len(new)}


@router.post("/api/rank/index/check")
def index_check(req: Request):
    return check_index(g._key(req))


@router.delete("/api/rank/index")
def index_remove(req: Request, url: str):
    with g._ws(g._key(req)) as ws:
        _rank(ws)["index"].pop(url, None)
    return {"ok": True}


# ================================================================ custom reports, email, live links


def report_rows(p: dict, fields: list[str]) -> list[dict]:
    out = []
    for kw in p["keywords"].values():
        r = keyword_row(kw)
        r["tags"] = ", ".join(r["tags"])
        r["features"] = ", ".join(r["features"])
        r["competitors"] = "; ".join(f"{c} #{v}" if v else f"{c} -" for c, v in r["competitors"].items())
        r["snippet"] = "yes" if r["snippet"] else ""
        out.append({f: r.get(f) for f in fields})
    return sorted(out, key=lambda r: (r.get("position") is None, r.get("position") or 0))


def _fields(raw: str | list | None) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else raw or []
    chosen = [f.strip() for f in items if f.strip() in FIELDS]
    return chosen or list(DEFAULT_FIELDS)


def render_rank_pdf(p: dict, fields: list[str]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    b = p.get("branding") or {}
    accent = colors.HexColor(b.get("primary_color") or "#4338CA") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("primary_color") or "") \
        else colors.HexColor("#4338CA")
    st = getSampleStyleSheet()
    esc = html_lib.escape
    story = []
    if b.get("logo_base64"):
        try:
            img = Image(io.BytesIO(base64.b64decode(b["logo_base64"].split(",")[-1])))
            img._restrictSize(45 * mm, 18 * mm)
            img.hAlign = "LEFT"
            story.append(img)
        except (OSError, ValueError):
            pass
    s = _summary(p)
    vis = s["visibility"].get(p["domain"])
    story += [
        Paragraph(esc(f"{b.get('company') or p['name']} · Rank report"), st["Title"]),
        Paragraph(esc(f"{p['domain']} · Google {p['country']} · {p['device']} · {datetime.now(UTC).date()}"), st["Normal"]),
        Spacer(1, 6),
        Paragraph(esc(f"{s['keywords']} keywords · average position {s['avg_position'] or '-'} · visibility "
                      f"{vis if vis is not None else '-'} · {s['improved']} improved · {s['declined']} declined"), st["Normal"]),
        Spacer(1, 8),
    ]
    rows = report_rows(p, fields)
    cell = st["BodyText"].clone("c", fontSize=7.5, leading=9)
    data = [[f.title() for f in fields]] + [[Paragraph(esc("" if r[f] is None else str(r[f])), cell) for f in fields] for r in rows]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), accent), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, 0), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D9DCE8")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 8), Paragraph(esc(b.get("footer") or "Positions are Google organic results from DataForSEO. "
                                                                   "Visibility = CTR at the position ÷ CTR at #1."), st["Italic"])]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                      title=f"{p['name']} rank report").build(story)
    return buf.getvalue()


def build_rank_report(p: dict, fmt: str, fields: list[str]) -> tuple[bytes, str, str]:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    if fmt == "csv":
        return g._csv(report_rows(p, fields), fields).encode(), "text/csv", f"{p['domain']}-ranks-{stamp}.csv"
    return render_rank_pdf(p, fields), "application/pdf", f"{p['domain']}-ranks-{stamp}.pdf"


@router.get("/api/rank/projects/{pid}/report")
def rank_report(req: Request, pid: str, format: str = "pdf", fields: str = ""):
    if format not in ("pdf", "csv"):
        raise HTTPException(422, "format must be pdf or csv")
    data, media, name = build_rank_report(_project(g._read(g._key(req)), pid), format, _fields(fields))
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def send_email(k: dict, to: list[str], subject: str, html: str, attachment: tuple[bytes, str, str] | None) -> dict:
    """SMTP when SMTP_HOST is configured; otherwise the message is only recorded (nothing leaves the machine)."""
    if not k.get("SMTP_HOST"):
        return {"state": "queued_local", "detail": "Add SMTP_HOST, SMTP_USER, SMTP_PASSWORD and SMTP_FROM in API keys to send email."}
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = k.get("SMTP_FROM") or k.get("SMTP_USER"), ", ".join(to), subject
    msg.set_content(re.sub(r"<[^>]+>", " ", html))
    msg.add_alternative(html, subtype="html")
    if attachment:
        data, media, name = attachment
        main, sub = media.split("/")
        msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
    try:
        port = int(k.get("SMTP_PORT") or 587)
        cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with cls(k["SMTP_HOST"], port, timeout=20) as s:
            if port != 465:
                s.starttls()
            if k.get("SMTP_USER"):
                s.login(k["SMTP_USER"], k.get("SMTP_PASSWORD") or "")
            s.send_message(msg)
        return {"state": "sent", "to": to}
    except (OSError, smtplib.SMTPException) as e:
        return {"state": "failed", "detail": str(e)[:200]}


def email_report(key: str, pid: str, to: list[str] | None = None, fmt: str = "pdf", fields: list[str] | None = None) -> dict:
    ws = g._read(key)
    p = _project(ws, pid)
    to = [t.strip() for t in (to or p.get("report_recipients") or []) if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", t.strip())]
    if not to:
        raise HTTPException(422, "Add at least one recipient email address")
    b, s = p.get("branding") or {}, _summary(p)
    company = html_lib.escape(b.get("company") or p["name"])
    color = b.get("primary_color") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("primary_color") or "") else "#4338CA"
    logo = f'<img src="data:image/png;base64,{b["logo_base64"].split(",")[-1]}" alt="" style="max-height:48px"><br>' \
        if b.get("logo_base64") else ""
    vis = s["visibility"].get(p["domain"])
    body = (f'<div style="font-family:Arial,sans-serif;color:#16182b">{logo}<h2 style="color:{color}">{company} · '
            f'{html_lib.escape(p["domain"])} rankings</h2><p>{html_lib.escape(b.get("email_intro") or "Here is your latest rank report.")}</p>'
            f'<p><b>{s["keywords"]}</b> keywords · average position <b>{s["avg_position"] or "-"}</b> · visibility '
            f'<b>{vis if vis is not None else "-"}</b> · <b>{s["improved"]}</b> improved · <b>{s["declined"]}</b> declined</p>'
            f'<p style="color:#888;font-size:12px">{html_lib.escape(b.get("footer") or "")}</p></div>')
    att = build_rank_report(p, fmt, fields or _fields(p.get("report_fields")))
    res = send_email(g._keys_for_ws(key), to, f"{b.get('company') or p['name']}: rank report for {p['domain']}", body, att)
    with g._ws(key) as w:
        _project(w, pid).setdefault("emails", []).insert(0, {"at": g._now(), "to": to, "format": fmt, **res})
    return res


@router.post("/api/rank/projects/{pid}/email")
def rank_email(req: Request, pid: str, to: list[str] = Body([]), format: str = Body("pdf"), fields: list[str] = Body([]),
               save: bool = Body(True)):
    key = g._key(req)
    if save:
        with g._ws(key) as ws:
            p = _project(ws, pid)
            if to:
                p["report_recipients"] = to[:20]
            if fields:
                p["report_fields"] = _fields(fields)
    return email_report(key, pid, to or None, "csv" if format == "csv" else "pdf", _fields(fields) if fields else None)


@router.post("/api/rank/projects/{pid}/live")
def live_create(req: Request, pid: str):
    with g._ws(g._key(req)) as ws:
        r = _rank(ws)
        _project(ws, pid)
        token = secrets.token_urlsafe(18)
        r["live"][token] = {"project": pid, "created_at": g._now(), "views": 0}
    return {"token": token, "url": f"/live/{token}"}


@router.get("/api/rank/projects/{pid}/live")
def live_list(req: Request, pid: str):
    r = _rank(g._read(g._key(req)))
    return {"links": [{"token": t, "url": f"/live/{t}", **v} for t, v in r["live"].items() if v["project"] == pid]}


@router.delete("/api/rank/live/{token}")
def live_delete(req: Request, token: str):
    with g._ws(g._key(req)) as ws:
        _rank(ws)["live"].pop(token, None)
    return {"ok": True}


def _find_live(token: str) -> tuple[str, dict] | None:
    with g._LOCK:
        for key, ws in g._load()["workspaces"].items():
            rec = (ws.get("rank") or {}).get("live", {}).get(token)
            if rec:
                return key, rec
    return None


@router.get("/live/{token}", response_class=HTMLResponse)
def live_view(token: str):
    found = _find_live(token)
    if not found:
        raise HTTPException(404, "This live report link was removed or never existed")
    key, rec = found
    with g._ws(key) as ws:
        p = _rank(ws)["projects"].get(rec["project"])
        if not p:
            raise HTTPException(404, "This live report's project was deleted")
        _rank(ws)["live"][token]["views"] = rec.get("views", 0) + 1
        p = {**p}
    b, s = p.get("branding") or {}, _summary(p)
    color = b.get("primary_color") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("primary_color") or "") else "#4338CA"
    e = html_lib.escape
    rows = report_rows(p, ["keyword", "position", "change", "best", "url", "volume", "score"])
    tr = "".join(
        f"<tr><td>{e(r['keyword'])}</td><td class=n>{r['position'] or '–'}</td>"
        f"<td class='n {'up' if (r['change'] or 0) > 0 else 'dn' if (r['change'] or 0) < 0 else ''}'>"
        f"{('+' if (r['change'] or 0) > 0 else '') + str(r['change']) if r['change'] else ''}</td><td class=n>{r['best'] or '–'}</td>"
        f"<td class=u>{e(r['url'] or '')}</td><td class=n>{r['volume'] if r['volume'] is not None else ''}</td><td class=n>{r['score']}</td></tr>"
        for r in rows)
    vis = "".join(f"<span><b>{v}</b>{e(d)}</span>" for d, v in s["visibility"].items())
    dist = "".join(f"<span><b>{v}</b>{e(k.replace('_', ' '))}</span>" for k, v in s["distribution"].items())
    logo = f'<img src="data:image/png;base64,{e(b["logo_base64"].split(",")[-1])}" alt="">' if b.get("logo_base64") else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{e(p['name'])} · live rankings</title><style>
body{{margin:0;font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:#F6F7FB;color:#16182B}}
main{{max-width:1100px;margin:0 auto;padding:32px 20px}}header{{display:flex;align-items:center;gap:14px;margin-bottom:18px}}
header img{{max-height:44px}}h1{{font:500 28px/1.2 Georgia,serif;margin:0}}.m{{color:#6b7085;font-size:13px}}
.k{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}}.k span{{background:#fff;border:1px solid #E5E7F0;border-radius:10px;padding:10px 14px;font-size:12px;color:#6b7085}}
.k b{{display:block;font-size:20px;color:#16182B}}table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #E5E7F0;border-radius:12px;overflow:hidden}}
th{{text-align:left;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#9296AB;padding:10px;border-bottom:1px solid #E5E7F0}}
td{{padding:9px 10px;border-bottom:1px solid #F0F1F6}}.n{{text-align:right;font-variant-numeric:tabular-nums}}.u{{color:#6b7085;word-break:break-all;font-size:12px}}
.up{{color:#15803D}}.dn{{color:#BE123C}}h2{{font-size:15px;margin:22px 0 8px;color:{color}}}footer{{margin-top:20px;font-size:12px;color:#9296AB}}
</style></head><body><main><header>{logo}<div><h1>{e(b.get('company') or p['name'])}</h1>
<div class=m>{e(p['domain'])} · Google {e(p['country'])} · {e(p['device'])} · updated {e(str((p.get('refresh') or {}).get('finished_at') or 'not yet'))}</div></div></header>
<h2>Visibility</h2><div class=k>{vis or '<span>No checks yet</span>'}</div><h2>Positions</h2><div class=k>{dist}</div>
<h2>Keywords</h2><table><thead><tr><th>Keyword</th><th class=n>Position</th><th class=n>Change</th><th class=n>Best</th><th>URL</th>
<th class=n>Volume</th><th class=n>Visibility</th></tr></thead><tbody>{tr}</tbody></table>
<footer>{e(b.get('footer') or 'This page always shows the latest check.')}</footer></main></body></html>"""


# ================================================================ bug reports


@router.post("/api/feedback")
def feedback(req: Request, message: str = Body(...), kind: str = Body("bug"), page: str = Body("")):
    if not message.strip():
        raise HTTPException(422, "Describe what went wrong")
    rec = {"id": g._id("FB"), "kind": kind if kind in ("bug", "idea", "question") else "bug", "message": message.strip()[:4000],
           "page": page[:300], "at": g._now(), "status": "open"}
    with g._ws(g._key(req)) as ws:
        _rank(ws)["feedback"].insert(0, rec)
    return rec


@router.get("/api/feedback")
def feedback_list(req: Request):
    return {"items": _rank(g._read(g._key(req)))["feedback"][:200]}


# ================================================================ scheduler hooks (used by growth_routes)


def run_scheduled(key: str, kind: str, target: str) -> str:
    if kind == "rank":
        r = refresh_project(key, target)
        return f"{r['state']}: {r['checked']}/{r['total']} keywords"
    if kind == "backlinks":
        r = check_backlinks(key)
        return f"{r['checked']} backlinks, {len(r['changes'])} changes"
    if kind == "index":
        r = check_index(key)
        return f"{r['checked']} URLs, {len(r['changes'])} changes"
    if kind == "rank_email":
        return email_report(key, target)["state"]
    raise ValueError(kind)
