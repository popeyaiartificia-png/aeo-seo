"""Google sign-in for the free audit, and the Search Console / GA4 fetchers it unlocks.

The visitor signs in first (OAuth, read-only Search Console + Analytics). Google itself proves they have access to a
property, so one visitor can never see another site's data (the app's service account could: it reads every property
any customer shared with it). The access token lives only in this process's memory for the session (Google expires it
within an hour) and is revoked at sign-out; it is never written to disk.

Setup (.env): GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, PUBLIC_URL (e.g. https://app.example.com). Register
{PUBLIC_URL}/api/free-audit/google/callback as an authorised redirect URI, and enable the Search Console API,
Google Analytics Data API and Google Analytics Admin API in the same Google Cloud project.
"""
from __future__ import annotations

import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from hashlib import sha256
from urllib.parse import quote, urlencode, urlsplit

import growth_routes as g
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

router = APIRouter()
SCOPES = "openid email https://www.googleapis.com/auth/webmasters.readonly https://www.googleapis.com/auth/analytics.readonly"
COOKIE = "fa_id"  # random browser id: keys the in-memory session and owns the Google data stored on reports
KEEP_DAYS = 30  # stored Google findings are shown to their owner for this long
INSPECT_MAX = 10  # URL Inspection quota is 2,000/day per property; 10 key pages is enough for a free check
TRANSPORT: httpx.BaseTransport | None = None  # tests swap in a MockTransport
# ponytail: sessions and OAuth state are in memory, so sign-in and audits must hit the same process; move to Redis when scaling out
_sessions: dict[str, dict] = {}  # browser id -> {"token", "email", "exp"}
_pending: dict[str, tuple[float, str, str]] = {}  # nonce -> expiry, browser ID, page to return to
RETURN_PAGES = ("/audit", "/audit?tier=paid", "/welcome")  # sign-in only ever returns to these, so it can't be an open redirect
_lock = threading.Lock()


def _cfg(req: Request) -> dict:
    k = g.srv.env_keys()
    if not (k.get("GOOGLE_CLIENT_ID") and k.get("GOOGLE_CLIENT_SECRET")):
        raise HTTPException(503, "Google sign-in isn't set up on this server yet.")
    base = (k.get("PUBLIC_URL") or str(req.base_url)).rstrip("/")
    return {"id": k["GOOGLE_CLIENT_ID"], "secret": k["GOOGLE_CLIENT_SECRET"], "redirect": base + "/api/free-audit/google/callback"}


def available() -> bool:
    k = g.srv.env_keys()
    return bool(k.get("GOOGLE_CLIENT_ID") and k.get("GOOGLE_CLIENT_SECRET"))


def _client(token: str | None = None) -> httpx.Client:
    return httpx.Client(timeout=30, transport=TRANSPORT, headers={"Authorization": f"Bearer {token}"} if token else {})


def _revoke(token: str) -> None:
    with _client() as c:
        try:
            c.post("https://oauth2.googleapis.com/revoke", data={"token": token})
        except httpx.HTTPError:
            pass


def browser_id(req: Request) -> str | None:
    return req.cookies.get(COOKIE)


def set_browser_cookie(req: Request, response, bid: str) -> None:
    response.set_cookie(COOKIE, bid, max_age=KEEP_DAYS * 86400, httponly=True, samesite="lax",
                        secure=req.url.scheme == "https", path="/")


def owner_of(bid: str | None) -> str | None:
    return sha256(bid.encode()).hexdigest() if bid else None


def session(req: Request) -> dict | None:
    s = _sessions.get(browser_id(req) or "")
    return s if s and s["exp"] > time.time() else None


def host_of(u: str) -> str:
    return (urlsplit(u if "//" in u else "https://" + u).hostname or "").lower().removeprefix("www.")


def _window() -> tuple[str, str]:
    end = date.today() - timedelta(days=3)  # Search Console data lags 2-3 days
    return str(end - timedelta(days=27)), str(end)


# ---------------- Search Console ----------------
def gsc_sites(c: httpx.Client) -> list[dict]:
    r = c.get("https://www.googleapis.com/webmasters/v3/sites")
    if r.status_code == 403:
        return []
    r.raise_for_status()
    return [e for e in r.json().get("siteEntry", []) if e.get("permissionLevel") != "siteUnverifiedUser"]


def pick_gsc_property(entries: list[dict], domain: str) -> str | None:
    ok = [e["siteUrl"] for e in entries if e.get("permissionLevel") != "siteUnverifiedUser"]
    if f"sc-domain:{domain}" in ok:
        return f"sc-domain:{domain}"
    return next((s for s in ok if s.startswith("http") and host_of(s) == domain), None)


def gsc_fetch(c: httpx.Client, domain: str, prop: str = "") -> dict:
    """Property, 28-day totals, pages, queries and sitemaps. Status: ok | no_property | no_access.
    `prop` (typed by the visitor) is used only if their own Google account can read it."""
    r = c.get("https://www.googleapis.com/webmasters/v3/sites")
    if r.status_code == 403:
        return {"status": "no_access"}
    r.raise_for_status()
    entries = r.json().get("siteEntry", [])
    readable = {e["siteUrl"] for e in entries if e.get("permissionLevel") != "siteUnverifiedUser"}
    site = (prop if prop in readable else None) if prop else pick_gsc_property(entries, domain)
    if not site:
        return {"status": "no_property"}
    base = f"https://www.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}"
    start, end = _window()

    def q(dims, limit):
        resp = c.post(base + "/searchAnalytics/query", json={"startDate": start, "endDate": end, "dimensions": dims, "rowLimit": limit})
        resp.raise_for_status()
        return resp.json().get("rows", [])

    sm = c.get(base + "/sitemaps")
    return {
        "status": "ok", "property": site, "range": [start, end],
        "totals": (q([], 1) or [{}])[0], "pages": q(["page"], 1000), "queries": q(["query"], 1000),
        "sitemaps": [{"path": s["path"], "errors": int(s.get("errors", 0)), "warnings": int(s.get("warnings", 0)),
                      "last_read": s.get("lastDownloaded")} for s in (sm.json().get("sitemap", []) if sm.status_code == 200 else [])],
    }


def gsc_inspect(c: httpx.Client, site: str, urls: list[str]) -> list[dict]:
    """Google's own verdict per URL (URL Inspection API)."""
    def one(u):
        resp = c.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", json={"inspectionUrl": u, "siteUrl": site})
        if resp.status_code != 200:
            return None
        s = resp.json().get("inspectionResult", {}).get("indexStatusResult", {})
        return {"url": u, "verdict": s.get("verdict", "VERDICT_UNSPECIFIED"), "coverage": s.get("coverageState", ""),
                "last_crawled": s.get("lastCrawlTime"), "google_canonical": s.get("googleCanonical"), "user_canonical": s.get("userCanonical")}

    with ThreadPoolExecutor(4) as pool:
        return [i for i in pool.map(one, urls[:INSPECT_MAX]) if i]


# ---------------- Google Analytics 4 ----------------
def ga_property(c: httpx.Client, domain: str, prop_id: str = "") -> str | None:
    """The account's GA4 property whose web stream is `domain` (or `prop_id` if readable). "no_access" when GA is refused."""
    r = c.get("https://analyticsadmin.googleapis.com/v1beta/accountSummaries", params={"pageSize": 200})
    if r.status_code == 403:
        return "no_access"
    r.raise_for_status()
    props = [p["property"] for a in r.json().get("accountSummaries", []) for p in a.get("propertySummaries", [])]
    if prop_id:
        return f"properties/{prop_id}" if f"properties/{prop_id}" in props else None

    def matches(prop):
        resp = c.get(f"https://analyticsadmin.googleapis.com/v1beta/{prop}/dataStreams")
        uris = [s.get("webStreamData", {}).get("defaultUri", "") for s in resp.json().get("dataStreams", [])] if resp.status_code == 200 else []
        return prop if any(host_of(u) == domain for u in uris if u) else None

    with ThreadPoolExecutor(5) as pool:
        return next((p for p in pool.map(matches, props[:25]) if p), None)


def ga_fetch(c: httpx.Client, domain: str, prop_id: str = "") -> dict:
    """Matching GA4 property (by web stream domain, or `prop_id` if the visitor's account can read it),
    sessions by channel, organic landing pages. Status: ok | no_property | no_access."""
    prop = ga_property(c, domain, prop_id)
    if prop == "no_access":
        return {"status": "no_access"}
    if not prop:
        return {"status": "no_property"}
    start, end = _window()

    def report(body):
        resp = c.post(f"https://analyticsdata.googleapis.com/v1beta/{prop}:runReport",
                      json={"dateRanges": [{"startDate": start, "endDate": end}], **body})
        resp.raise_for_status()
        return resp.json().get("rows", [])

    channels = {r["dimensionValues"][0]["value"]: float(r["metricValues"][0]["value"])
                for r in report({"dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}]})}
    rows = report({"dimensions": [{"name": "landingPage"}], "metrics": [{"name": "sessions"}, {"name": "engagementRate"}],
                   "dimensionFilter": {"filter": {"fieldName": "sessionDefaultChannelGroup", "stringFilter": {"value": "Organic Search"}}},
                   "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}], "limit": 200})
    landing = [{"page": r["dimensionValues"][0]["value"], "sessions": round(float(r["metricValues"][0]["value"])),
                "engagement_rate": round(100 * float(r["metricValues"][1]["value"]), 1)} for r in rows]
    return {"status": "ok", "property": prop, "range": [start, end], "channels": channels, "landing": landing}


# ---------------- sign-in routes ----------------
@router.get("/api/free-audit/google/signin")
def signin(req: Request, next: str = "/audit"):
    cfg = _cfg(req)
    back = next if next in RETURN_PAGES else "/audit"
    nonce = secrets.token_urlsafe(24)
    bid = browser_id(req) or secrets.token_urlsafe(32)
    with _lock:
        now = time.time()
        for k in [k for k, (exp, *_) in _pending.items() if exp < now]:
            _pending.pop(k)
        _pending[nonce] = (now + 600, bid, back)
    q = {"client_id": cfg["id"], "redirect_uri": cfg["redirect"], "response_type": "code", "scope": SCOPES, "state": nonce,
         "access_type": "online", "include_granted_scopes": "true", "prompt": "select_account consent"}
    resp = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q))
    set_browser_cookie(req, resp, bid)
    return resp


@router.get("/api/free-audit/google/callback")
def callback(req: Request, state: str = "", code: str = "", error: str = ""):
    with _lock:
        exp, bid, back = _pending.get(state, (0, None, "/audit"))
        if exp < time.time() or not bid or bid != browser_id(req):
            return RedirectResponse(f"{back}#google=expired")
        _pending.pop(state)
    if error or not code:
        return RedirectResponse(f"{back}#google=cancelled")
    cfg = _cfg(req)
    with _client() as c:
        t = c.post("https://oauth2.googleapis.com/token", data={"code": code, "client_id": cfg["id"], "client_secret": cfg["secret"],
                                                                 "redirect_uri": cfg["redirect"], "grant_type": "authorization_code"})
    if t.status_code != 200:
        g.log.warning("free audit Google token exchange failed: HTTP %s", t.status_code)
        return RedirectResponse(f"{back}#google=error")
    tok = t.json()
    if not tok.get("access_token"):
        return RedirectResponse(f"{back}#google=error")
    with _client(tok["access_token"]) as c:
        u = c.get("https://openidconnect.googleapis.com/v1/userinfo")
    info = u.json() if u.status_code == 200 else {}
    with _lock:
        old = _sessions.get(bid)
        # only an address Google has verified: paid access and report emails go by it
        _sessions[bid] = {"token": tok["access_token"], "email": info.get("email", "") if info.get("email_verified") is True else "",
                          "exp": time.time() + int(tok.get("expires_in", 3600)) - 60}
    if old:
        _revoke(old["token"])
    return RedirectResponse(f"{back}#signedin")


def demo() -> bool:
    # ponytail: AUDIT_DEMO=1 lets anyone run the free and full audits without signing in or paying. For demos only:
    # every visitor then gets the full audit's LLM calls (still rate-limited per IP), so never set it on a public server
    return g.srv.env_keys().get("AUDIT_DEMO") == "1"


def paid_allowed(email: str | None) -> bool:
    # ponytail: an allow-list stands in for payment; replace with checkout + a webhook that marks the email as paid
    allowed = {e.strip().lower() for e in g.srv.env_keys().get("PAID_AUDIT_EMAILS", "").split(",") if e.strip()}
    return bool(email) and email.lower() in allowed


@router.get("/api/free-audit/session")
def session_info(req: Request):
    s = session(req)
    if not s:
        return {"signed_in": False, "google_available": available(), "speed_key_needed": not g.srv.env_keys().get("PSI_KEY"),
                **({"demo": True} if demo() else {})}
    with _client(s["token"]) as c:
        try:
            entries = gsc_sites(c)
        except httpx.HTTPError:
            entries = []
    sites = []
    for e in entries:
        u = e["siteUrl"]
        url = "https://" + u.removeprefix("sc-domain:") + "/" if u.startswith("sc-domain:") else u
        sites.append({"property": u, "url": url, "label": host_of(url)})
    sites = list({s_["label"]: s_ for s_ in reversed(sites)}.values())  # one entry per domain
    return {"signed_in": True, "google_available": True, "speed_key_needed": not g.srv.env_keys().get("PSI_KEY"), "email": s["email"], "sites": sorted(sites, key=lambda x: x["label"]), "paid": demo() or paid_allowed(s["email"]), **({"demo": True} if demo() else {})}


@router.post("/api/free-audit/signout")
def signout(req: Request):
    with _lock:
        s = _sessions.pop(browser_id(req) or "", None)
    if s:
        _revoke(s["token"])
    return {"ok": True}
