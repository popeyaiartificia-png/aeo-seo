"""Relational system of record.

Control-plane tables (tenants, users, memberships, sessions, password_resets, security_events, jobs,
pause_switches) are filtered by application code. Tenant tables (sites, crawl_runs, pages, findings,
audit_events) are additionally protected by Postgres row-level security - see migrations/versions/0001.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONB, list: JSONB, datetime: DateTime(timezone=True)}


def _pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created():
    return mapped_column(server_default=func.now())


def _tenant():
    return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


def _user_ref():
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


# ---------------------------------------------------------------- control plane


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(30), default="free")
    status: Mapped[str] = mapped_column(String(20), default="active")
    branding: Mapped[dict] = mapped_column(default=dict)
    directory: Mapped[dict] = mapped_column(default=dict)  # opt-in public directory profile (empty = not listed)
    partner_code: Mapped[str | None] = mapped_column(String(40), unique=True)
    referred_by: Mapped[str | None] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    is_superadmin: Mapped[bool] = mapped_column(default=False)
    totp_secret_enc: Mapped[str | None] = mapped_column(String(500))
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    totp_last_step: Mapped[int] = mapped_column(BigInteger, default=0)
    disabled_at: Mapped[datetime | None]
    locale: Mapped[str] = mapped_column(String(10), default="en")
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    mfa_pending: Mapped[bool] = mapped_column(default=False)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class SecurityEvent(Base):
    """Platform-level security log (logins, resets, signups). Never shown to tenants."""

    __tablename__ = "security_events"
    __table_args__ = (Index("ix_security_events_action_created", "action", "created_at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    user_id: Mapped[uuid.UUID | None] = _user_ref()
    ip: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class Job(Base):
    """Durable job queue (claimed with FOR UPDATE SKIP LOCKED). States: queued, running, succeeded,
    partial, failed, cancelled, dead_letter."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_claim", "state", "run_after"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(default=dict)
    state: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    run_after: Mapped[datetime] = _created()
    locked_by: Mapped[str | None] = mapped_column(String(100))
    locked_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    history: Mapped[list] = mapped_column(default=list)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None]


class PauseSwitch(Base):
    """Kill switch. scope: global | tenant | site. kind (optional) limits it to one workflow, e.g. 'crawl'."""

    __tablename__ = "pause_switches"
    id: Mapped[uuid.UUID] = _pk()
    scope: Mapped[str] = mapped_column(String(10))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    kind: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- tenant data (RLS)


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("tenant_id", "domain"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    domain: Mapped[str] = mapped_column(String(253))
    start_url: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(200))
    profile: Mapped[dict] = mapped_column(default=dict)
    verification_token: Mapped[str] = mapped_column(String(64))
    verified_at: Mapped[datetime | None]
    verified_method: Mapped[str | None] = mapped_column(String(20))
    verified_by: Mapped[uuid.UUID | None] = _user_ref()
    attested_by: Mapped[uuid.UUID | None] = _user_ref()
    attested_at: Mapped[datetime | None]
    crawl_interval_days: Mapped[int | None]
    created_at: Mapped[datetime] = _created()


class CrawlRun(Base):
    __tablename__ = "crawl_runs"
    __table_args__ = (
        Index("uq_crawl_runs_active", "site_id", unique=True, postgresql_where=text("state IN ('queued', 'running')")),
    )
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    state: Mapped[str] = mapped_column(String(20), default="queued")
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    requested_by: Mapped[uuid.UUID | None] = _user_ref()
    config: Mapped[dict] = mapped_column(default=dict)
    stats: Mapped[dict] = mapped_column(default=dict)
    robots: Mapped[dict] = mapped_column(default=dict)
    sitemaps: Mapped[dict] = mapped_column(default=dict)
    scorecard: Mapped[dict] = mapped_column(default=dict)
    rules_version: Mapped[str] = mapped_column(String(40), default="")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class Page(Base):
    """One fetched (or deliberately skipped) URL in one crawl run: the evidence snapshot."""

    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("run_id", "url"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("crawl_runs.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    fetch_state: Mapped[str] = mapped_column(String(20))  # fetched | blocked_robots | blocked_unsafe | failed
    status_code: Mapped[int | None]
    location: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str | None] = mapped_column(String(200))
    elapsed_ms: Mapped[int | None]
    depth: Mapped[int | None]
    sources: Mapped[list] = mapped_column(default=list)
    headers: Mapped[dict] = mapped_column(default=dict)
    data: Mapped[dict] = mapped_column(default=dict)
    html_gz: Mapped[bytes | None] = mapped_column(LargeBinary)
    error: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = _created()


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("site_id", "fingerprint"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    rule_id: Mapped[str] = mapped_column(String(30))
    rule_version: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(30))
    severity: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[float]
    title: Mapped[str] = mapped_column(String(300))
    target: Mapped[str] = mapped_column(Text)
    affected_urls: Mapped[list] = mapped_column(default=list)
    evidence: Mapped[list] = mapped_column(default=list)
    observation: Mapped[str] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(Text)
    validation_method: Mapped[str] = mapped_column(Text)
    fix_risk: Mapped[str] = mapped_column(String(10))
    effort: Mapped[str] = mapped_column(String(10))
    priority: Mapped[float] = mapped_column(default=0.0)
    score_explanation: Mapped[list] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(20), default="open")
    status_reason: Mapped[str | None] = mapped_column(Text)
    status_by: Mapped[uuid.UUID | None] = _user_ref()
    first_seen_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crawl_runs.id", ondelete="SET NULL"))
    last_seen_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crawl_runs.id", ondelete="SET NULL"))
    resolved_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crawl_runs.id", ondelete="SET NULL"))
    occurrences: Mapped[int] = mapped_column(default=1)
    regressions: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AuditEvent(Base):
    """Append-only (DB trigger) and hash-chained per tenant (tamper-evident)."""

    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("tenant_id", "seq"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    seq: Mapped[int] = mapped_column(BigInteger)
    actor_type: Mapped[str] = mapped_column(String(10))  # user | service
    actor_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(30), default="")
    object_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict] = mapped_column(default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")
    request_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime]
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


# Load the bounded domain models into the same metadata for migrations, exports and RLS.
from . import execution_models, integrations_models, intelligence_models, operations_models  # noqa: E402,F401
