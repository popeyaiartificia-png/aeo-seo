"""Free pre-purchase website health check at /audit: public, rule-based, no LLM.

The public crawl and PageSpeed can be supplemented with authorized provider data.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import aeo_routes
import free_audit_google as google
import free_audit_report as rpt
import free_audit_sources as providers
import growth_routes as g
import httpx
from fastapi import APIRouter, Body, HTTPException, Request, Response
from fastapi.responses import FileResponse

router = APIRouter()
router.include_router(google.router)
HERE = Path(__file__).parent
KEY = g.sve_routes.FREE_AUDIT_WORKSPACE
MAX_PAGES, MAX_DEPTH = 25, 4
PER_IP_PER_HOUR = 5
KEY_CHECKS_PER_HOUR = 20  # failed key checks don't use up an audit, but are capped so the endpoint can't test stolen keys
CRAWL_WAIT_S = 900  # URL Inspection waits for the crawl's page list at most this long
_hits: dict[str, list[float]] = {}  # ponytail: in-memory per-process limiter; move to Redis when there is more than one server
_hits_lock = threading.Lock()
_EXTRAS: set[str] = set()  # runs whose Google / PageSpeed collection is in flight in this process


def _spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name="free-audit-extras").start()


def _allow(ip: str, bucket: str = "audit", limit: int = PER_IP_PER_HOUR) -> None:
    now, k = time.time(), f"{bucket}:{ip}"
    with _hits_lock:
        recent = [t for t in _hits.get(k, []) if now - t < 3600]
        if len(recent) >= limit:
            raise HTTPException(429, "You've run the free check several times this hour. Please try again later."
                                if bucket == "audit" else "Too many API keys checked this hour. Please try again later.")
        _hits[k] = recent + [now]


def _find(ws: dict, run_id: str) -> dict | None:
    return next((s for s in ws["sites"].values() if run_id in s["runs"]), None)


def _site(run_id: str) -> dict:
    site = _find(g._read(KEY), run_id)
    if not site:
        raise HTTPException(404, "Report not found. It may have expired; run a new check.")
    return site


def _patch(run_id: str, fn) -> None:
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        if site:
            fn(site["runs"][run_id])


def _source(run_id: str, name: str, status: str) -> None:
    _patch(run_id, lambda r: r.setdefault("sources", {}).__setitem__(name, status))


def _speed(url: str) -> dict:
    try:
        return rpt.speed_summary(aeo_routes.psi(SimpleNamespace(headers={}), url, "mobile"))  # server-level PSI_KEY
    except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        g.log.warning("free audit PageSpeed failed (%s)", type(e).__name__)
        return {"status": "error"}


def _wait_crawl(run_id: str) -> list[str]:
    deadline = time.time() + CRAWL_WAIT_S
    while time.time() < deadline and run_id in g._LIVE:
        time.sleep(1)
    site = _find(g._read(KEY), run_id) or {}
    return site.get("runs", {}).get(run_id, {}).get("report_pages", [])


def collect_extras(run_id: str, start_url: str, domain: str, token: str | None, owner: str | None, custom_speed: bool,
                   gsc_property: str = "", ga4_property: str = "") -> None:
    """PageSpeed for everyone; Search Console + GA4 when signed in. Runs beside the crawl, then inspects crawled pages."""
    try:
        if not custom_speed:
            speed = _speed(start_url)
            _patch(run_id, lambda r: (r.__setitem__("speed", speed), r.setdefault("sources", {}).__setitem__("speed", speed["status"])))
        if not token:
            return
        with google._client(token) as c:
            try:
                gsc = google.gsc_fetch(c, domain, gsc_property)
            except httpx.HTTPError as e:
                g.log.warning("free audit Search Console failed: %s", e)
                gsc = {"status": "error"}
            _source(run_id, "search_console", gsc["status"])
            try:
                ga = google.ga_fetch(c, domain, ga4_property)
            except httpx.HTTPError as e:
                g.log.warning("free audit Analytics failed: %s", e)
                ga = {"status": "error"}
            _source(run_id, "analytics", ga["status"])
            inspections: list[dict] = []
            if gsc["status"] == "ok":
                _source(run_id, "inspection", "waiting")
                crawled = _wait_crawl(run_id)
                shown = [p["keys"][0] for p in sorted(gsc["pages"], key=lambda p: -p["impressions"])]
                seen = {rpt.path_of(u) for u in shown}
                # homepage, then crawled pages Google never shows (where indexing problems hide), then the most-shown pages
                targets = list(dict.fromkeys([start_url, *(u for u in crawled if rpt.path_of(u) not in seen), *shown]))
                inspections = google.gsc_inspect(c, gsc["property"], targets)
                _source(run_id, "inspection", "ok" if inspections else "error")
        gsum = ({**rpt.gsc_summary(gsc["totals"], gsc["pages"], gsc["queries"], gsc["sitemaps"], inspections, start_url),
                 "property": gsc["property"], "range": gsc["range"]} if gsc["status"] == "ok" else {"status": gsc["status"]})
        gasum = ({**rpt.ga_summary(ga["channels"], ga["landing"]), "property": ga["property"], "range": ga["range"]}
                 if ga["status"] == "ok" else {"status": ga["status"]})
        _patch(run_id, lambda r: r.__setitem__("google", {"owner": owner, "at": time.time(), "search_console": gsum, "analytics": gasum}))
    except Exception:
        g.log.exception("free audit extras %s failed", run_id)
    finally:
        _patch(run_id, lambda r: r.__setitem__("extras_done", True))
        _EXTRAS.discard(run_id)


def _mine(req: Request, data: dict | None) -> dict | None:
    owner = google.owner_of(google.browser_id(req))
    if not data or not owner or not secrets.compare_digest(data["owner"] or "", owner):
        return None
    if time.time() - data["at"] > google.KEEP_DAYS * 86400:
        return None
    return data


def _authorized_data(credentials: dict, url: str) -> dict:
    data = {}
    for name, key in credentials.items():
        try:
            if name == "pagespeed":
                data["speed"] = rpt.speed_summary(aeo_routes.fetch_psi(url, "mobile", key))
            else:
                data[name] = providers.FETCH[name](key, url if name == "bing" else g._domain(url))
                if name == "bing" and data[name]["status"] == "no_property":
                    raise providers.BadKey("This Bing key has no verified property covering the website address.")
        except providers.BadKey as exc:
            raise HTTPException(422, {"field": name, "message": str(exc)}) from None
        except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            label = providers.SOURCE_NAMES[name]
            message = f"Could not read {label} data. Check the key, API access and quota, or clear the field to continue."
            raise HTTPException(422, {"field": name, "message": message}) from None
    return data


def _signature(report: dict) -> str:
    configured = os.getenv("FREE_AUDIT_SIGNING_KEY") or g.srv.env_keys().get("FREE_AUDIT_SIGNING_KEY")
    if configured:
        key = configured.encode()
    else:
        key = g.db.fget_or_create(g.STATE_FILE.with_name("free_audit_signing.key"), lambda: secrets.token_bytes(32))
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hmac.digest(key, payload, "sha256").hex()


# ---------------- routes ----------------
@router.get("/audit")
def page():
    return FileResponse(HERE / "free_audit.html")


@router.get("/welcome")
def landing():
    return FileResponse(HERE / "landing.html")


@router.get("/api/free-audit-plans")
def plans():
    return {k: {"price_usd": p["price_usd"], "audits": p["audits"], "audit_pages": p["audit_pages"]} for k, p in g.PLANS.items()}


@router.post("/api/free-audit")
def start(req: Request, response: Response, url: str = Body(...), credentials: object = Body(None), use_google: bool = Body(True),
          gsc_property: str = Body(""), ga4_property: str = Body("")):
    normalized = g.normalize_url(url if "//" in url else f"https://{url.strip()}")
    if not normalized or not url.strip() or len(url) > 300:
        raise HTTPException(422, "Enter your website address, like example.com")
    if credentials is None:
        credentials = {}
    if (not isinstance(credentials, dict) or credentials.keys() - providers.SOURCE_NAMES.keys()
            or any(not isinstance(value, str) or len(value) > 1024 for value in credentials.values())):
        raise HTTPException(422, "Enter a valid API key for each selected source.")
    credentials = {name: value.strip() for name, value in credentials.items() if value.strip()}
    if "ahrefs" in credentials and "semrush" in credentials:
        raise HTTPException(422, {"field": "semrush", "message": "Use either Ahrefs or Semrush, not both."})
    gsc_property, ga4_property = gsc_property.strip(), ga4_property.strip().removeprefix("properties/")
    if len(gsc_property) > 300:
        raise HTTPException(422, {"field": "gsc_property", "message": "That Search Console property is too long."})
    if ga4_property and not ga4_property.isdigit():
        raise HTTPException(422, {"field": "ga4_property", "message": "A GA4 property ID is digits only, like 412345678."})
    ip = req.client.host if req.client else "?"
    if credentials:
        _allow(ip, "keys", KEY_CHECKS_PER_HOUR)
    data = _authorized_data(credentials, normalized)  # verified first, so a mistyped key doesn't use up an audit
    _allow(ip)
    s = google.session(req) if use_google else None
    bid = google.browser_id(req)
    if data and not bid:
        bid = secrets.token_urlsafe(32)
        google.set_browser_cookie(req, response, bid)
    owner = google.owner_of(bid)
    run = g.start_audit(KEY, normalized, max_pages=MAX_PAGES, max_depth=MAX_DEPTH, retain_report=True)
    rid = run["id"]
    start_url = _site(rid)["runs"][rid]["start_url"]
    signed = "pending" if s else "skipped"
    def configure(r):
        r["free_audit_scoring"] = rpt.SCORING_VERSION
        r["sources"] = dict(speed="skipped" if "speed" in data else "pending", search_console=signed, analytics=signed)
        r["google_owner"] = owner if s else None
        if data:
            r["authorized_sources"] = {"owner": owner, "at": time.time(), "data": data}

    _patch(rid, configure)
    _EXTRAS.add(rid)
    _spawn(collect_extras, rid, start_url, run["domain"], s["token"] if s else None, owner, "speed" in data,
           gsc_property, ga4_property)
    return run


@router.get("/api/free-audit/{run_id}")
def report(req: Request, response: Response, run_id: str):
    response.headers["Cache-Control"] = "private, no-store"
    site = _site(run_id)
    run = g._run_view(site["runs"][run_id])
    sources = {"crawl": run["state"], **run.get("sources", {})}
    mine = _mine(req, run.get("google"))
    owns_pending = run["state"] == "running" or run_id in _EXTRAS
    if not mine and not (owns_pending and run.get("google_owner") and run["google_owner"] == google.owner_of(google.browser_id(req))):
        sources.update(search_console="skipped", analytics="skipped")
        sources.pop("inspection", None)
    authorized = _mine(req, run.get("authorized_sources"))
    data = authorized["data"] if authorized else {}
    sources.update({name: value["status"] for name, value in data.items()})
    if run["state"] == "running" or (not run.get("extras_done") and run_id in _EXTRAS):
        return {"state": "running", "domain": run["domain"], "pages": (run.get("progress") or {}).get("pages", run.get("pages", 0)),
                "limit": MAX_PAGES, "sources": sources}
    if run["state"] in ("interrupted", "failed"):
        return {"state": run["state"], "domain": run["domain"], "error": run.get("error"), "sources": sources}
    found = run.get("report_findings")
    if found is None:  # Compatibility with runs created before per-run findings were saved.
        found = [f for f in site["findings"].values() if f.get("last_seen_run") == run_id]
    out = rpt.build_report(run, found, mine, data.get("speed", run.get("speed")), sources, MAX_PAGES, data=data)
    fetched = authorized["at"] if authorized else None
    out.update(report_id=run_id, rules_version=run.get("rules_version"), state=run["state"], private=bool(mine or authorized),
               provenance=rpt.provenance(run, mine, data, data.get("speed", run.get("speed")), sources,
                                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fetched)) if fetched else None))
    if run.get("retain_report") and run.get("extras_done"):
        out["signature"] = _signature(out)
        out["signature_alg"] = "HMAC-SHA256"
    out.update(signed_in=bool(google.session(req)), google_available=google.available(), has_google_data=bool(mine))
    return out


@router.post("/api/free-audit/{run_id}/verify")
def verify(req: Request, response: Response, run_id: str, signature: str = Body(...), report_data: dict = Body(...)):
    current = report(req, response, run_id)
    expected = current.pop("signature", None)
    current.pop("signature_alg", None)
    for field in ("signed_in", "google_available", "has_google_data", "speed_key_needed"):
        current.pop(field, None)
    return {"verified": bool(expected and len(signature) == 64 and signature.isascii()
                             and hmac.compare_digest(expected, signature) and current == report_data)}


@router.delete("/api/free-audit/{run_id}/sources")
def forget_sources(req: Request, run_id: str):
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        run = site["runs"][run_id] if site else {}
        if not _mine(req, run.get("authorized_sources")):
            raise HTTPException(404, "No API-key data for this report in this browser.")
        del run["authorized_sources"]
    return {"ok": True}


@router.delete("/api/free-audit/{run_id}/google")
def forget(req: Request, run_id: str):
    with g._ws(KEY) as ws:
        site = _find(ws, run_id)
        run = site["runs"][run_id] if site else None
        gd, owner = (run or {}).get("google"), google.owner_of(google.browser_id(req))
        if not gd or not owner or not secrets.compare_digest(gd["owner"] or "", owner):
            raise HTTPException(404, "No Google data for this report in this browser.")
        run.pop("google")
    return {"ok": True}
