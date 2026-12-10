"""Tenant-owned execution, lead, service and subscription records.

All tables in TENANT_TABLES require forced PostgreSQL RLS in the deployment migration.
External writes are authorized by a site policy and an independently approved immutable
proposal digest, never by the presence of credentials alone.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, _created, _pk, _tenant, _user_ref


class ExecutionPolicy(Base):
    __tablename__ = "execution_policies"
    __table_args__ = (UniqueConstraint("tenant_id", "site_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(30), default="read_only")
    enabled: Mapped[bool] = mapped_column(default=False)
    environment: Mapped[str] = mapped_column(String(20), default="staging")
    allowed_actions: Mapped[list] = mapped_column(default=list)
    allowed_resource_ids: Mapped[list] = mapped_column(default=list)
    allowed_path_prefixes: Mapped[list] = mapped_column(default=list)
    max_changes_per_day: Mapped[int] = mapped_column(default=3)
    canary_size: Mapped[int] = mapped_column(default=1)
    window_start_hour_utc: Mapped[int] = mapped_column(default=0)
    window_end_hour_utc: Mapped[int] = mapped_column(default=24)
    verification_required: Mapped[bool] = mapped_column(default=True)
    pilot_evidence: Mapped[dict] = mapped_column(default=dict)
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[uuid.UUID | None] = _user_ref()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class ChangeProposal(Base):
    __tablename__ = "change_proposals"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key"), Index("ix_changes_queue", "tenant_id", "state"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(index=True)
    author_id: Mapped[uuid.UUID | None] = _user_ref()
    approver_id: Mapped[uuid.UUID | None] = _user_ref()
    action: Mapped[str] = mapped_column(String(40))
    risk: Mapped[str] = mapped_column(String(10))
    state: Mapped[str] = mapped_column(String(30), default="proposed")
    resource_type: Mapped[str] = mapped_column(String(20), default="posts")
    resource_id: Mapped[int | None]
    target_url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(default=list)
    proposed: Mapped[dict] = mapped_column(default=dict)
    before_snapshot: Mapped[dict] = mapped_column(default=dict)
    after_snapshot: Mapped[dict] = mapped_column(default=dict)
    diff: Mapped[str] = mapped_column(Text, default="")
    validations: Mapped[list] = mapped_column(default=list)
    postchecks: Mapped[list] = mapped_column(default=list)
    approval_digest: Mapped[str | None] = mapped_column(String(64))
    approval_reason: Mapped[str | None] = mapped_column(Text)
    policy_version: Mapped[int | None]
    batch_id: Mapped[str | None] = mapped_column(String(100), index=True)
    canary: Mapped[bool] = mapped_column(default=True)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    history: Mapped[list] = mapped_column(default=list)
    created_at: Mapped[datetime] = _created()
    approved_at: Mapped[datetime | None]
    executed_at: Mapped[datetime | None]
    verified_at: Mapped[datetime | None]
    rolled_back_at: Mapped[datetime | None]


class LeadPolicy(Base):
    __tablename__ = "lead_policies"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    capture_enabled: Mapped[bool] = mapped_column(default=False)
    permitted_sources: Mapped[list] = mapped_column(default=list)
    purpose: Mapped[str] = mapped_column(Text, default="")
    privacy_notice_url: Mapped[str] = mapped_column(Text, default="")
    sender_identity: Mapped[str] = mapped_column(String(320), default="")
    jurisdiction_policy: Mapped[str] = mapped_column(Text, default="")
    max_contacts_per_30_days: Mapped[int] = mapped_column(default=1)
    retention_days: Mapped[int] = mapped_column(default=90)
    crm_connection_id: Mapped[uuid.UUID | None]
    crm_fields: Mapped[list] = mapped_column(default=lambda: ["email", "name", "company", "website", "status"])
    approved_by: Mapped[uuid.UUID | None] = _user_ref()
    approved_at: Mapped[datetime | None]


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (UniqueConstraint("tenant_id", "email_hash"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    email: Mapped[str] = mapped_column(String(320))
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    company: Mapped[str] = mapped_column(String(200), default="")
    website: Mapped[str] = mapped_column(Text, default="")
    goal: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str] = mapped_column(Text)
    collection_purpose: Mapped[str] = mapped_column(Text)
    consent: Mapped[dict] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(30), default="pending_verification")
    confidence: Mapped[float] = mapped_column(default=1.0)
    score: Mapped[float] = mapped_column(default=0.0)
    score_explanation: Mapped[list] = mapped_column(default=list)
    owner_id: Mapped[uuid.UUID | None] = _user_ref()
    verification_hash: Mapped[str | None] = mapped_column(String(64))
    verification_expires_at: Mapped[datetime | None]
    unsubscribe_hash: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime | None]
    audit_site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"))
    attribution: Mapped[list] = mapped_column(default=list)
    external_ids: Mapped[dict] = mapped_column(default=dict)
    ip_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Suppression(Base):
    __tablename__ = "lead_suppressions"
    __table_args__ = (UniqueConstraint("tenant_id", "email_hash"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class Delivery(Base):
    __tablename__ = "delivery_outbox"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key"), Index("ix_delivery_due", "state", "run_after"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    state: Mapped[str] = mapped_column(String(30), default="queued")
    payload: Mapped[dict] = mapped_column(default=dict)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    run_after: Mapped[datetime] = _created()
    last_error: Mapped[str | None] = mapped_column(Text)
    response: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None]


class ServiceTask(Base):
    __tablename__ = "service_tasks"
    __table_args__ = (UniqueConstraint("tenant_id", "source_key"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(30), default="review")
    status: Mapped[str] = mapped_column(String(30), default="open")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    owner_id: Mapped[uuid.UUID | None] = _user_ref()
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    due_at: Mapped[datetime | None]
    acknowledged_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    evidence: Mapped[list] = mapped_column(default=list)
    dependencies: Mapped[list] = mapped_column(default=list)
    acceptance_criteria: Mapped[str] = mapped_column(Text, default="")
    source_key: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class ServiceNote(Base):
    __tablename__ = "service_notes"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("service_tasks.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = _user_ref()
    kind: Mapped[str] = mapped_column(String(20), default="comment")
    text: Mapped[str] = mapped_column(Text)
    client_visible: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created()


class Subscription(Base):
    __tablename__ = "subscriptions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(30), default="unconfigured")
    provider_customer_id: Mapped[str | None] = mapped_column(String(200), index=True)
    provider_subscription_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    plan: Mapped[str] = mapped_column(String(30), default="free")
    status: Mapped[str] = mapped_column(String(30), default="free")
    current_period_end: Mapped[datetime | None]
    trial_end: Mapped[datetime | None]
    grace_until: Mapped[datetime | None]
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False)
    last_event_created: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class BillingEvent(Base):
    __tablename__ = "billing_events"
    __table_args__ = (UniqueConstraint("tenant_id", "provider_event_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    provider_event_id: Mapped[str] = mapped_column(String(200))
    event_type: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    metric: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[float]
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    source: Mapped[str] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    email_enabled: Mapped[bool] = mapped_column(default=False)
    events: Mapped[list] = mapped_column(default=lambda: ["task_assigned", "approval_required", "incident"])
    digest: Mapped[str] = mapped_column(String(10), default="weekly")


TENANT_TABLES = (
    "execution_policies", "change_proposals", "lead_policies", "leads", "lead_suppressions", "delivery_outbox",
    "service_tasks", "service_notes", "subscriptions", "billing_events", "usage_events", "notification_preferences",
)
