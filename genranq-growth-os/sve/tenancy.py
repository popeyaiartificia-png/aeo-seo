"""Tenant services: roles/permissions, plan limits, signup, sites, crawl requests, kill switch, members,
export and deletion (PLT-001..008, CRL-001, EXE-011). Web and API layers are thin wrappers over these."""

from __future__ import annotations

import ipaddress
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import and_, delete, false, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit, parse
from .auth import hash_password, utcnow, validate_credentials
from .config import get_settings
from .crawler import scope_hosts
from .db import bind_tenant
from .errors import AppError
from .jobs import enqueue
from .models import AuditEvent, CrawlRun, Finding, Job, Membership, Page, PauseSwitch, Site, Tenant, User
from .net import Fetcher, normalize_url

ROLES = ("owner", "admin", "specialist", "developer", "editor", "viewer")
_STAFF = {"owner", "admin", "specialist"}
PERMISSIONS: dict[str, set[str]] = {
    "view": set(ROLES),
    "site.manage": _STAFF,
    "crawl.run": _STAFF | {"developer"},
    "finding.triage": _STAFF | {"developer"},
    "audit.read": _STAFF,
    "pause.manage": _STAFF,
    "members.manage": {"owner", "admin"},
    "tenant.export": {"owner", "admin"},
    "tenant.delete": {"owner"},
}
PLANS = {
    "free": {"sites": 1, "max_pages": 100, "crawls_per_day": 3, "members": 2},
    "pro": {"sites": 10, "max_pages": 2000, "crawls_per_day": 20, "members": 10},
    "managed": {"sites": 50, "max_pages": 10000, "crawls_per_day": 100, "members": 50},
}
UNVERIFIED_MAX_PAGES = 100
VERIFY_PATH = "/.well-known/artificia-verification.txt"
BUSINESS_MODELS = ("services", "local", "ecommerce", "saas", "publisher", "nonprofit", "other")
CMS_OPTIONS = ("wordpress", "shopify", "webflow", "wix", "custom", "other", "unknown")


@dataclass
class Ctx:
    user: User
    tenant: Tenant
    role: str
    ip: str = ""

    def can(self, perm: str) -> bool:
        return self.role in PERMISSIONS[perm]

    def require(self, perm: str) -> None:
        if not self.can(perm):
            raise AppError(403, "Your role does not allow this action")

    @property
    def plan(self) -> dict:
        return PLANS.get(self.tenant.plan, PLANS["free"])


def log(db: Session, ctx: Ctx, action: str, object_type: str = "", object_id="", **detail) -> None:
    audit.record(db, ctx.tenant.id, action, actor_id=ctx.user.id, object_type=object_type, object_id=object_id,
                 detail=detail, ip=ctx.ip)


def _quota_lock(db: Session, tenant_id) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"quota:{tenant_id}"})


def context_for(db: Session, user: User, tenant_id, ip: str = "") -> Ctx:
    """Membership check + RLS binding. Unknown and foreign tenants both answer 404 (no existence leak)."""
    m = db.scalar(select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user.id))
    if m is None and user.is_superadmin:
        from .operations_models import SupportGrant
        bind_tenant(db, tenant_id)
        grant = db.scalar(select(SupportGrant).where(SupportGrant.tenant_id == tenant_id,
                          SupportGrant.user_id == user.id, SupportGrant.expires_at > utcnow(), SupportGrant.revoked_at.is_(None)))
        supported = db.get(Tenant, tenant_id) if grant else None
        if supported and supported.status == "active":
            audit.record(db, tenant_id, "support.accessed", actor_id=user.id, object_id=grant.id,
                         detail={"reason": grant.reason, "access": "read_only"}, ip=ip)
            db.commit()
            return Ctx(user=user, tenant=supported, role="viewer", ip=ip)
    tenant = db.get(Tenant, tenant_id) if m else None
    if m is None or tenant is None or tenant.status != "active":
        raise AppError(404, "Not found")
    if get_settings().env == "prod" and m.role in {"owner", "admin"} and not user.totp_enabled:
        raise AppError(403, "Set up two-factor authentication in Account before accessing this workspace")
    bind_tenant(db, tenant.id)
    return Ctx(user=user, tenant=tenant, role=m.role, ip=ip)


def tenants_for(db: Session, user: User) -> list[tuple[Tenant, str]]:
    return list(db.execute(select(Tenant, Membership.role).join(Membership, Membership.tenant_id == Tenant.id)
                           .where(Membership.user_id == user.id, Tenant.status == "active").order_by(Tenant.name)).all())


# ---------------------------------------------------------------- signup / members


def signup(db: Session, email: str, password: str, name: str, org: str, ip: str) -> User:
    email = validate_credentials(email, password)
    org = org.strip()
    if not 2 <= len(org) <= 200:
        raise AppError(422, "Organisation name must be 2-200 characters")
    since = utcnow() - timedelta(hours=1)
    recent = db.scalar(text("SELECT count(*) FROM security_events WHERE action='signup' AND ip=:ip AND created_at > :s"),
                       {"ip": ip[:64], "s": since})
    if recent >= 10:
        raise AppError(429, "Too many signups from this network. Try again later.")
    if db.scalar(select(User.id).where(User.email == email)):
        raise AppError(409, "An account with this email already exists - sign in instead")
    user = User(email=email, name=name.strip()[:200], password_hash=hash_password(password))
    db.add(user)
    db.flush()
    create_tenant(db, user, org, ip)
    audit.security_event(db, "signup", email=email, user_id=user.id, ip=ip)
    db.commit()
    return user


def create_tenant(db: Session, user: User, org: str, ip: str) -> Tenant:
    org = org.strip()
    if not 2 <= len(org) <= 200:
        raise AppError(422, "Organisation name must be 2-200 characters")
    tenant = Tenant(name=org, plan="free")
    db.add(tenant)
    db.flush()
    db.add(Membership(tenant_id=tenant.id, user_id=user.id, role="owner"))
    bind_tenant(db, tenant.id)
    audit.record(db, tenant.id, "tenant.created", actor_id=user.id, object_type="tenant", object_id=tenant.id,
                 detail={"plan": "free"}, ip=ip)
    return tenant


def add_member(db: Session, ctx: Ctx, email: str, role: str) -> Membership:
    ctx.require("members.manage")
    _quota_lock(db, ctx.tenant.id)
    if role not in ROLES:
        raise AppError(422, "Unknown role")
    if role == "owner" and ctx.role != "owner":
        raise AppError(403, "Only an owner can add another owner")
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise AppError(404, "No user with that email - ask them to sign up first")
    if db.scalar(select(Membership.id).where(Membership.tenant_id == ctx.tenant.id, Membership.user_id == user.id)):
        raise AppError(409, "That user is already a member")
    count = db.scalar(select(func.count()).select_from(Membership).where(Membership.tenant_id == ctx.tenant.id))
    if count >= ctx.plan["members"]:
        raise AppError(402, f"Your plan allows {ctx.plan['members']} members")
    m = Membership(tenant_id=ctx.tenant.id, user_id=user.id, role=role)
    db.add(m)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "That user is already a member") from None
    log(db, ctx, "member.added", "membership", m.id, email=user.email, role=role)
    db.commit()
    return m


def remove_member(db: Session, ctx: Ctx, membership_id) -> None:
    ctx.require("members.manage")
    m = db.scalar(select(Membership).where(Membership.id == membership_id, Membership.tenant_id == ctx.tenant.id))
    if m is None:
        raise AppError(404, "Not found")
    if m.role == "owner":
        owners = db.scalar(select(func.count()).select_from(Membership).where(
            Membership.tenant_id == ctx.tenant.id, Membership.role == "owner"))
        if ctx.role != "owner" or owners <= 1:
            raise AppError(409, "A tenant must keep at least one owner, and only owners can remove owners")
    db.delete(m)
    log(db, ctx, "member.removed", "membership", membership_id, user_id=str(m.user_id), role=m.role)
    db.commit()


def members(db: Session, ctx: Ctx) -> list[tuple[Membership, User]]:
    return list(db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                           .where(Membership.tenant_id == ctx.tenant.id).order_by(User.email)).all())


# ---------------------------------------------------------------- sites


def _public_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return False  # register domains, not raw IPs
    except ValueError:
        pass
    return "." in host and not host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa")) and host != "localhost"


def create_site(db: Session, ctx: Ctx, *, url: str, name: str = "", authorized: bool = False, profile: dict | None = None) -> Site:
    ctx.require("site.manage")
    _quota_lock(db, ctx.tenant.id)
    raw = url.strip()
    start = normalize_url(raw if "://" in raw else f"https://{raw}")
    host = urlsplit(start).hostname if start else None
    if not host or not _public_host(host):
        raise AppError(422, "Enter a public website address, e.g. https://example.com")
    if not authorized:
        raise AppError(422, "Confirm that you own this website or are authorised to audit it")
    count = db.scalar(select(func.count()).select_from(Site).where(Site.tenant_id == ctx.tenant.id))
    if count >= ctx.plan["sites"]:
        raise AppError(402, f"Your plan allows {ctx.plan['sites']} site(s)")
    domain = host.removeprefix("www.")
    if db.scalar(select(Site.id).where(Site.tenant_id == ctx.tenant.id, Site.domain == domain)):
        raise AppError(409, "This website is already in your workspace")
    origin = urlsplit(start)
    site = Site(tenant_id=ctx.tenant.id, domain=domain, start_url=f"{origin.scheme}://{origin.netloc}/", name=(name or domain)[:200],
                profile=profile or {}, verification_token=secrets.token_urlsafe(24), attested_by=ctx.user.id, attested_at=utcnow())
    db.add(site)
    db.flush()
    log(db, ctx, "site.created", "site", site.id, domain=domain, authorization_attested=True)
    db.commit()
    return site


def get_site(db: Session, ctx: Ctx, site_id) -> Site:
    site = db.scalar(select(Site).where(Site.id == site_id, Site.tenant_id == ctx.tenant.id))
    if site is None:
        raise AppError(404, "Not found")
    return site


def verify_site(db: Session, ctx: Ctx, site: Site, fetcher: Fetcher) -> str:
    """Ownership proof (CRL-001): token in /.well-known file or homepage meta tag. The final URL after
    redirects must still be on this site, so a redirect to an attacker-controlled page cannot verify it."""
    ctx.require("site.manage")
    hosts = scope_hosts(site.domain)
    method = None
    r = fetcher.follow(f"https://{site.domain}{VERIFY_PATH}", max_bytes=10_000)
    if r.status == 200 and urlsplit(r.url).hostname in hosts and site.verification_token in r.body.decode(errors="ignore"):
        method = "file"
    else:
        r = fetcher.follow(site.start_url)
        if r.status == 200 and r.is_html and urlsplit(r.url).hostname in hosts:
            if site.verification_token in parse.extract(r.body, r.url, r.headers, r.charset).get("verification_tokens", []):
                method = "meta"
    if method is None:
        log(db, ctx, "site.verification_failed", "site", site.id)
        db.commit()
        raise AppError(400, f"Token not found at https://{site.domain}{VERIFY_PATH} or in the homepage meta tag")
    site.verified_at, site.verified_method, site.verified_by = utcnow(), method, ctx.user.id
    log(db, ctx, "site.verified", "site", site.id, method=method)
    db.commit()
    return method


def update_schedule(db: Session, ctx: Ctx, site: Site, interval_days: int | None) -> None:
    ctx.require("site.manage")
    if interval_days is not None and not 1 <= interval_days <= 90:
        raise AppError(422, "Interval must be 1-90 days")
    site.crawl_interval_days = interval_days
    # Replace pending schedules instead of creating concurrent recurring chains.
    for old in db.scalars(select(Job).where(Job.tenant_id == site.tenant_id, Job.kind == "schedule_crawl",
                                            Job.state == "queued", Job.payload["site_id"].astext == str(site.id))):
        old.state = "cancelled"
    log(db, ctx, "site.schedule_changed", "site", site.id, interval_days=interval_days)
    if interval_days:
        enqueue(db, "schedule_crawl", {"site_id": str(site.id)}, tenant_id=site.tenant_id,
                key=f"schedule:{site.id}:{secrets.token_hex(8)}", run_after=utcnow() + timedelta(days=interval_days))
    db.commit()


def request_crawl(db: Session, tenant: Tenant, site: Site, *, actor: User | None, trigger: str = "manual", ip: str = "") -> CrawlRun:
    _quota_lock(db, tenant.id)
    if p := is_paused(db, tenant.id, site.id, "crawl"):
        raise AppError(423, f"Crawling is paused ({p.scope}): {p.reason}")
    plan = PLANS.get(tenant.plan, PLANS["free"])
    day_ago = utcnow() - timedelta(days=1)
    recent = db.scalar(select(func.count()).select_from(CrawlRun).where(CrawlRun.tenant_id == tenant.id, CrawlRun.created_at > day_ago))
    if recent >= plan["crawls_per_day"]:
        raise AppError(429, f"Your plan allows {plan['crawls_per_day']} crawls per day")
    s = get_settings()
    max_pages = plan["max_pages"] if site.verified_at else min(plan["max_pages"], UNVERIFIED_MAX_PAGES)
    from .integrations_models import Connection, MetricPoint
    seeds = []
    seen = set()
    for metric in db.scalars(select(MetricPoint).join(Connection, Connection.id == MetricPoint.connection_id).where(
            MetricPoint.tenant_id == tenant.id, MetricPoint.site_id == site.id, Connection.revoked_at.is_(None),
            MetricPoint.retrieved_at > utcnow() - timedelta(days=90)).order_by(MetricPoint.retrieved_at.desc()).limit(5000)):
        candidate = normalize_url(metric.dimensions.get("page", ""), site.start_url) if metric.dimensions.get("page") else None
        if candidate and urlsplit(candidate).hostname in scope_hosts(site.domain) and candidate not in seen:
            seen.add(candidate)
            seeds.append({"url": candidate, "source": f"connected:{metric.connection_id}",
                          "observed_at": metric.retrieved_at.isoformat()})
        if len(seeds) >= 1000:
            break
    run = CrawlRun(tenant_id=tenant.id, site_id=site.id, trigger=trigger, requested_by=actor.id if actor else None,
                   config={"max_pages": max_pages, "max_depth": 10, "delay": s.crawl_delay_s, "robots_token": s.robots_token,
                           "user_agent": s.user_agent, "verified": bool(site.verified_at),
                           "render_mode": site.profile.get("render_mode", "raw"), "seed_urls": seeds,
                           "audit_images": bool(site.profile.get("audit_images")),
                           "excluded_paths": site.profile.get("excluded_paths", [])[:20]})
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "A crawl is already queued or running for this site") from None
    enqueue(db, "crawl", {"run_id": str(run.id), "site_id": str(site.id)}, tenant_id=tenant.id, key=f"crawl:{run.id}")
    audit.record(db, tenant.id, "crawl.requested", actor_type="user" if actor else "service",
                 actor_id=actor.id if actor else "scheduler", object_type="crawl_run", object_id=run.id,
                 detail={"site_id": str(site.id), "max_pages": max_pages, "trigger": trigger}, ip=ip)
    db.commit()
    return run


def start_crawl(db: Session, ctx: Ctx, site: Site) -> CrawlRun:
    ctx.require("crawl.run")
    return request_crawl(db, ctx.tenant, site, actor=ctx.user, ip=ctx.ip)


# ---------------------------------------------------------------- kill switch


def is_paused(db: Session, tenant_id, site_id=None, kind: str | None = None) -> PauseSwitch | None:
    scope = or_(PauseSwitch.scope == "global",
                and_(PauseSwitch.scope == "tenant", PauseSwitch.tenant_id == tenant_id),
                and_(PauseSwitch.scope == "site", PauseSwitch.site_id == site_id) if site_id else false())
    return db.scalar(select(PauseSwitch).where(scope, or_(PauseSwitch.kind.is_(None), PauseSwitch.kind == kind))
                     .order_by(PauseSwitch.created_at).limit(1))


def set_pause(db: Session, ctx: Ctx, *, scope: str, reason: str, site_id=None, kind: str | None = None) -> PauseSwitch:
    if scope == "global":
        if not ctx.user.is_superadmin:
            raise AppError(403, "Only platform administrators can pause the whole platform")
    else:
        ctx.require("pause.manage")
    if scope not in ("global", "tenant", "site") or not reason.strip():
        raise AppError(422, "Choose a scope and give a reason")
    if scope == "site":
        get_site(db, ctx, site_id)
    p = PauseSwitch(scope=scope, tenant_id=None if scope == "global" else ctx.tenant.id, site_id=site_id if scope == "site" else None,
                    kind=kind or None, reason=reason.strip()[:500], created_by=ctx.user.id)
    db.add(p)
    db.flush()
    log(db, ctx, "pause.set", "pause", p.id, scope=scope, kind=kind, reason=p.reason, site_id=str(site_id) if site_id else None)
    db.commit()
    return p


def clear_pause(db: Session, ctx: Ctx, pause_id) -> None:
    p = db.get(PauseSwitch, pause_id)
    if p is None or (p.scope != "global" and p.tenant_id != ctx.tenant.id):
        raise AppError(404, "Not found")
    if p.scope == "global" and not ctx.user.is_superadmin:
        raise AppError(403, "Only platform administrators can lift a global pause")
    ctx.require("pause.manage")
    db.delete(p)
    log(db, ctx, "pause.cleared", "pause", pause_id, scope=p.scope, reason=p.reason)
    db.commit()


def pauses(db: Session, ctx: Ctx) -> list[PauseSwitch]:
    return list(db.scalars(select(PauseSwitch).where(or_(PauseSwitch.scope == "global", PauseSwitch.tenant_id == ctx.tenant.id))
                           .order_by(PauseSwitch.created_at.desc())))


# ---------------------------------------------------------------- findings triage


def set_finding_status(db: Session, ctx: Ctx, finding_id, status: str, reason: str) -> Finding:
    ctx.require("finding.triage")
    from .findings import TRIAGE_STATES

    if status not in TRIAGE_STATES:
        raise AppError(422, f"Status must be one of {', '.join(TRIAGE_STATES)}")
    if status in ("accepted_risk", "false_positive") and not reason.strip():
        raise AppError(422, "A reason is required for accepted risk and false positive decisions")
    f = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.tenant_id == ctx.tenant.id))
    if f is None:
        raise AppError(404, "Not found")
    before = f.status
    f.status, f.status_reason, f.status_by = status, reason.strip()[:2000] or None, ctx.user.id
    log(db, ctx, "finding.status_changed", "finding", f.id, rule_id=f.rule_id, before=before, after=status, reason=f.status_reason)
    db.commit()
    return f


# ---------------------------------------------------------------- export / delete

DATA_DICTIONARY = {
    "sites": "Websites in this workspace, onboarding profile, ownership verification and authorisation attestation.",
    "crawl_runs": "One read-only crawl: config, robots.txt observation, sitemap report, coverage stats, scorecard, diff.",
    "pages": "Per-URL evidence snapshot: fetch state, HTTP status, redirect location, extracted SEO fields (no raw HTML).",
    "findings": "Detected issues: rule id/version, severity, confidence, evidence records, priority with explanation, status.",
    "audit_events": "Append-only, hash-chained activity log (seq, prev_hash, hash).",
    "members": "Users with access and their roles.",
}


def _row(obj, skip: tuple[str, ...] = ()) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in skip}


def export_tenant(db: Session, ctx: Ctx) -> dict:
    ctx.require("tenant.export")
    from .logs import redact_text, sensitive_key

    def credential_hash(key):
        key = key.lower()
        private = ("verification", "unsubscribe", "password", "token", "session", "reset")
        return key.endswith("hash") and any(part in key for part in private)

    def export_copy(value, *, row_fields=False):
        if isinstance(value, dict):
            return {k: export_copy(v) for k, v in value.items()
                    if not credential_hash(str(k))
                    and (row_fields and k in {"state", "code"} or not sensitive_key(k, v))}
        if isinstance(value, (list, tuple)):
            return [export_copy(v) for v in value]
        if isinstance(value, str):
            return redact_text(value)
        return value

    tid = ctx.tenant.id
    run_ids = select(CrawlRun.id).where(CrawlRun.tenant_id == tid)
    out = {
        "exported_at": utcnow().isoformat(), "data_dictionary": DATA_DICTIONARY, "tenant": _row(ctx.tenant),
        "members": [{"email": u.email, "role": m.role, "since": m.created_at} for m, u in members(db, ctx)],
        "sites": [_row(s, ("verification_token",)) for s in db.scalars(select(Site).where(Site.tenant_id == tid))],
        "crawl_runs": [_row(r) for r in db.scalars(select(CrawlRun).where(CrawlRun.tenant_id == tid))],
        "pages": [_row(p, ("html_gz",)) for p in db.scalars(select(Page).where(Page.run_id.in_(run_ids)))],
        "findings": [_row(f) for f in db.scalars(select(Finding).where(Finding.tenant_id == tid))],
        "audit_events": [_row(e) for e in db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tid).order_by(AuditEvent.seq))],
    }
    from .models import Base
    for table in Base.metadata.sorted_tables:
        if table.name in out or "tenant_id" not in table.c or table.name in {"memberships", "oauth_states"}:
            continue
        columns = [c for c in table.c if not credential_hash(c.name)
                   and (c.name in {"state", "code"} or not sensitive_key(c.name))]
        rows = [dict(row) for row in db.execute(select(*columns).where(table.c.tenant_id == tid)).mappings()]
        out[table.name] = rows
        out["data_dictionary"] = {**out["data_dictionary"], table.name: "Tenant-scoped workflow records; credential fields excluded."}
    for name, value in out.items():
        if isinstance(value, list):
            out[name] = [export_copy(row, row_fields=True) for row in value]
        elif isinstance(value, dict):
            out[name] = export_copy(value, row_fields=True)
    out["export_security"] = {
        "sanitized": True,
        "credentials": ("Credential fields, authentication hashes and nested credential values are omitted; "
                        "sensitive URLs/text are redacted."),
        "audit_integrity": ("Original audit hash, prev_hash and sequence fields are preserved. "
                            "Sanitized audit copies cannot be used to recompute the original chain."),
        "scope": "Tenant-owned records only. Shared user authentication records and OAuth state are excluded.",
    }
    log(db, ctx, "tenant.exported", "tenant", tid)
    db.commit()
    return out


def delete_tenant(db: Session, ctx: Ctx, confirm_name: str) -> None:
    ctx.require("tenant.delete")
    if confirm_name.strip() != ctx.tenant.name:
        raise AppError(422, "Type the workspace name exactly to confirm deletion")
    tid, name = ctx.tenant.id, ctx.tenant.name
    db.execute(text("SELECT set_config('app.allow_audit_purge', 'on', true)"))
    db.execute(delete(Tenant).where(Tenant.id == tid))  # FK cascades remove every tenant-owned row
    audit.security_event(db, "tenant_deleted", user_id=ctx.user.id, ip=ctx.ip, detail={"tenant_id": str(tid), "name": name})
    db.commit()
