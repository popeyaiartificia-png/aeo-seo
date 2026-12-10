"""Evidence-based release review and tenant-scoped operational diagnostics."""
from __future__ import annotations

import json
import math
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, auth, logs, tenancy
from .deps import api_ctx, get_db
from .errors import AppError
from .execution_models import UsageEvent
from .integrations_models import Connection, SyncRun
from .intelligence_models import ModelInvocation
from .models import CrawlRun, Job, Membership, User
from .operations_models import AcceptanceRecord, OperationalIncident, SupportGrant, WorkerHeartbeat

router = APIRouter(prefix="/api/v1/t/{tenant_id}/operations", tags=["Operations and acceptance"])
REQUIREMENTS_PATH = Path(__file__).resolve().parents[1] / "docs/requirements.json"
if not REQUIREMENTS_PATH.is_file():
    REQUIREMENTS_PATH = Path(__file__).resolve().parent / "data/requirements.json"


def requirements():
    return json.loads(REQUIREMENTS_PATH.read_text(encoding="utf-8"))["items"]


def health_summary(db, ctx):
    ctx.require("audit.read")
    counts = dict(db.execute(select(Job.state, func.count()).where(Job.tenant_id == ctx.tenant.id).group_by(Job.state)).all())
    oldest = db.scalar(select(func.min(Job.created_at)).where(Job.tenant_id == ctx.tenant.id, Job.state == "queued"))
    beats = list(db.scalars(select(WorkerHeartbeat.seen_at)))
    summary = {"jobs": counts, "http": logs.http_snapshot() if ctx.user.is_superadmin else {"scope": "platform operator only"},
            "oldest_queued_at": oldest,
            "queue_age_seconds": max(0, (auth.utcnow() - oldest).total_seconds()) if oldest else 0,
            "worker_available": any(t > auth.utcnow() - timedelta(seconds=60) for t in beats),
            "open_incidents": db.scalar(select(func.count()).select_from(OperationalIncident).where(
                OperationalIncident.tenant_id == ctx.tenant.id, OperationalIncident.status != "resolved")),
            "observed_at": auth.utcnow(), "method": "PostgreSQL queue and worker heartbeats; no estimated provider data"}
    summary.update(operating_window(db, ctx))
    if ctx.user.is_superadmin:
        http = summary["http"]
        http["error_rate"] = http["errors"] / http["requests"] if http["requests"] else None
        http["error_rate_method"] = "HTTP 5xx responses / all responses in this web process since startup"
    return summary


def operating_window(db, ctx, *, days=1):
    """Combine local operational evidence without inventing provider quota or billed costs."""
    ctx.require("audit.read")
    if not 1 <= days <= 30:
        raise AppError(422, "Operational window must be between one and thirty days")
    now = auth.utcnow()
    since = now - timedelta(days=days)
    tenant_id = ctx.tenant.id
    grouped = db.execute(select(Job.kind, Job.state, func.count()).where(
        Job.tenant_id == tenant_id, Job.created_at >= since).group_by(Job.kind, Job.state)).all()
    kinds = {}
    for kind, state, count in grouped:
        kinds.setdefault(kind, {})[state] = count
    job_rows = []
    for kind, states in sorted(kinds.items()):
        failures = states.get("failed", 0) + states.get("dead_letter", 0)
        terminal = sum(states.get(state, 0) for state in ("succeeded", "partial", "failed", "dead_letter"))
        job_rows.append({"kind": kind, "counts": states, "failures": failures, "terminal_count": terminal,
                         "failure_rate": failures / terminal if terminal else None})
    crawl_states = dict(db.execute(select(CrawlRun.state, func.count()).where(
        CrawlRun.tenant_id == tenant_id, CrawlRun.created_at >= since).group_by(CrawlRun.state)).all())
    model_states = dict(db.execute(select(ModelInvocation.state, func.count()).where(
        ModelInvocation.tenant_id == tenant_id, ModelInvocation.created_at >= since).group_by(ModelInvocation.state)).all())
    model_totals = db.execute(select(func.sum(ModelInvocation.charged_cents), func.sum(ModelInvocation.reserved_cents),
        func.avg(ModelInvocation.elapsed_ms).filter(ModelInvocation.elapsed_ms > 0)).where(
            ModelInvocation.tenant_id == tenant_id, ModelInvocation.created_at >= since)).one()
    model_terminal = sum(count for state, count in model_states.items() if state not in {"reserved", "running"})
    costs = [{"source": source, "metric": metric, "recorded_usd": round(float(cost or 0), 6), "events": count}
        for source, metric, cost, count in db.execute(select(UsageEvent.source, UsageEvent.metric,
            func.sum(UsageEvent.cost_usd), func.count()).where(UsageEvent.tenant_id == tenant_id, UsageEvent.created_at >= since)
            .group_by(UsageEvent.source, UsageEvent.metric)).all()]
    sync_states = dict(db.execute(select(SyncRun.state, func.count()).where(
        SyncRun.tenant_id == tenant_id, SyncRun.created_at >= since).group_by(SyncRun.state)).all())
    connections = list(db.scalars(select(Connection).where(Connection.tenant_id == tenant_id)
                                  .order_by(Connection.created_at.desc()).limit(101)))
    # Latest recorded source report per displayed connection, including its original timestamp.
    latest = {row.connection_id: row for row in db.scalars(select(SyncRun).where(
        SyncRun.tenant_id == tenant_id, SyncRun.connection_id.in_([c.id for c in connections[:100]]))
        .distinct(SyncRun.connection_id).order_by(SyncRun.connection_id, SyncRun.created_at.desc()))} if connections else {}
    providers = []
    for connection in connections[:100]:
        run = latest.get(connection.id)
        quota = (run.source_metadata or {}).get("quota") if run else None
        quota_values = quota_numbers(quota)
        measured = bool(quota_values)
        providers.append({"connection_id": str(connection.id), "provider": connection.provider, "name": connection.name,
            "status": connection.status, "retry_after": connection.retry_after, "last_success_at": connection.last_success_at,
            "sync_state": run.state if run else "not_observed", "quota_state": "source_reported" if measured else "unavailable",
            "quota": quota_values if measured else None,
            "quota_note": logs.redact_text(quota[:300]) if isinstance(quota, str) else "",
            "quota_observed_at": (run.finished_at or run.created_at) if measured else None,
            "quota_stale": bool(run and (run.finished_at or run.created_at) < since) if measured else None})
    return {"window": {"start": since, "end": now, "basis": "Records created during this window; current connection health separately"},
        "jobs_by_kind": job_rows,
        "job_failure_method": "failed + dead_letter / succeeded + partial + failed + dead_letter; queued/running/cancelled excluded",
        "crawls": {"states": crawl_states, "failed": crawl_states.get("failed", 0), "partial": crawl_states.get("partial", 0)},
        "models": {"states": model_states, "failures": model_states.get("failed", 0), "terminal_count": model_terminal,
            "failure_rate": model_states.get("failed", 0) / model_terminal if model_terminal else None,
            "charged_cents": int(model_totals[0] or 0), "reserved_cents": int(model_totals[1] or 0),
            "average_observed_ms": round(float(model_totals[2]), 2) if model_totals[2] is not None else None,
            "cost_method": "Configured rate-card estimates, conservatively charged after uncertain attempts; not provider invoices",
            "failure_method": "Failed invocations / terminal invocations; abstention and needs-review are separate valid outcomes"},
        "cost_records": costs, "sync_states": sync_states, "providers": providers,
        "providers_truncated": len(connections) > 100,
        "monitoring_limitations": "No network requests. Quotas are last source reports, never inferred; absence is unavailable. "
            "Recorded usage and model charges overlap and must not be added together. "
            "Production log aggregation and alert delivery require setup."}


def quota_numbers(value, depth=0):
    """Retain bounded numeric source quota counters, never arbitrary metadata/credentials."""
    if not isinstance(value, dict) or depth > 3:
        return {}
    result = {}
    for key, item in list(value.items())[:30]:
        key = str(key)[:80]
        if isinstance(item, int | float) and not isinstance(item, bool) and math.isfinite(item):
            result[key] = item
        elif isinstance(item, dict) and (nested := quota_numbers(item, depth + 1)):
            result[key] = nested
    return result


def release_review(db, ctx):
    ctx.require("audit.read")
    records = list(db.scalars(select(AcceptanceRecord).where(AcceptanceRecord.tenant_id == ctx.tenant.id)))
    items = requirements()
    decisions = {}
    for record in records:
        decisions.setdefault(record.requirement_id, []).append(record.decision)
    accepted = {item["id"] for item in items if decisions.get(item["id"])
                and all(decision == "accepted" for decision in decisions[item["id"]])}
    return {"requirements": items, "accepted_count": len(accepted), "total": len(items),
            "open_p0": [r["id"] for r in items if r["priority"] == "P0" and r["id"] not in accepted],
            "records": [{"id": r.requirement_id, "decision": r.decision, "role": r.reviewer_role,
                         "evidence": r.evidence, "reviewer_id": r.reviewer_id, "reviewed_at": r.reviewed_at} for r in records],
            "note": "Accepted here means all recorded reviewer-role decisions agree; rejected/deferred decisions keep a requirement open. "
                    "This is not the repository release gate, which requires its own complete named-owner evidence."}


class ReviewIn(BaseModel):
    requirement_id: str = Field(max_length=30)
    decision: str = Field(pattern="^(accepted|rejected|deferred)$")
    evidence: str = Field(min_length=20, max_length=4000)
    reviewer_role: str = Field(pattern="^(engineering|qa|domain|product|security|operations)$")


def record_acceptance(db, ctx, body: ReviewIn):
    ctx.require("site.manage")
    if body.reviewer_role in {"product", "security", "operations"} and ctx.role not in {"owner", "admin"}:
        raise AppError(403, "An owner or administrator must record this acceptance")
    if body.requirement_id not in {r["id"] for r in requirements()}:
        raise AppError(422, "Unknown requirement")
    row = db.scalar(select(AcceptanceRecord).where(AcceptanceRecord.tenant_id == ctx.tenant.id,
                    AcceptanceRecord.requirement_id == body.requirement_id, AcceptanceRecord.reviewer_role == body.reviewer_role))
    if row is None:
        row = AcceptanceRecord(tenant_id=ctx.tenant.id, requirement_id=body.requirement_id, reviewer_role=body.reviewer_role)
        db.add(row)
    row.decision, row.evidence, row.reviewer_id, row.reviewed_at = body.decision, body.evidence, ctx.user.id, auth.utcnow()
    audit.record(db, ctx.tenant.id, "acceptance.reviewed", actor_id=ctx.user.id,
                 object_type="requirement", object_id=body.requirement_id, detail=body.model_dump())
    db.commit()
    return {"recorded": True, "requirement_id": body.requirement_id}


class IncidentIn(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    severity: str = Field(pattern="^P[012]$")
    impact: str = Field(min_length=10, max_length=5000)


def create_incident(db, ctx, body: IncidentIn):
    ctx.require("pause.manage")
    incident = OperationalIncident(tenant_id=ctx.tenant.id, **body.model_dump(), owner_id=ctx.user.id,
                                  timeline=[{"at": auth.utcnow().isoformat(), "event": "opened", "actor": str(ctx.user.id)}])
    db.add(incident)
    db.flush()
    audit.record(db, ctx.tenant.id, "incident.opened", actor_id=ctx.user.id, object_id=incident.id,
                 detail={"severity": incident.severity, "title": incident.title})
    if body.severity == "P0":
        tenancy.set_pause(db, ctx, scope="tenant", reason=f"Incident: {body.title}")
    from .execution import notify_member
    for recipient in db.scalars(select(Membership.user_id).where(Membership.tenant_id == ctx.tenant.id,
                                                                Membership.role.in_(("owner", "admin", "specialist")))):
        notify_member(db, ctx, recipient, "incident", f"{body.severity} incident: {body.title}",
                      {"incident_id": str(incident.id), "severity": body.severity}, f"incident:{incident.id}")
    db.commit()
    return {"id": incident.id, "status": incident.status}


class ResolutionIn(BaseModel):
    resolution: str = Field(min_length=20, max_length=5000)


@router.post("/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: UUID, body: ResolutionIn, ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("pause.manage")
    row = db.scalar(select(OperationalIncident).where(OperationalIncident.tenant_id == ctx.tenant.id,
                                                     OperationalIncident.id == incident_id))
    if not row:
        raise AppError(404, "Incident not found")
    row.status, row.resolution, row.resolved_at = "resolved", body.resolution, auth.utcnow()
    row.timeline = [*row.timeline, {"event": "resolved", "at": row.resolved_at.isoformat(), "actor": str(ctx.user.id)}]
    audit.record(db, ctx.tenant.id, "incident.resolved", actor_id=ctx.user.id, object_id=row.id,
                 detail={"resolution": body.resolution, "pause": "Lift the incident pause explicitly after recovery validation"})
    db.commit()
    return {"status": "resolved", "pause_requires_explicit_review": True}


class SupportIn(BaseModel):
    user_id: UUID
    reason: str = Field(min_length=10, max_length=1000)
    minutes: int = Field(default=30, ge=1, le=60)


@router.post("/support")
def grant_support(body: SupportIn, ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    if ctx.role != "owner":
        raise AppError(403, "Only workspace owners can grant support access")
    user = db.get(User, body.user_id)
    if user is None or not user.is_superadmin or user.disabled_at:
        raise AppError(422, "Choose an active platform support administrator")
    grant = SupportGrant(tenant_id=ctx.tenant.id, user_id=user.id, granted_by=ctx.user.id, reason=body.reason,
                         expires_at=auth.utcnow() + timedelta(minutes=body.minutes))
    db.add(grant)
    db.flush()
    audit.record(db, ctx.tenant.id, "support.granted", actor_id=ctx.user.id, object_id=grant.id,
                 detail={"support_user": str(user.id), "reason": body.reason, "expires_at": grant.expires_at})
    db.commit()
    return {"id": grant.id, "expires_at": grant.expires_at, "access": "read_only"}


@router.delete("/support/{grant_id}")
def revoke_support(grant_id: UUID, ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    if ctx.role != "owner":
        raise AppError(403, "Only workspace owners can revoke support access")
    row = db.scalar(select(SupportGrant).where(SupportGrant.tenant_id == ctx.tenant.id, SupportGrant.id == grant_id))
    if not row:
        raise AppError(404, "Support grant not found")
    row.revoked_at = auth.utcnow()
    audit.record(db, ctx.tenant.id, "support.revoked", actor_id=ctx.user.id, object_id=row.id)
    db.commit()
    return {"revoked": True}


@router.get("/health")
def health(ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    return health_summary(db, ctx)


@router.get("/readiness")
def readiness(ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    return release_review(db, ctx)


@router.post("/readiness")
def accept(body: ReviewIn, ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    return record_acceptance(db, ctx, body)


@router.post("/incidents")
def incident(body: IncidentIn, ctx=Depends(api_ctx), db: Session = Depends(get_db)):
    return create_incident(db, ctx, body)
