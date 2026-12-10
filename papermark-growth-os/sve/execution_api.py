"""Typed HTTP contracts for change safety, consent, service delivery and billing."""

from __future__ import annotations

import gzip
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import execution as service
from . import tenancy
from .deps import api_ctx, client_ip, get_db
from .errors import AppError
from .execution_models import (
    BillingEvent,
    ChangeProposal,
    Delivery,
    ExecutionPolicy,
    Lead,
    LeadPolicy,
    ServiceNote,
    ServiceTask,
    Subscription,
)
from .models import Page

router = APIRouter(prefix="/api/v1", tags=["execution and service delivery"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PolicyIn(Input):
    mode: Literal["read_only", "recommendation_only", "approval_required", "limited_auto"] = "read_only"
    enabled: bool = False
    environment: Literal["staging", "production"] = "staging"
    allowed_actions: list[str] = Field(default_factory=list, max_length=10)
    allowed_resource_ids: list[int] = Field(default_factory=list, max_length=1000)
    allowed_path_prefixes: list[str] = Field(default_factory=list, max_length=50)
    max_changes_per_day: int = Field(default=3, ge=1, le=100)
    canary_size: int = Field(default=1, ge=1, le=10)
    window_start_hour_utc: int = Field(default=0, ge=0, le=23)
    window_end_hour_utc: int = Field(default=24, ge=1, le=24)
    pilot_evidence: dict = Field(default_factory=dict)


class ProposalIn(Input):
    site_id: UUID
    connection_id: UUID
    action: Literal["create_draft", "update_draft", "publish", "update_published", "schema_deploy", "redirect_change",
                    "robots_change", "delete_page", "profile_change"]
    resource_type: Literal["posts", "pages"] = "posts"
    resource_id: int | None = Field(default=None, ge=1)
    title: str = Field(min_length=1, max_length=200)
    rationale: str = Field(min_length=1, max_length=5000)
    evidence: list[dict] = Field(min_length=1, max_length=100)
    proposed: dict
    idempotency_key: str = Field(min_length=1, max_length=150)
    batch_id: str | None = Field(default=None, max_length=100)
    canary: bool = True


class ReasonIn(Input):
    reason: str = Field(min_length=1, max_length=2000)


class LeadPolicyIn(Input):
    capture_enabled: bool = False
    permitted_sources: list[str] = Field(default_factory=list, max_length=30)
    purpose: str = Field(default="", max_length=2000)
    privacy_notice_url: str = Field(default="", max_length=2000)
    sender_identity: str = Field(default="", max_length=320)
    jurisdiction_policy: str = Field(default="", max_length=3000)
    max_contacts_per_30_days: int = Field(default=1, ge=1, le=4)
    retention_days: int = Field(default=90, ge=7, le=730)
    crm_connection_id: UUID | None = None
    crm_fields: list[str] = Field(default_factory=lambda: ["email", "name", "company", "website", "status"], max_length=8)


class CaptureIn(Input):
    email: str = Field(max_length=320)
    name: str = Field(default="", max_length=200)
    company: str = Field(default="", max_length=200)
    website: str = Field(max_length=2000)
    goal: str = Field(default="", max_length=2000)
    source: str = Field(max_length=200)
    source_url: str = Field(max_length=2000)
    consent: bool
    notice_version: str = Field(min_length=1, max_length=100)
    contact_opt_in: bool = False
    audit_authorized: bool = False
    honeypot: str = Field(default="", max_length=100)


class RouteLeadIn(Input):
    owner_id: UUID | None = None


class OutreachIn(Input):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10_000)
    approval_reason: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(min_length=1, max_length=100)


class AttributionIn(Input):
    event: Literal["audit_signup", "booked_call", "sale"]
    relation: Literal["sourced", "influenced", "unknown"]
    source: str = Field(default="", max_length=1000)
    occurred_at: datetime
    evidence: list[dict] = Field(default_factory=list, max_length=20)


class TaskIn(Input):
    title: str = Field(min_length=1, max_length=250)
    description: str = Field(default="", max_length=10_000)
    kind: str = Field(default="review", max_length=30)
    site_id: UUID | None = None
    owner_id: UUID | None = None
    due_at: datetime | None = None
    priority: Literal["critical", "high", "normal", "low"] = "normal"
    evidence: list[dict] = Field(default_factory=list, max_length=100)
    dependencies: list[UUID] = Field(default_factory=list, max_length=50)
    acceptance_criteria: str = Field(default="", max_length=5000)
    source_key: str | None = Field(default=None, max_length=200)


class TaskStatusIn(Input):
    status: Literal["open", "in_progress", "blocked", "awaiting_review", "completed", "cancelled"]
    evidence: list[dict] = Field(default_factory=list, max_length=100)


class NoteIn(Input):
    text: str = Field(min_length=1, max_length=10_000)
    kind: Literal["comment", "decision", "approval", "risk", "next_step", "meeting"] = "comment"
    client_visible: bool = False


class PreferencesIn(Input):
    email_enabled: bool = False
    events: list[str] = Field(default_factory=list, max_length=10)
    digest: Literal["off", "daily", "weekly"] = "weekly"


class CheckoutIn(Input):
    plan: Literal["pro", "managed"]
    idempotency_key: str = Field(min_length=1, max_length=100)


def out(row, *, exclude=()):
    if row is None:
        return None
    return {col.name: getattr(row, col.name) for col in row.__table__.columns if col.name not in exclude}


def lead_out(row):
    return out(row, exclude=("email_hash", "verification_hash", "unsubscribe_hash", "ip_hash"))


def delivery_out(row):
    return out(row, exclude=("payload",))


@router.get("/t/{tenant_id}/execution/policies")
def policies(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [out(p) for p in db.scalars(select(ExecutionPolicy).where(ExecutionPolicy.tenant_id == ctx.tenant.id))]


@router.put("/t/{tenant_id}/sites/{site_id}/execution-policy")
def policy_save(site_id: UUID, body: PolicyIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.save_policy(db, ctx, site_id, body.model_dump()))


@router.get("/t/{tenant_id}/changes")
def changes(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), limit: int = Query(100, ge=1, le=500)):
    return [out(p) for p in db.scalars(select(ChangeProposal).where(ChangeProposal.tenant_id == ctx.tenant.id)
                                      .order_by(ChangeProposal.created_at.desc()).limit(limit))]


@router.post("/t/{tenant_id}/changes", status_code=201)
def propose(body: ProposalIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.propose_change(db, ctx, **body.model_dump()))


@router.get("/t/{tenant_id}/changes/{proposal_id}")
def change_detail(proposal_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.scoped(db, ctx, ChangeProposal, proposal_id))


@router.post("/t/{tenant_id}/changes/{proposal_id}/preview")
def preview(proposal_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.preview_change(db, ctx, proposal_id))


@router.post("/t/{tenant_id}/changes/{proposal_id}/approve")
def approve(proposal_id: UUID, body: ReasonIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.approve_change(db, ctx, proposal_id, body.reason))


@router.post("/t/{tenant_id}/changes/{proposal_id}/queue", status_code=202)
def queue(proposal_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.queue_change(db, ctx, proposal_id))


@router.post("/t/{tenant_id}/changes/{proposal_id}/cancel")
def cancel(proposal_id: UUID, body: ReasonIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    p = service.scoped(db, ctx, ChangeProposal, proposal_id, lock=True)
    service.transition(p, "cancelled", body.reason)
    service._log(db, ctx, "change.cancelled", p, reason=body.reason)
    db.commit()
    return out(p)


@router.post("/t/{tenant_id}/changes/{proposal_id}/rollback")
def rollback(proposal_id: UUID, body: ReasonIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.rollback_change(db, ctx, proposal_id, body.reason))


@router.get("/t/{tenant_id}/lead-policy")
def lead_policy(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    return out(db.get(LeadPolicy, ctx.tenant.id))


@router.put("/t/{tenant_id}/lead-policy")
def lead_policy_save(body: LeadPolicyIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.save_lead_policy(db, ctx, body.model_dump()))


@router.post("/public/leads/{tenant_id}", status_code=202)
def public_capture(tenant_id: UUID, body: CaptureIn, request: Request, db: Session = Depends(get_db)):
    return service.capture_lead(db, tenant_id, body.model_dump(exclude={"honeypot"}), ip=client_ip(request), honeypot=body.honeypot)


@router.get("/public/leads/{tenant_id}/verify")
def public_verify(tenant_id: UUID, token: str = Query(min_length=20, max_length=100), db: Session = Depends(get_db)):
    return service.verify_lead(db, tenant_id, token)


@router.get("/public/leads/{tenant_id}/unsubscribe")
def public_unsubscribe(tenant_id: UUID, token: str = Query(min_length=20, max_length=100), db: Session = Depends(get_db)):
    return service.unsubscribe_lead(db, tenant_id, token)


@router.get("/t/{tenant_id}/leads")
def leads(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), limit: int = Query(100, ge=1, le=500)):
    ctx.require("site.manage")
    return [lead_out(row) for row in db.scalars(select(Lead).where(Lead.tenant_id == ctx.tenant.id)
                                                .order_by(Lead.created_at.desc()).limit(limit))]


@router.post("/t/{tenant_id}/leads/{lead_id}/audit", status_code=202)
def lead_audit(lead_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.lead_audit(db, ctx, lead_id))


@router.post("/t/{tenant_id}/leads/{lead_id}/route", status_code=202)
def route_lead(lead_id: UUID, body: RouteLeadIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return delivery_out(service.route_lead(db, ctx, lead_id, owner_id=body.owner_id))


@router.post("/t/{tenant_id}/leads/{lead_id}/outreach", status_code=202)
def outreach(lead_id: UUID, body: OutreachIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return delivery_out(service.queue_outreach(db, ctx, lead_id, **body.model_dump()))


@router.get("/t/{tenant_id}/leads/{lead_id}/report")
def lead_report(lead_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.lead_report(db, ctx, lead_id)


@router.post("/t/{tenant_id}/leads/{lead_id}/suppress")
def suppress(lead_id: UUID, body: ReasonIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.suppress_lead(db, ctx, lead_id, body.reason)


@router.delete("/t/{tenant_id}/leads/{lead_id}")
def delete_lead(lead_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.suppress_lead(db, ctx, lead_id, "deletion_requested", purge=True)


@router.post("/t/{tenant_id}/leads/{lead_id}/attribution")
def attribution(lead_id: UUID, body: AttributionIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return lead_out(service.attribute_lead(db, ctx, lead_id, **body.model_dump()))


@router.get("/t/{tenant_id}/pages/{page_id}/conversion-paths")
def conversion_paths(page_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    page = service.scoped(db, ctx, Page, page_id)
    if not page.html_gz:
        raise AppError(409, "Raw HTML is unavailable or its retention window expired")
    return service.inspect_conversion_paths(gzip.decompress(page.html_gz).decode("utf-8", errors="replace"), page.url)


@router.get("/t/{tenant_id}/deliveries")
def deliveries(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    return [delivery_out(row) for row in db.scalars(select(Delivery).where(Delivery.tenant_id == ctx.tenant.id)
                                                    .order_by(Delivery.created_at.desc()).limit(200))]


@router.post("/t/{tenant_id}/deliveries/{delivery_id}/retry", status_code=202)
def retry_delivery(delivery_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    row = service.scoped(db, ctx, Delivery, delivery_id, lock=True)
    if row.state not in {"blocked_configuration", "dead_letter"}:
        raise AppError(409, "Only a blocked or explicitly failed delivery can be retried; uncertain sends require reconciliation")
    row.state, row.run_after = "queued", service.now()
    row.max_attempts = row.attempts + 3
    service.jobs.enqueue(db, "deliver_outbox", {"delivery_id": str(row.id)}, tenant_id=ctx.tenant.id,
                         key=f"delivery:{row.id}:manual:{row.max_attempts}")
    service._log(db, ctx, "delivery.retry_requested", row)
    db.commit()
    return delivery_out(row)


@router.get("/t/{tenant_id}/service-tasks")
def tasks(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [{**out(task), "sla": service.task_sla(task)} for task in db.scalars(select(ServiceTask)
            .where(ServiceTask.tenant_id == ctx.tenant.id).order_by(ServiceTask.created_at.desc()).limit(200))]


@router.post("/t/{tenant_id}/service-tasks", status_code=201)
def create_task(body: TaskIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.create_task(db, ctx, **body.model_dump()))


@router.patch("/t/{tenant_id}/service-tasks/{task_id}")
def update_task(task_id: UUID, body: TaskStatusIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.update_task(db, ctx, task_id, **body.model_dump()))


@router.get("/t/{tenant_id}/service-tasks/{task_id}/notes")
def notes(task_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service.scoped(db, ctx, ServiceTask, task_id)
    query = select(ServiceNote).where(ServiceNote.tenant_id == ctx.tenant.id, ServiceNote.task_id == task_id)
    if ctx.role in {"editor", "viewer"}:
        query = query.where(ServiceNote.client_visible.is_(True))
    return [out(note) for note in db.scalars(query.order_by(ServiceNote.created_at))]


@router.post("/t/{tenant_id}/service-tasks/{task_id}/notes", status_code=201)
def add_note(task_id: UUID, body: NoteIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.add_note(db, ctx, task_id, **body.model_dump()))


@router.put("/t/{tenant_id}/notification-preferences")
def preferences(body: PreferencesIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return out(service.set_notification_preferences(db, ctx, **body.model_dump()))


@router.get("/t/{tenant_id}/notifications")
def notifications(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    rows = db.scalars(select(Delivery).where(Delivery.tenant_id == ctx.tenant.id, Delivery.kind == "notification",
                                            Delivery.payload["recipient_id"].astext == str(ctx.user.id))
                      .order_by(Delivery.created_at.desc()).limit(100))
    return [{"id": row.id, "created_at": row.created_at, **row.payload} for row in rows]


@router.get("/t/{tenant_id}/progress")
def progress(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.progress_summary(db, ctx)


@router.get("/t/{tenant_id}/usage")
def usage(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    return service.usage_summary(db, ctx)


@router.get("/t/{tenant_id}/subscription")
def subscription(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    return {"subscription": out(db.get(Subscription, ctx.tenant.id)), "effective_plan": ctx.tenant.plan,
            "plans": service.SERVICE_PLANS, "service_note": service.OUTCOME_NOTE,
            "billing_configured": bool(service._billing_config()[0] and service._billing_config()[1])}


@router.get("/t/{tenant_id}/billing-events")
def billing_events(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    service._owner(ctx)
    return [out(row) for row in db.scalars(select(BillingEvent).where(BillingEvent.tenant_id == ctx.tenant.id)
                                          .order_by(BillingEvent.created_at.desc()).limit(100))]


@router.post("/t/{tenant_id}/checkout")
def checkout(body: CheckoutIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.create_checkout(db, ctx, body.plan, idempotency_key=body.idempotency_key)


@router.post("/t/{tenant_id}/billing-portal")
def portal(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.billing_portal(db, ctx)


@router.post("/t/{tenant_id}/subscription/reconcile")
def reconcile_subscription(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return service.reconcile_subscription(db, ctx)


@router.post("/billing/stripe/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    return service.handle_billing_webhook(db, body, request.headers.get("stripe-signature", ""))
