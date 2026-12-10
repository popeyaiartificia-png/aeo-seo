"""Read-only API-key data sources for the free audit."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from urllib.parse import urlsplit

import httpx

TRANSPORT: httpx.BaseTransport | None = None  # tests swap in a MockTransport
SOURCE_NAMES = {
    "bing": "Bing Webmaster Tools",
    "ahrefs": "Ahrefs",
    "semrush": "Semrush",
    "pagespeed": "PageSpeed Insights",
}
BING = "https://ssl.bing.com/webmaster/api.svc/json/"
AHREFS = "https://api.ahrefs.com/v3/"
BING_FLAGS = {4: "4xx", 8: "5xx", 16: "robots", 64: "robots", 128: "dns", 256: "timeout", 32: "malware"}  # GetCrawlIssues bit flags


class BadKey(Exception):
    """The provider refused the key (or it can't be used); the message is shown to the visitor."""


def _get(url: str, headers: dict | None = None, **params) -> httpx.Response:
    with httpx.Client(timeout=30, transport=TRANSPORT) as c:
        return c.get(url, params=params, headers=headers or {})


# ---------------- Bing Webmaster Tools ----------------
def _bing(method: str, key: str, **p):
    r = _get(BING + method, apikey=key, **p)
    if r.status_code in (400, 401, 403) and method == "GetUserSites":
        raise BadKey("Bing rejected this API key. Copy it again from Bing Webmaster Tools → Settings → API access.")
    r.raise_for_status()
    return r.json().get("d")


def bing_site(key: str, url: str) -> str | None:
    sites = _bing("GetUserSites", key) or []
    target = urlsplit(url)
    matches = []
    for entry in sites:
        prop = urlsplit(entry["Url"])
        path = prop.path.rstrip("/")
        if (entry.get("IsVerified") and (prop.scheme, prop.netloc.lower()) == (target.scheme, target.netloc.lower())
                and (target.path == path or target.path.startswith(path + "/"))):
            matches.append(entry["Url"])
    return max(matches, key=len, default=None)


def _ms(d) -> int:  # Bing dates look like "/Date(1700000000000)/"
    m = re.search(r"\d+", str(d or ""))
    return int(m.group()) if m else 0


def bing_fetch(key: str, url: str) -> dict:
    site = bing_site(key, url)
    if not site:
        return {"status": "no_property"}
    stats = sorted(_bing("GetCrawlStats", key, siteUrl=site) or [], key=lambda s: _ms(s.get("Date")))
    traffic = sorted(_bing("GetRankAndTrafficStats", key, siteUrl=site) or [], key=lambda s: _ms(s.get("Date")))[-28:]
    errors: dict[str, list[str]] = {}
    for i in _bing("GetCrawlIssues", key, siteUrl=site) or []:
        for bit, kind in BING_FLAGS.items():
            if (i.get("Issues") or 0) & bit and i.get("Url") not in errors.setdefault(kind, []):
                errors[kind].append(i["Url"])
    last = stats[-1] if stats else {}
    return {"status": "ok", "site": site, "days": len(traffic), "clicks": sum(t.get("Clicks") or 0 for t in traffic) if traffic else None,
            "impressions": sum(t.get("Impressions") or 0 for t in traffic) if traffic else None,
            "in_index": last.get("InIndex"), "crawled": last.get("CrawledPages"), "errors": errors}


# ---------------- backlinks ----------------
def _ahrefs(path: str, key: str, **p) -> dict:
    r = _get(AHREFS + path, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}, **p)
    if r.status_code in (401, 403):
        raise BadKey("Ahrefs rejected this key or the account lacks access to the requested report.")
    r.raise_for_status()
    return r.json()


def ahrefs_fetch(key: str, domain: str) -> dict:
    today = str(date.today())
    dr = _ahrefs("site-explorer/domain-rating", key, target=domain, date=today).get("domain_rating") or {}
    bl = _ahrefs("site-explorer/backlinks-stats", key, target=domain, mode="subdomains", date=today).get("metrics") or {}
    broken = _ahrefs("site-explorer/broken-backlinks", key, target=domain, mode="subdomains", limit=50,
                     select="url_from,url_to,domain_rating_source", order_by="domain_rating_source:desc").get("backlinks") or []
    return {"status": "ok", "provider": "Ahrefs", "metric": "Domain Rating", "authority": dr.get("domain_rating"),
            "backlinks": bl.get("live"), "refdomains": bl.get("live_refdomains"),
            "broken": [{"from": b.get("url_from"), "to": b.get("url_to")} for b in broken]}


def _semrush_units(key: str) -> int:
    response = _get("https://www.semrush.com/users/countapiunits.html", key=key)
    if response.status_code == 429 or response.status_code >= 500:
        response.raise_for_status()
    t = response.text.strip()
    if not t.isdigit():
        raise BadKey("Semrush rejected this API key. Copy it again from Subscription info → API units.")
    return int(t)


def semrush_fetch(key: str, domain: str) -> dict:
    if _semrush_units(key) <= 0:
        raise BadKey("This Semrush key has no API units left.")
    r = _get("https://api.semrush.com/analytics/v1/", key=key, type="backlinks_overview", target=domain,
             target_type="root_domain", export_columns="ascore,total,domains_num")
    if r.text.strip().startswith("ERROR 50"):
        return {"status": "no_data"}
    if r.status_code in (401, 403) or r.text.strip().startswith("ERROR"):
        raise BadKey("Semrush rejected the backlink request. Check this key's API access and unit balance.")
    r.raise_for_status()
    row = next(csv.DictReader(io.StringIO(r.text), delimiter=";"), {})
    if not row:
        return {"status": "no_data"}
    if not {"ascore", "total", "domains_num"} <= row.keys():
        raise ValueError("Unexpected Semrush response")

    def n(v):
        return int(v) if str(v or "").isdigit() else None

    return {"status": "ok", "provider": "Semrush", "metric": "Authority Score", "authority": n(row.get("ascore")),
            "backlinks": n(row.get("total")), "refdomains": n(row.get("domains_num")), "broken": []}


FETCH = {"bing": bing_fetch, "ahrefs": ahrefs_fetch, "semrush": semrush_fetch}
