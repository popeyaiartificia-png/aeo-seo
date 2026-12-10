"""JSON API v1 (bearer token). OpenAPI docs at /api/docs. Thin layer over sve.tenancy services."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, auth, rules, tenancy
from .deps import api_ctx, api_user, client_ip, get_db, get_fetcher
from .errors import AppError
from .findings import PRIORITY_NOTE
from .models import AuditEvent, CrawlRun, Finding, Page, Site, User

router = APIRouter(prefix="/api/v1", tags=["v1"])


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)
    totp: str | None = Field(default=None, max_length=10)


class SiteIn(BaseModel):
    url: str = Field(max_length=2000, description="Website URL or domain, e.g. https://example.com")
    name: str = Field(default="", max_length=200)
    authorized: bool = Field(description="Caller confirms they own the site or are authorised to audit it")
    business_name: str = Field(default="", max_length=200)
    business_model: Literal[tenancy.BUSINESS_MODELS] = "other"  # type: ignore[valid-type]
    cms: Literal[tenancy.CMS_OPTIONS] = "unknown"  # type: ignore[valid-type]
    markets: list[str] = Field(default_factory=list, max_length=50)
    languages: list[str] = Field(default_factory=list, max_length=50)
    competitors: list[str] = Field(default_factory=list, max_length=20)
    goals: list[str] = Field(default_factory=list, max_length=20)
    regulated: bool = Field(default=False, description="Legal/medical/financial or other sensitive content")


class SiteOut(Out):
    id: UUID
    domain: str
    start_url: str
    name: str
    profile: dict
    verified_at: datetime | None
    verified_method: str | None
    crawl_interval_days: int | None
    created_at: datetime


class SiteVerifyOut(BaseModel):
    verified: bool
    method: str
    instructions: str | None = None


class RunOut(Out):
    id: UUID
    site_id: UUID
    state: str
    trigger: str
    config: dict
    stats: dict
    scorecard: dict
    rules_version: str
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class PageOut(Out):
    url: str
    fetch_state: str
    status_code: int | None
    location: str | None
    content_type: str | None
    depth: int | None
    elapsed_ms: int | None
    error: str | None
    fetched_at: datetime
    data: dict


class FindingOut(Out):
    id: UUID
    site_id: UUID
    rule_id: str
    rule_version: str
    category: str
    severity: str
    confidence: float
    title: str
    target: str
    affected_urls: list
    evidence: list
    observation: str
    recommendation: str
    validation_method: str
    fix_risk: str
    effort: str
    priority: float
    score_explanation: list
    status: str
    status_reason: str | None
    occurrences: int
    regressions: int
    created_at: datetime
    updated_at: datetime


class FindingPatch(BaseModel):
    status: Literal["open", "in_progress", "accepted_risk", "false_positive"]
    reason: str = Field(default="", max_length=2000)


class PauseIn(BaseModel):
    scope: Literal["global", "tenant", "site"]
    reason: str = Field(min_length=1, max_length=500)
    site_id: UUID | None = None
    kind: Literal["crawl"] | None = None


class AuditOut(Out):
    seq: int
    actor_type: str
    actor_id: str
    action: str
    object_type: str
    object_id: str
    detail: dict
    ip: str
    created_at: datetime
    hash: str


@router.post("/auth/token", summary="Exchange credentials (and TOTP if enabled) for a bearer token")
def token(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    raw, pending = auth.login(db, body.email, body.password, client_ip(request), request.headers.get("user-agent", ""), totp=body.totp)
    if pending:
        auth.revoke_session(db, raw)
        raise AppError(401, "This account has MFA enabled: include the current 6-digit code as `totp`")
    return {"token": raw, "token_type": "bearer"}


@router.post("/auth/revoke", status_code=204, summary="Revoke the current bearer token")
def revoke(request: Request, _: User = Depends(api_user), db: Session = Depends(get_db)):
    auth.revoke_session(db, request.headers["authorization"][7:].strip())


@router.get("/me")
def me(user: User = Depends(api_user), db: Session = Depends(get_db)):
    return {"id": str(user.id), "email": user.email, "name": user.name, "mfa_enabled": user.totp_enabled,
            "tenants": [{"id": str(t.id), "name": t.name, "plan": t.plan, "role": role} for t, role in tenancy.tenants_for(db, user)]}


@router.get("/rules", summary="Audit rule catalogue (versioned)")
def rule_catalogue():
    return {"ruleset_version": rules.RULESET_VERSION, "rules": rules.catalogue()}


@router.get("/t/{tenant_id}/sites", response_model=list[SiteOut])
def list_sites(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.created_at)).all()


@router.post("/t/{tenant_id}/sites", response_model=SiteOut, status_code=201)
def create_site(body: SiteIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    profile = body.model_dump(exclude={"url", "name", "authorized"})
    return tenancy.create_site(db, ctx, url=body.url, name=body.name, authorized=body.authorized, profile=profile)


@router.get("/t/{tenant_id}/sites/{site_id}", response_model=SiteOut)
def get_site(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return tenancy.get_site(db, ctx, site_id)


@router.get("/t/{tenant_id}/sites/{site_id}/verification", summary="Ownership verification instructions")
def verification_instructions(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    return {"token": site.verification_token, "file_url": f"https://{site.domain}{tenancy.VERIFY_PATH}",
            "meta_tag": f'<meta name="artificia-site-verification" content="{site.verification_token}">',
            "verified_at": site.verified_at}


@router.post("/t/{tenant_id}/sites/{site_id}/verify", response_model=SiteVerifyOut)
def verify_site(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    site = tenancy.get_site(db, ctx, site_id)
    return {"verified": True, "method": tenancy.verify_site(db, ctx, site, fetcher)}


@router.post("/t/{tenant_id}/sites/{site_id}/crawls", response_model=RunOut, status_code=202, summary="Queue a read-only crawl")
def start_crawl(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return tenancy.start_crawl(db, ctx, tenancy.get_site(db, ctx, site_id))


@router.get("/t/{tenant_id}/sites/{site_id}/crawls", response_model=list[RunOut])
def list_crawls(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), limit: int = Query(20, le=100)):
    tenancy.get_site(db, ctx, site_id)
    return db.scalars(select(CrawlRun).where(CrawlRun.site_id == site_id).order_by(CrawlRun.created_at.desc()).limit(limit)).all()


def _run(db: Session, ctx: tenancy.Ctx, run_id: UUID) -> CrawlRun:
    run = db.scalar(select(CrawlRun).where(CrawlRun.id == run_id, CrawlRun.tenant_id == ctx.tenant.id))
    if run is None:
        raise AppError(404, "Not found")
    return run


@router.get("/t/{tenant_id}/crawls/{run_id}", response_model=RunOut)
def get_crawl(run_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return _run(db, ctx, run_id)


@router.get("/t/{tenant_id}/crawls/{run_id}/pages", response_model=list[PageOut])
def crawl_pages(run_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db),
                fetch_state: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, le=500)):
    q = select(Page).where(Page.run_id == _run(db, ctx, run_id).id)
    if fetch_state:
        q = q.where(Page.fetch_state == fetch_state)
    return db.scalars(q.order_by(Page.url).offset(offset).limit(limit)).all()


@router.get("/t/{tenant_id}/sites/{site_id}/findings", response_model=list[FindingOut],
            description=f"Ordered by priority. {PRIORITY_NOTE}")
def list_findings(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db),
                  status: str | None = "open", severity: str | None = None, category: str | None = None,
                  offset: int = Query(0, ge=0), limit: int = Query(100, le=500)):
    tenancy.get_site(db, ctx, site_id)
    q = select(Finding).where(Finding.site_id == site_id)
    for col, val in ((Finding.status, status), (Finding.severity, severity), (Finding.category, category)):
        if val:
            q = q.where(col == val)
    return db.scalars(q.order_by(Finding.priority.desc(), Finding.rule_id).offset(offset).limit(limit)).all()


@router.get("/t/{tenant_id}/findings/{finding_id}", response_model=FindingOut)
def get_finding(finding_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    f = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.tenant_id == ctx.tenant.id))
    if f is None:
        raise AppError(404, "Not found")
    return f


@router.patch("/t/{tenant_id}/findings/{finding_id}", response_model=FindingOut, summary="Triage a finding")
def patch_finding(finding_id: UUID, body: FindingPatch, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return tenancy.set_finding_status(db, ctx, finding_id, body.status, body.reason)


@router.get("/t/{tenant_id}/audit-events", response_model=list[AuditOut])
def audit_events(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db),
                 before_seq: int | None = None, limit: int = Query(100, le=500)):
    ctx.require("audit.read")
    q = select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant.id)
    if before_seq:
        q = q.where(AuditEvent.seq < before_seq)
    return db.scalars(q.order_by(AuditEvent.seq.desc()).limit(limit)).all()


@router.get("/t/{tenant_id}/audit-events/verify", summary="Recompute the tamper-evident hash chain")
def verify_audit(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("audit.read")
    return audit.verify_chain(db, ctx.tenant.id)


@router.get("/t/{tenant_id}/pauses")
def list_pauses(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [{"id": str(p.id), "scope": p.scope, "site_id": str(p.site_id) if p.site_id else None, "kind": p.kind,
             "reason": p.reason, "created_at": p.created_at} for p in tenancy.pauses(db, ctx)]


@router.post("/t/{tenant_id}/pauses", status_code=201, summary="Kill switch: pause crawling for tenant/site (or globally)")
def create_pause(body: PauseIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    p = tenancy.set_pause(db, ctx, scope=body.scope, reason=body.reason, site_id=body.site_id, kind=body.kind)
    return {"id": str(p.id)}


@router.delete("/t/{tenant_id}/pauses/{pause_id}", status_code=204)
def delete_pause(pause_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    tenancy.clear_pause(db, ctx, pause_id)


@router.get("/t/{tenant_id}/export", summary="Full tenant data export with data dictionary")
def export(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return tenancy.export_tenant(db, ctx)


@router.get("/t/{tenant_id}/summary", summary="Open findings per site")
def summary(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    rows = db.execute(select(Finding.site_id, Finding.severity, func.count()).where(
        Finding.tenant_id == ctx.tenant.id, Finding.status.in_(("open", "in_progress"))).group_by(Finding.site_id, Finding.severity)).all()
    out: dict[str, dict] = {}
    for sid, sev, n in rows:
        out.setdefault(str(sid), {})[sev] = n
    return out
