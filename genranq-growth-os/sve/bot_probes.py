"""Explicit, bounded User-Agent simulations on a verified site's homepage.

No provider identity is asserted. No redirects, linked resources, browser execution,
provider API calls or changes to completed crawl evidence are performed.
"""
from __future__ import annotations

import hashlib
import math
import time
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import audit, parse, robots, tenancy, web
from .auth import utcnow
from .config import get_settings
from .deps import api_ctx, check_csrf, get_db, get_fetcher, web_ctx
from .errors import AppError
from .models import AuditEvent
from .net import Fetcher, normalize_url
from .politeness import HostBusy, PoliteFetcher, host_lock

router = APIRouter(tags=["crawler-access"])
ACTION = "site.bot_probe"
MAX_BYTES = 262_144
SOURCE_CHECKED = "2026-11-02"
OPENAI_SOURCE = "https://developers.openai.com/api/docs/bots"
GOOGLE_SOURCE = "https://developers.google.com/crawling/docs/crawlers-fetchers/google-common-crawlers"
# Deliberately identifies the diagnostic in addition to the documented bot token.
BOTS = (
    {"token": "Googlebot", "purpose": "Google search crawler", "source": GOOGLE_SOURCE,
     "user_agent": "Googlebot/2.1 (+http://www.google.com/bot.html) ArtificiaProbe/1.0"},
    {"token": "OAI-SearchBot", "purpose": "OpenAI search crawler", "source": OPENAI_SOURCE,
     "user_agent": "OAI-SearchBot/1.4 (+https://openai.com/searchbot) ArtificiaProbe/1.0"},
    {"token": "GPTBot", "purpose": "OpenAI training crawler", "source": OPENAI_SOURCE,
     "user_agent": "GPTBot/1.4 (+https://openai.com/gptbot) ArtificiaProbe/1.0"},
)
LIMITATION = (
    "Simulated User-Agent requests originate from this application's network, not verified provider crawler IPs. "
    "Results describe this homepage response at this time; CDN/IP/fingerprint rules and actual provider behavior may differ. "
    "Access does not establish indexing, inclusion, citation or training use. Redirects and page resources are not followed."
)


def _latest(db, ctx, site_id):
    return db.scalar(select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id, AuditEvent.action == ACTION,
                     AuditEvent.object_id == str(site_id)).order_by(AuditEvent.created_at.desc()).limit(1))


def history(db, ctx, site_id):
    ctx.require("view")
    tenancy.get_site(db, ctx, site_id)
    return [{"audit_event_id": row.id, **row.detail} for row in db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == ctx.tenant.id, AuditEvent.action == ACTION, AuditEvent.object_id == str(site_id))
        .order_by(AuditEvent.created_at.desc()).limit(10))]


def _safe_url(value, base):
    """Store URL evidence without query credentials, fragment or user information."""
    value = normalize_url(value, base)
    if not value:
        return None
    p = urlsplit(value)
    return urlunsplit((p.scheme, p.netloc.rsplit("@", 1)[-1], p.path, "", ""))[:2000]


def collect(homepage, fetcher, *, delay=1.0, sleep=time.sleep, clock=time.monotonic):
    """Caller holds host lease; only the root page and root robots file may be requested."""
    if not math.isfinite(delay) or delay < 0 or delay > 5:
        raise AppError(409, "Configured crawl delay is outside this bounded diagnostic's supported interval")
    origin = homepage.rstrip("/")
    robot_url = origin + "/robots.txt"
    limited = Fetcher(fetcher.user_agent, timeout=min(float(fetcher.timeout), 5), max_bytes=MAX_BYTES,
                      resolver=fetcher.resolver, transport=fetcher.transport)
    paced = PoliteFetcher(limited, allowed=lambda u: u in {homepage, robot_url}, delay=delay, sleep=sleep, clock=clock)
    result = {"observed_at": utcnow().isoformat(), "method": "simulated_user_agent_homepage_comparison",
              "homepage": homepage, "source_checked": SOURCE_CHECKED, "limitations": LIMITATION,
              "request_budget": 5, "max_body_bytes": MAX_BYTES, "max_robots_bytes": robots.MAX_ROBOTS_BYTES,
              "robots": {}, "responses": []}
    clients = [limited]
    try:
        rr = paced.get(robot_url, max_bytes=robots.MAX_ROBOTS_BYTES)
        rb = robots.from_status(rr.status if not rr.error else None, rr.body.decode("utf-8", errors="replace"))
        # A redirect or partial robots file cannot establish a trustworthy permission decision.
        if rr.truncated or (rr.status is not None and 300 <= rr.status < 400):
            rb = robots.Robots(mode="disallow_all")
        result["robots"] = {"url": robot_url, "status": rr.status, "mode": rb.mode,
                            "sha256": hashlib.sha256(rr.body).hexdigest(), "truncated": rr.truncated,
                            "error": rr.error, "policy_user_agent": fetcher.user_agent}
        actual_token = fetcher.user_agent.split("/", 1)[0].strip()
        baseline = {"token": actual_token, "purpose": "Application baseline", "user_agent": fetcher.user_agent, "source": None}
        for bot in (baseline, *BOTS):
            row = {**bot, "simulated": bot is not baseline, "observed_at": utcnow().isoformat()}
            delays = [delay, rb.crawl_delay(bot["token"]), rb.crawl_delay(actual_token)]
            valid_delays = all(value is None or (math.isfinite(value) and 0 <= value <= 5) for value in delays)
            requested_delay = max(value for value in delays if value is not None) if valid_delays else None
            if not rb.can_fetch(actual_token, homepage) or not rb.can_fetch(bot["token"], homepage):
                row.update(state="blocked_robots", reason="Application or selected token is disallowed; homepage was not requested")
            elif not valid_delays:
                row.update(state="unavailable", reason="Required crawl delay exceeds this bounded synchronous diagnostic")
            else:
                paced.set_delay(requested_delay)
                if bot is not baseline:
                    clone = Fetcher(bot["user_agent"], timeout=min(float(fetcher.timeout), 5), max_bytes=MAX_BYTES,
                                    resolver=fetcher.resolver, transport=fetcher.transport)
                    clients.append(clone)
                    paced.fetcher = clone
                response = paced.get(homepage, max_bytes=MAX_BYTES)
                data = parse.extract(response.body, homepage, response.headers, tokens=frozenset({bot["token"].lower()})) \
                    if response.status == 200 and response.content_type in {"text/html", "application/xhtml+xml"} else {}
                row.update(state="unavailable" if response.error else "observed", status=response.status,
                           error=response.error, content_type=response.content_type, truncated=response.truncated,
                           body_sha256=hashlib.sha256(response.body).hexdigest(), elapsed_ms=response.elapsed_ms,
                           noindex=data.get("noindex"), canonicals=[_safe_url(u, homepage) for u in data.get("canonicals", [])][:5],
                           redirect_to=_safe_url(response.location, homepage) if response.location else None,
                           parse_error=data.get("parse_error"))
            result["responses"].append(row)
        baseline_row = result["responses"][0]
        for row in result["responses"][1:]:
            comparable = ["status", "body_sha256", "redirect_to"]
            if (row.get("status") == baseline_row.get("status") == 200
                    and not row.get("parse_error") and not baseline_row.get("parse_error")):
                comparable.extend(["noindex", "canonicals"])
            row["differences_from_baseline"] = [key for key in comparable
                if row.get("state") == baseline_row.get("state") == "observed" and row.get(key) != baseline_row.get(key)]
        return result
    finally:
        try:
            paced.finish()
        finally:
            for clone in clients:
                clone.close()


def run_probe(db: Session, ctx: tenancy.Ctx, site_id, fetcher, *, sleep=time.sleep, clock=time.monotonic):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    if not site.verified_at or not site.attested_at:
        raise AppError(409, "Verify site ownership and authorization before running User-Agent diagnostics")
    if tenancy.is_paused(db, ctx.tenant.id, site.id, "crawl"):
        raise AppError(409, "Crawling is paused for this site")
    p = urlsplit(site.start_url)
    homepage = urlunsplit((p.scheme, p.netloc, "/", "", ""))
    if any("/".startswith(str(path)) for path in (site.profile or {}).get("excluded_paths", []) if str(path).startswith("/")):
        raise AppError(409, "The homepage is excluded by site crawl policy")
    # Serialize this site's cooldown admission as well as all same-host network activity.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"bot-probe:{site.id}"})
    latest = _latest(db, ctx, site.id)
    if latest and latest.created_at > utcnow() - timedelta(minutes=1):
        raise AppError(429, "Wait one minute between homepage diagnostics")
    try:
        with host_lock(p.hostname):
            result = collect(homepage, fetcher, delay=get_settings().crawl_delay_s, sleep=sleep, clock=clock)
    except HostBusy as exc:
        raise AppError(409, "Another crawl or diagnostic holds this host budget; retry after it finishes") from exc
    event = audit.record(db, ctx.tenant.id, ACTION, actor_id=ctx.user.id, object_type="site", object_id=site.id,
                         detail=result, ip=ctx.ip)
    event_id = event.id
    db.commit()
    return {"audit_event_id": event_id, **result}


@router.get("/api/v1/t/{tenant_id}/sites/{site_id}/bot-probes")
def api_history(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return {"items": history(db, ctx, site_id), "bots": BOTS, "limitations": LIMITATION}


@router.post("/api/v1/t/{tenant_id}/sites/{site_id}/bot-probes")
def api_run(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    return run_probe(db, ctx, site_id, fetcher)


@router.get("/t/{tenant_id}/sites/{site_id}/bot-probes", include_in_schema=False)
def page(request: Request, site_id: UUID, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    site = tenancy.get_site(db, ctx, site_id)
    return web.render(request, "bot_probes.html", site=site, probes=history(db, ctx, site_id), bots=BOTS, limitations=LIMITATION)


@router.post("/t/{tenant_id}/sites/{site_id}/bot-probes", include_in_schema=False)
def page_run(request: Request, site_id: UUID, csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx),
             db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    check_csrf(request, csrf)
    run_probe(db, ctx, site_id, fetcher)
    return web.redirect(f"/t/{ctx.tenant.id}/sites/{site_id}/bot-probes")
