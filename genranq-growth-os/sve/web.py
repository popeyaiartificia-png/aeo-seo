"""Server-rendered dashboard. No JavaScript: autoescaped Jinja templates, HttpOnly session cookie,
per-session CSRF tokens on every form, strict CSP."""

from __future__ import annotations

import csv
import io
import secrets
from datetime import UTC, datetime
from hmac import compare_digest
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import audit, auth, rules, tenancy, tools
from .config import get_settings
from .deps import COOKIE, check_csrf, client_ip, get_db, get_fetcher, web_ctx, web_user
from .errors import AppError
from .findings import PRIORITY_NOTE, TRIAGE_STATES
from .models import AuditEvent, CrawlRun, Finding, Page, Site, User

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PRE_CSRF = "sve_csrf"
NOTICES = {
    "crawl_queued": "Crawl queued. This page refreshes every few seconds while it runs.",
    "site_created": "Website added. Verify ownership (optional, raises the page limit) and start a read-only crawl.",
    "verified": "Ownership verified.",
    "verify_failed": "Verification token not found. Check the file or meta tag is published, then try again.",
    "status_saved": "Finding updated.",
    "member_added": "Member added.", "member_removed": "Member removed.",
    "paused": "Pause switch set. Running crawls stop after the current page.", "unpaused": "Pause lifted.",
    "mfa_enabled": "Two-factor authentication is on.", "mfa_disabled": "Two-factor authentication is off.",
    "reset_sent": "If that email has an account, a reset link is on its way.",
    "password_reset": "Password updated. Sign in with your new password.",
    "schedule_saved": "Audit schedule saved.", "signed_out": "Signed out.", "tenant_deleted": "Workspace deleted.",
}


def _dt(v: datetime | None) -> str:
    return v.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if v else "-"


def _path(u: str) -> str:
    if not u or "://" not in u:
        return u or ""
    p = urlsplit(u)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


templates.env.filters.update(dt=_dt, path=_path)
templates.env.globals.update(PRIORITY_NOTE=PRIORITY_NOTE, SEVERITIES=rules.SEVERITIES)
from .i18n import t as _t  # noqa: E402

templates.env.globals["t"] = _t


def render(request: Request, tpl: str, status: int = 200, **kw) -> Response:
    raw = getattr(request.state, "session_raw", None)
    from . import i18n

    user = getattr(request.state, "user", None)
    locale = i18n.resolve(user, request.cookies.get("sve_lang"))
    ctx = getattr(request.state, "ctx", None)
    kw.setdefault("nav_sites", _nav_sites(ctx) if ctx else [])
    kw.setdefault("nav_site_id", str(request.path_params.get("site_id") or getattr(kw.get("site"), "id", "") or ""))
    kw.update(user=user, ctx=ctx, locale=locale, dir=i18n.direction(locale), locales=i18n.LOCALES,
              csrf=auth.csrf_token(raw) if raw else None, notice=NOTICES.get(request.query_params.get("n", "")))
    return templates.TemplateResponse(request, tpl, kw, status_code=status)


def _nav_sites(ctx) -> list[tuple[str, str, str]]:
    """Websites for the masthead switcher (own short session, tenant-bound, so every page can offer it)."""
    from .db import SessionLocal, bind_tenant

    with SessionLocal() as db:
        bind_tenant(db, ctx.tenant.id)
        rows = db.execute(select(Site.id, Site.name, Site.domain).where(Site.tenant_id == ctx.tenant.id)
                          .order_by(Site.name).limit(200)).all()
        db.rollback()
    return [(str(i), n, d) for i, n, d in rows]


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def safe_next(nxt: str | None) -> str:
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/"


def _set_session(resp: Response, raw: str) -> None:
    s = get_settings()
    resp.set_cookie(COOKIE, raw, max_age=s.session_ttl_hours * 3600, httponly=True, secure=s.cookie_secure, samesite="lax")


def _pre_csrf_page(request: Request, tpl: str, status: int = 200, **kw) -> Response:
    token = request.cookies.get(PRE_CSRF) or secrets.token_urlsafe(16)
    resp = render(request, tpl, status, form_csrf=token, **kw)
    resp.set_cookie(PRE_CSRF, token, httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    return resp


def _check_pre_csrf(request: Request, token: str) -> None:
    if not token or not compare_digest(request.cookies.get(PRE_CSRF, ""), token):
        raise AppError(403, "Form expired. Reload the page and try again.")


# ---------------------------------------------------------------- auth pages


@router.get("/login")
def login_form(request: Request, next: str = "/"):
    return _pre_csrf_page(request, "login.html", next=safe_next(next))


@router.post("/login")
def login_submit(request: Request, email: str = Form(max_length=320), password: str = Form(max_length=256),
                 csrf: str = Form(""), next: str = Form("/"), db: Session = Depends(get_db)):
    _check_pre_csrf(request, csrf)
    try:
        raw, pending = auth.login(db, email, password, client_ip(request), request.headers.get("user-agent", ""))
    except AppError as e:
        return _pre_csrf_page(request, "login.html", e.status, error=e.message, email=email, next=safe_next(next))
    resp = redirect("/mfa" if pending else safe_next(next))
    _set_session(resp, raw)
    return resp


@router.get("/mfa")
def mfa_form(request: Request):
    return _pre_csrf_page(request, "mfa.html")


@router.post("/mfa")
def mfa_submit(request: Request, code: str = Form(max_length=10), csrf: str = Form(""), db: Session = Depends(get_db)):
    _check_pre_csrf(request, csrf)
    try:
        raw = auth.complete_mfa(db, request.cookies.get(COOKIE, ""), code, client_ip(request), request.headers.get("user-agent", ""))
    except AppError as e:
        return _pre_csrf_page(request, "mfa.html", e.status, error=e.message)
    resp = redirect("/")
    _set_session(resp, raw)
    return resp


@router.post("/logout")
def logout(request: Request, csrf: str = Form(""), _: User = Depends(web_user), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    auth.revoke_session(db, request.cookies.get(COOKIE))
    resp = redirect("/login?n=signed_out")
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/signup")
def signup_form(request: Request, ref: str = ""):
    return _pre_csrf_page(request, "signup.html", ref=ref[:40])


@router.post("/signup")
def signup_submit(request: Request, email: str = Form(max_length=320), password: str = Form(max_length=256),
                  name: str = Form("", max_length=200), org: str = Form(max_length=200), terms: bool = Form(False),
                  csrf: str = Form(""), ref: str = Form("", max_length=40), db: Session = Depends(get_db)):
    _check_pre_csrf(request, csrf)
    try:
        if not terms:
            raise AppError(422, "Please accept the terms and privacy notice")
        user = tenancy.signup(db, email, password, name, org, client_ip(request))
        if ref:
            from .catalog_extras import attribute_referral

            for t, _role in tenancy.tenants_for(db, user):
                attribute_referral(db, t, ref)
            db.commit()
        raw, _ = auth.login(db, email, password, client_ip(request), request.headers.get("user-agent", ""))
    except AppError as e:
        return _pre_csrf_page(request, "signup.html", e.status, error=e.message, email=email, name=name, org=org, ref=ref)
    resp = redirect("/")
    _set_session(resp, raw)
    return resp


@router.get("/reset")
def reset_request_form(request: Request):
    return _pre_csrf_page(request, "reset_request.html")


@router.post("/reset")
def reset_request_submit(request: Request, email: str = Form(max_length=320), csrf: str = Form(""), db: Session = Depends(get_db)):
    _check_pre_csrf(request, csrf)
    auth.request_reset(db, email, client_ip(request))
    return redirect("/login?n=reset_sent")


@router.get("/reset/{token}")
def reset_form(request: Request, token: str):
    return _pre_csrf_page(request, "reset_form.html", token=token)


@router.post("/reset/{token}")
def reset_submit(request: Request, token: str, password: str = Form(max_length=256), csrf: str = Form(""),
                 db: Session = Depends(get_db)):
    _check_pre_csrf(request, csrf)
    try:
        auth.reset_password(db, token, password, client_ip(request))
    except AppError as e:
        return _pre_csrf_page(request, "reset_form.html", e.status, error=e.message, token=token)
    return redirect("/login?n=password_reset")


@router.get("/account")
def account(request: Request, user: User = Depends(web_user)):
    return render(request, "account.html")


@router.post("/account/mfa/start")
def mfa_start(request: Request, csrf: str = Form(""), user: User = Depends(web_user), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    user = db.merge(user)
    secret, uri = auth.start_totp(user)
    db.commit()
    return render(request, "account.html", secret=secret, uri=uri)


@router.post("/account/mfa/confirm")
def mfa_confirm(request: Request, code: str = Form(max_length=10), csrf: str = Form(""), user: User = Depends(web_user),
                db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    auth.confirm_totp(db, db.merge(user), code, client_ip(request))
    db.commit()
    return redirect("/account?n=mfa_enabled")


@router.post("/account/mfa/disable")
def mfa_disable(request: Request, code: str = Form(max_length=10), csrf: str = Form(""), user: User = Depends(web_user),
                db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    auth.disable_totp(db, db.merge(user), code, client_ip(request))
    db.commit()
    return redirect("/account?n=mfa_disabled")


@router.get("/help")
def help_page(request: Request):
    return render(request, "help.html")


@router.get("/rules")
def rules_page(request: Request, user: User = Depends(web_user)):
    return render(request, "rules.html", rules=rules.catalogue(), version=rules.RULESET_VERSION)


# ---------------------------------------------------------------- workspace pages


@router.get("/")
def home(request: Request, user: User = Depends(web_user), db: Session = Depends(get_db)):
    ts = tenancy.tenants_for(db, user)
    if len(ts) == 1 and not request.query_params.get("n"):
        return redirect(f"/t/{ts[0][0].id}")
    return render(request, "tenants.html", tenants=ts)


@router.post("/tenants")
def tenant_create(request: Request, org: str = Form(max_length=200), csrf: str = Form(""), user: User = Depends(web_user),
                  db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenant = tenancy.create_tenant(db, user, org, client_ip(request))
    db.commit()
    return redirect(f"/t/{tenant.id}")


def _open_counts(db: Session, tenant_id) -> dict:
    out: dict = {}
    for sid, sev, n in db.execute(select(Finding.site_id, Finding.severity, func.count()).where(
            Finding.tenant_id == tenant_id, Finding.status.in_(("open", "in_progress"))).group_by(Finding.site_id, Finding.severity)):
        out.setdefault(sid, {})[sev] = n
    return out


@router.get("/t/{tenant_id}")
def portfolio(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)).all()
    open_counts = _open_counts(db, ctx.tenant.id)
    runs = select(CrawlRun.id, func.row_number().over(
        partition_by=CrawlRun.site_id, order_by=(CrawlRun.created_at.desc(), CrawlRun.id.desc()),
    ).label("position")).where(CrawlRun.tenant_id == ctx.tenant.id)
    latest_ids = runs.subquery()
    scored_ids = runs.where(
        CrawlRun.state.in_(("completed", "partial")),
        func.jsonb_typeof(CrawlRun.scorecard["technical_health"]["value"]) == "number",
    ).subquery()
    latest = {r.site_id: r for r in db.scalars(select(CrawlRun).join(latest_ids, CrawlRun.id == latest_ids.c.id)
                                            .where(latest_ids.c.position == 1))}
    scored = {r.site_id: r for r in db.scalars(select(CrawlRun).join(scored_ids, CrawlRun.id == scored_ids.c.id)
                                            .where(scored_ids.c.position == 1))}
    return render(request, "portfolio.html", sites=sites, open_counts=open_counts, latest=latest, scored=scored,
                  paused=tenancy.is_paused(db, ctx.tenant.id, None, "crawl"),
                  dash=_dashboard(db, ctx, sites, scored, open_counts) if sites else None,
                  attention=db.scalars(select(Finding).where(Finding.tenant_id == ctx.tenant.id, Finding.status == "open",
                                                             Finding.severity.in_(("critical", "high")))
                                       .order_by(Finding.priority.desc()).limit(6)).all() if sites else [],
                  verifying=db.scalars(select(Finding).where(Finding.tenant_id == ctx.tenant.id, Finding.status == "in_progress")
                                       .order_by(Finding.priority.desc()).limit(6)).all() if sites else [],
                  site_names={s.id: s.name for s in sites})


def _dashboard(db: Session, ctx: tenancy.Ctx, sites, scored, open_counts) -> dict:
    """Workspace overview numbers. Every figure is computed from stored evidence; missing data stays missing."""
    from datetime import timedelta

    from .features_web import AI_REFERRERS
    from .integrations import visibility_summary
    from .integrations_models import Benchmark, MetricPoint

    health = [r.scorecard["technical_health"]["value"] for r in scored.values()]
    sev = {s: sum(c.get(s, 0) for c in open_counts.values()) for s in rules.SEVERITIES}
    runs = db.scalars(select(CrawlRun).where(CrawlRun.tenant_id == ctx.tenant.id, CrawlRun.state.in_(("completed", "partial")),
                                            func.jsonb_typeof(CrawlRun.scorecard["technical_health"]["value"]) == "number")
                      .order_by(CrawlRun.created_at.desc()).limit(40)).all()
    by_day: dict = {}
    for r in reversed(runs):  # several sites audited the same day become one averaged point
        v = (r.scorecard or {}).get("technical_health", {}).get("value")
        if v is not None:
            by_day.setdefault(r.created_at.date(), []).append(v)
    trend = [(d.strftime("%d %b"), round(sum(v) / len(v), 1)) for d, v in sorted(by_day.items())]
    since = auth.utcnow().date() - timedelta(days=28)
    day = MetricPoint.period_start
    clicks = db.execute(select(day, func.sum(MetricPoint.value)).where(
        MetricPoint.tenant_id == ctx.tenant.id, MetricPoint.metric == "gsc.clicks", day >= since).group_by(day).order_by(day)).all()
    src = MetricPoint.dimensions["sessionSource"].astext
    ai_rows = db.execute(select(src, func.sum(MetricPoint.value)).where(
        MetricPoint.tenant_id == ctx.tenant.id, MetricPoint.metric == "ga4.sessions", day >= since,
        MetricPoint.dimensions.has_key("sessionSource")).group_by(text("1"))).all()
    ai_visits = [(s, int(n)) for s, n in ai_rows if s and any(r in s.lower() for r in AI_REFERRERS)]
    engines: dict[str, dict] = {}
    for bench in db.scalars(select(Benchmark).where(Benchmark.tenant_id == ctx.tenant.id).limit(5)):
        for g in visibility_summary(db, ctx, bench.id).get("groups", []):
            client = next((v for v in g["brands"].values() if v.get("client")), None)
            if client and client.get("mention_rate") is not None:
                name = g["platform"].split(" (")[0]
                engines[name] = {"mention": round(100 * client["mention_rate"]), "citation": round(100 * (client["citation_rate"] or 0)),
                                 "answers": client["denominator_successful_answers"]}
    return {"avg_health": round(sum(health) / len(health)) if health else None, "audited": len(health), "sev": sev,
            "open_total": sum(sev.values()), "urgent": sev.get("critical", 0) + sev.get("high", 0), "trend": trend,
            "clicks": [(d.strftime("%d %b"), v) for d, v in clicks], "clicks_total": int(sum(v for _, v in clicks)),
            "ai_visits": sorted(ai_visits, key=lambda x: -x[1]), "ai_visits_total": sum(n for _, n in ai_visits), "engines": engines,
            "ai_mention_avg": round(sum(e["mention"] for e in engines.values()) / len(engines)) if engines else None,
            "demo": any((s.profile or {}).get("demo") for s in sites)}


@router.get("/t/{tenant_id}/sites/new")
def site_new(request: Request, ctx: tenancy.Ctx = Depends(web_ctx)):
    ctx.require("site.manage")
    return render(request, "site_new.html", models=tenancy.BUSINESS_MODELS, cms=tenancy.CMS_OPTIONS, form={})


def _csv_list(v: str, limit: int = 20) -> list[str]:
    return [x.strip()[:100] for x in v.split(",") if x.strip()][:limit]


@router.post("/t/{tenant_id}/sites")
def site_create(request: Request, url: str = Form(max_length=2000), name: str = Form("", max_length=200),
                business_name: str = Form("", max_length=200), business_model: str = Form("other"), cms: str = Form("unknown"),
                markets: str = Form("", max_length=500), languages: str = Form("", max_length=500),
                competitors: str = Form("", max_length=1000), goals: str = Form("", max_length=1000),
                conversions: str = Form("", max_length=1000), regulated: bool = Form(False), authorized: bool = Form(False),
                csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    profile = {"business_name": business_name.strip(),
               "business_model": business_model if business_model in tenancy.BUSINESS_MODELS else "other",
               "cms": cms if cms in tenancy.CMS_OPTIONS else "unknown", "markets": _csv_list(markets), "languages": _csv_list(languages),
               "competitors": _csv_list(competitors), "goals": _csv_list(goals), "conversion_actions": _csv_list(conversions),
               "regulated": regulated}
    try:
        site = tenancy.create_site(db, ctx, url=url, name=name, authorized=authorized, profile=profile)
    except AppError as e:
        return render(request, "site_new.html", e.status, error=e.message, models=tenancy.BUSINESS_MODELS, cms=tenancy.CMS_OPTIONS,
                      form={"url": url, "name": name, **profile, "markets": markets, "languages": languages,
                            "competitors": competitors, "goals": goals, "conversions": conversions})
    return redirect(f"/t/{ctx.tenant.id}/sites/{site.id}?n=site_created")


@router.get("/t/{tenant_id}/sites/{site_id}")
def site_page(request: Request, site_id: UUID, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    site = tenancy.get_site(db, ctx, site_id)
    runs = db.scalars(select(CrawlRun).where(CrawlRun.site_id == site.id).order_by(CrawlRun.created_at.desc()).limit(10)).all()
    top = db.scalars(select(Finding).where(Finding.site_id == site.id, Finding.status.in_(("open", "in_progress")))
                     .order_by(Finding.priority.desc()).limit(10)).all()
    done = next((r for r in runs if r.state in ("completed", "partial")), None)
    history = [r for r in runs if r.state in ("completed", "partial") and r.scorecard][:6]
    return render(request, "site.html", site=site, runs=runs, last=done, top=top, history=history,
                  open_counts=_open_counts(db, ctx.tenant.id).get(site.id, {}),
                  paused=tenancy.is_paused(db, ctx.tenant.id, site.id, "crawl"),
                  active=next((r for r in runs if r.state in ("queued", "running")), None),
                  verify_path=tenancy.VERIFY_PATH, unverified_cap=tenancy.UNVERIFIED_MAX_PAGES)


@router.get("/t/{tenant_id}/pages/{page_id}")
def page_evidence(request: Request, page_id: UUID, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    page = db.scalar(select(Page).where(Page.id == page_id, Page.tenant_id == ctx.tenant.id))
    if page is None:
        raise AppError(404, "Page evidence not found")
    run = db.get(CrawlRun, page.run_id)
    site = tenancy.get_site(db, ctx, run.site_id)
    data = page.data or {}
    previews = tools.search_previews(data.get("title"), data.get("meta_description"), page.url) if "title" in data else []
    return render(request, "page_evidence.html", observation=page, run=run, site=site, data=data, previews=previews,
                  preview_note=tools.PREVIEW_NOTE)


@router.post("/t/{tenant_id}/sites/{site_id}/verify")
def site_verify(request: Request, site_id: UUID, csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx),
                db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    check_csrf(request, csrf)
    site = tenancy.get_site(db, ctx, site_id)
    try:
        tenancy.verify_site(db, ctx, site, fetcher)
    except AppError as e:
        if e.status != 400:
            raise
        return redirect(f"/t/{ctx.tenant.id}/sites/{site.id}?n=verify_failed")
    return redirect(f"/t/{ctx.tenant.id}/sites/{site.id}?n=verified")


@router.post("/t/{tenant_id}/sites/{site_id}/crawl")
def site_crawl(request: Request, site_id: UUID, csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    run = tenancy.start_crawl(db, ctx, tenancy.get_site(db, ctx, site_id))
    return redirect(f"/t/{ctx.tenant.id}/runs/{run.id}?n=crawl_queued")


@router.post("/t/{tenant_id}/sites/{site_id}/schedule")
def site_schedule(request: Request, site_id: UUID, interval_days: int = Form(0), csrf: str = Form(""),
                  ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.update_schedule(db, ctx, tenancy.get_site(db, ctx, site_id), interval_days or None)
    return redirect(f"/t/{ctx.tenant.id}/sites/{site_id}?n=schedule_saved")


def _findings_query(site_id, status: str, severity: str, category: str, rule: str):
    q = select(Finding).where(Finding.site_id == site_id)
    if status == "active":
        q = q.where(Finding.status.in_(("open", "in_progress")))
    elif status:
        q = q.where(Finding.status == status)
    for col, val in ((Finding.severity, severity), (Finding.category, category), (Finding.rule_id, rule)):
        if val:
            q = q.where(col == val)
    return q.order_by(Finding.priority.desc(), Finding.rule_id)


@router.get("/t/{tenant_id}/sites/{site_id}/findings")
def findings_page(request: Request, site_id: UUID, status: str = "active", severity: str = "", category: str = "", rule: str = "",
                  q: str = "", sel: str = "", ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    site = tenancy.get_site(db, ctx, site_id)
    query = _findings_query(site.id, status, severity, category, rule)
    needle = q.strip()[:120]
    if needle:
        like = f"%{needle.replace('%', '').replace('_', ' ')}%"
        query = query.where(Finding.title.ilike(like) | Finding.observation.ilike(like)
                            | Finding.target.ilike(like) | Finding.rule_id.ilike(like))
    items = db.scalars(query.limit(500)).all()
    cats = sorted(db.scalars(select(Finding.category).where(Finding.site_id == site.id).distinct()))
    selected = None
    if sel:
        try:
            selected = db.scalar(select(Finding).where(Finding.id == UUID(sel), Finding.site_id == site.id))
        except ValueError:
            selected = None
    selected = selected or (items[0] if items else None)
    history = []
    if selected:
        history = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id, AuditEvent.object_type == "finding",
                                                      AuditEvent.object_id == str(selected.id))
                             .order_by(AuditEvent.seq.desc()).limit(20)).all()
    counts = dict(db.execute(select(Finding.severity, func.count())
                             .where(Finding.site_id == site.id, Finding.status.in_(("open", "in_progress")))
                             .group_by(Finding.severity)).all())
    return render(request, "findings.html", site=site, items=items, cats=cats, selected=selected, history=history, counts=counts,
                  rule_meta=rules.RULES.get(selected.rule_id) if selected else None, triage=TRIAGE_STATES,
                  f={"status": status, "severity": severity, "category": category, "rule": rule, "q": needle},
                  statuses=("active", *TRIAGE_STATES, "resolved"))


def _cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # spreadsheet formula injection guard


@router.get("/t/{tenant_id}/sites/{site_id}/findings.csv")
def findings_csv(request: Request, site_id: UUID, status: str = "active", severity: str = "", category: str = "", rule: str = "",
                 ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    site = tenancy.get_site(db, ctx, site_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["priority", "severity", "confidence", "rule_id", "rule_version", "category", "title", "target", "affected_urls",
                "observation", "recommendation", "validation_method", "fix_risk_class", "status", "first_seen_run", "last_seen_run"])
    for f in db.scalars(_findings_query(site.id, status, severity, category, rule)):
        w.writerow([_cell(x) for x in (f.priority, f.severity, f.confidence, f.rule_id, f.rule_version, f.category, f.title, f.target,
                                       " ".join(f.affected_urls), f.observation, f.recommendation, f.validation_method, f.fix_risk,
                                       f.status, f.first_seen_run_id, f.last_seen_run_id)])
    audit.record(db, ctx.tenant.id, "findings.exported", actor_id=ctx.user.id, object_type="site", object_id=site.id, ip=ctx.ip)
    db.commit()
    name = f"findings-{site.domain}-{datetime.now(UTC):%Y%m%d}.csv"
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/t/{tenant_id}/findings/{finding_id}")
def finding_page(request: Request, finding_id: UUID, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    f = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.tenant_id == ctx.tenant.id))
    if f is None:
        raise AppError(404, "Not found")
    history = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id, AuditEvent.object_type == "finding",
                                                  AuditEvent.object_id == str(f.id)).order_by(AuditEvent.seq.desc())).all()
    return render(request, "finding.html", f=f, site=db.get(Site, f.site_id), rule=rules.RULES.get(f.rule_id), history=history,
                  statuses=TRIAGE_STATES)


@router.post("/t/{tenant_id}/findings/{finding_id}/status")
def finding_status(request: Request, finding_id: UUID, status: str = Form(...), reason: str = Form("", max_length=2000),
                   csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.set_finding_status(db, ctx, finding_id, status, reason)
    return redirect(f"/t/{ctx.tenant.id}/findings/{finding_id}?n=status_saved")


@router.get("/t/{tenant_id}/runs/{run_id}")
def run_page(request: Request, run_id: UUID, state: str = "", page: int = 1, ctx: tenancy.Ctx = Depends(web_ctx),
             db: Session = Depends(get_db)):
    run = db.scalar(select(CrawlRun).where(CrawlRun.id == run_id, CrawlRun.tenant_id == ctx.tenant.id))
    if run is None:
        raise AppError(404, "Not found")
    q = select(Page.id, Page.url, Page.fetch_state, Page.status_code, Page.location, Page.depth, Page.elapsed_ms, Page.error,
               Page.data["title"].astext.label("title")).where(Page.run_id == run.id)
    if state:
        q = q.where(Page.fetch_state == state)
    size, page = 200, max(1, page)
    pages = db.execute(q.order_by(Page.url).offset((page - 1) * size).limit(size)).all()
    total = db.scalar(select(func.count()).select_from(Page).where(Page.run_id == run.id))
    return render(request, "run.html", run=run, site=db.get(Site, run.site_id), pages=pages, total=total, state=state, page=page,
                  size=size, refresh=run.state in ("queued", "running"))


@router.get("/t/{tenant_id}/activity")
def activity(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    ctx.require("audit.read")
    events = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id).order_by(AuditEvent.seq.desc()).limit(200)).all()
    return render(request, "activity.html", events=events, chain=audit.verify_chain(db, ctx.tenant.id))


@router.get("/t/{tenant_id}/settings")
def settings_page(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)).all()
    return render(request, "settings.html", members=tenancy.members(db, ctx), pauses=tenancy.pauses(db, ctx), sites=sites,
                  roles=tenancy.ROLES, plan=ctx.plan, site_names={s.id: s.domain for s in sites})


@router.post("/t/{tenant_id}/members")
def member_add(request: Request, email: str = Form(max_length=320), role: str = Form(...), csrf: str = Form(""),
               ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.add_member(db, ctx, email, role)
    return redirect(f"/t/{ctx.tenant.id}/settings?n=member_added")


@router.post("/t/{tenant_id}/members/{membership_id}/remove")
def member_remove(request: Request, membership_id: UUID, csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx),
                  db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.remove_member(db, ctx, membership_id)
    return redirect(f"/t/{ctx.tenant.id}/settings?n=member_removed")


@router.post("/t/{tenant_id}/pauses")
def pause_set(request: Request, scope: str = Form(...), reason: str = Form(max_length=500), site_id: str = Form(""),
              csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    try:
        sid = UUID(site_id) if site_id else None
    except ValueError:
        raise AppError(422, "Unknown site") from None
    tenancy.set_pause(db, ctx, scope=scope, reason=reason, site_id=sid, kind="crawl")
    return redirect(f"/t/{ctx.tenant.id}/settings?n=paused")


@router.post("/t/{tenant_id}/pauses/{pause_id}/clear")
def pause_clear(request: Request, pause_id: UUID, csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx),
                db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.clear_pause(db, ctx, pause_id)
    return redirect(f"/t/{ctx.tenant.id}/settings?n=unpaused")


@router.get("/t/{tenant_id}/export.json")
def export_json(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    data = jsonable_encoder(tenancy.export_tenant(db, ctx))
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="artificia-export-{datetime.now(UTC):%Y%m%d}.json"'})


@router.post("/t/{tenant_id}/delete")
def tenant_delete(request: Request, confirm: str = Form(max_length=200), csrf: str = Form(""), ctx: tenancy.Ctx = Depends(web_ctx),
                  db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    tenancy.delete_tenant(db, ctx, confirm)
    return redirect("/?n=tenant_deleted")
