"""Browser workflows for approvals, managed delivery, progress and operations."""
from __future__ import annotations

import os
import secrets
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import execution, execution_api, operations, tenancy, web
from .config import get_settings
from .deps import check_csrf, get_db, web_ctx
from .errors import AppError
from .execution_models import (
    ChangeProposal,
    Delivery,
    ExecutionPolicy,
    Lead,
    LeadPolicy,
    NotificationPreference,
    ServiceNote,
    ServiceTask,
    Subscription,
)
from .integrations_models import Connection
from .intelligence_models import ContentAsset
from .models import Site
from .operations_models import OperationalIncident

router = APIRouter(include_in_schema=False)
AREAS = {"changes", "managed", "leads", "progress", "operations"}
NOTIFICATION_EVENTS = {"task_assigned": "Task assignments", "approval_required": "Approval requests", "incident": "Incidents",
                       "crawl_completed": "Completed audits", "weekly_digest": "Task digest"}
WORKFLOW_MESSAGES = {"saved": "Changes saved.", "lead_recorded": "Audit request recorded. Eligible contacts await email verification.",
                     "audit_queued": "Authorized sample audit queued.", "delivery_queued": "Delivery queued. Review its status below.",
                     "suppressed": "Contact suppressed. Pending deliveries have been cancelled."}


def _rows(db, ctx, model, limit=100):
    return list(db.scalars(select(model).where(model.tenant_id == ctx.tenant.id).limit(limit)))


@router.get("/t/{tenant_id}/workflows")
def workflows(request: Request, area: str = "changes", report_id: UUID | None = None,
              ctx=Depends(web_ctx), db: Session = Depends(get_db)):
    if area not in AREAS:
        raise AppError(404, "Page not found")
    if area in {"leads", "operations"}:
        ctx.require("audit.read")
    data = {"area": area, "sites": _rows(db, ctx, Site), "members": tenancy.members(db, ctx),
            "form_key": secrets.token_urlsafe(24), "can_bill": ctx.role in {"owner", "admin"},
            "workflow_message": WORKFLOW_MESSAGES.get(request.query_params.get("saved", "")),
            "email_configured": os.environ.get("SVE_EMAIL_DELIVERY_ENABLED", "false").lower() == "true"
                                and bool(get_settings().smtp_host)}
    if area == "changes":
        data.update(changes=_rows(db, ctx, ChangeProposal), policies=_rows(db, ctx, ExecutionPolicy),
                    connections=[c for c in _rows(db, ctx, Connection) if c.provider == "wordpress"],
                    schema_assets=[a for a in _rows(db, ctx, ContentAsset) if a.kind == "schema" and a.state in {"approved", "scheduled"}])
    elif area == "managed":
        data.update(tasks=_rows(db, ctx, ServiceTask), notes=_rows(db, ctx, ServiceNote))
    elif area == "leads":
        data.update(leads=_rows(db, ctx, Lead), policy=db.get(LeadPolicy, ctx.tenant.id),
                    crm_connections=[c for c in _rows(db, ctx, Connection) if c.provider == "webhook"],
                    deliveries=_rows(db, ctx, Delivery), lead_report=None, report_error=None)
        if report_id:
            try:
                data["lead_report"] = execution.lead_report(db, ctx, report_id)
            except AppError as exc:
                if exc.status != 409:
                    raise
                data["report_error"] = exc.message
    elif area == "progress":
        enabled, key, secret, prices = execution._billing_config()
        data.update(progress=execution.progress_summary(db, ctx), usage=execution.usage_summary(db, ctx) if data["can_bill"] else None,
                    subscription=db.get(Subscription, ctx.tenant.id) if data["can_bill"] else None,
                    plans=execution.SERVICE_PLANS, service_note=execution.OUTCOME_NOTE,
                    billing_configured=bool(enabled and key and secret and prices), configured_plans=set(prices),
                    notification_events=NOTIFICATION_EVENTS,
                    preferences=db.scalar(select(NotificationPreference).where(NotificationPreference.tenant_id == ctx.tenant.id,
                                                                             NotificationPreference.user_id == ctx.user.id)),
                    notifications=list(db.scalars(select(Delivery).where(Delivery.tenant_id == ctx.tenant.id,
                        Delivery.kind == "notification", Delivery.payload["recipient_id"].astext == str(ctx.user.id))
                        .order_by(Delivery.created_at.desc()).limit(20))))
    else:
        data.update(health=operations.health_summary(db, ctx), review=operations.release_review(db, ctx),
                    incidents=_rows(db, ctx, OperationalIncident))
    return web.render(request, "workflows.html", **data)


def _id(form, name):
    return UUID(str(form[name]))


def _csv(form, name):
    return [value.strip() for value in form.get(name, "").split(",") if value.strip()]


def _provider_redirect(url):
    parts = urlsplit(url or "")
    if (parts.scheme != "https" or parts.hostname not in {"checkout.stripe.com", "billing.stripe.com"}
            or parts.username or parts.password or parts.port not in {None, 443}):
        raise AppError(502, "The billing provider returned an unexpected destination")
    return {"billing_url": url}


def _submit(form, ctx, db):
    action = form.get("action")
    if action == "proposal":
        ctx.require("site.manage")
        proposed = {"title": form["title"], "content": form["content"], "status": form.get("publish_status", "draft")}
        evidence = {"source": form["source"], "observation": form["observation"], "observed_at": form["observed_at"],
                    "reviewed_by": form.get("reviewed_by", ""), "content_validated": form.get("content_validated") == "on"}
        if form["change_action"] == "schema_deploy":
            asset = execution.scoped(db, ctx, ContentAsset, _id(form, "schema_asset_id"))
            if asset.site_id != _id(form, "site_id") or asset.kind != "schema" or asset.state not in {"approved", "scheduled"}:
                raise AppError(422, "Choose an approved schema asset from the selected website")
            if not evidence["reviewed_by"] or not evidence["content_validated"]:
                raise AppError(422, "Schema deployment requires an explicit named content review")
            proposed, evidence["schema_asset_id"] = {"content": form["content"]}, str(asset.id)
        body = execution_api.ProposalIn(site_id=form["site_id"], connection_id=form["connection_id"],
            action=form["change_action"], resource_type=form.get("resource_type", "posts"), resource_id=form.get("resource_id") or None,
            title=form["title"], rationale=form["rationale"], proposed=proposed,
            evidence=[evidence],
            idempotency_key=form["form_key"])
        execution.propose_change(db, ctx, **body.model_dump())
    elif action in {"preview", "approve", "queue", "rollback", "cancel"}:
        proposal_id = _id(form, "proposal_id")
        if action == "preview":
            execution.preview_change(db, ctx, proposal_id)
        elif action == "approve":
            execution.approve_change(db, ctx, proposal_id, form["reason"])
        elif action == "queue":
            execution.queue_change(db, ctx, proposal_id)
        elif action == "rollback":
            execution.rollback_change(db, ctx, proposal_id, form["reason"])
        else:
            execution_api.cancel(proposal_id, execution_api.ReasonIn(reason=form["reason"]), ctx, db)
    elif action == "policy":
        body = execution_api.PolicyIn(mode=form["mode"], enabled=form.get("enabled") == "on", environment="staging",
            allowed_actions=[a.strip() for a in form["allowed_actions"].split(",") if a.strip()],
            allowed_resource_ids=[int(x.strip()) for x in form["allowed_ids"].split(",") if x.strip()],
            allowed_path_prefixes=[x.strip() for x in form["allowed_paths"].split(",") if x.strip()],
            max_changes_per_day=int(form["max_changes"]), canary_size=1)
        execution.save_policy(db, ctx, _id(form, "site_id"), body.model_dump())
    elif action == "task":
        due = datetime.fromisoformat(form["due_at"]).replace(tzinfo=UTC) if form.get("due_at") else None
        body = execution_api.TaskIn(title=form["title"], description=form["description"], kind=form["kind"],
            site_id=form.get("site_id") or None, owner_id=form.get("owner_id") or None, due_at=due,
            priority=form["priority"], acceptance_criteria=form["acceptance_criteria"], source_key=form["form_key"])
        execution.create_task(db, ctx, **body.model_dump())
    elif action == "task_status":
        evidence = [{"source": form["evidence"], "result": form["result"]}] if form.get("evidence") else []
        execution.update_task(db, ctx, _id(form, "task_id"), status=form["status"], evidence=evidence)
    elif action == "note":
        execution.add_note(db, ctx, _id(form, "task_id"), text=form["text"], kind=form["kind"],
                           client_visible=form.get("client_visible") == "on")
    elif action == "lead_policy":
        body = execution_api.LeadPolicyIn(capture_enabled=form.get("capture_enabled") == "on",
            permitted_sources=_csv(form, "permitted_sources"), purpose=form.get("purpose", ""),
            privacy_notice_url=form.get("privacy_notice_url", ""), jurisdiction_policy=form.get("jurisdiction_policy", ""),
            sender_identity=form.get("sender_identity", ""), max_contacts_per_30_days=int(form.get("max_contacts", 1)),
            retention_days=int(form.get("retention_days", 90)), crm_connection_id=form.get("crm_connection_id") or None,
            crm_fields=_csv(form, "crm_fields"))
        execution.save_lead_policy(db, ctx, body.model_dump())
    elif action == "capture_lead":
        ctx.require("site.manage")
        body = execution_api.CaptureIn(email=form["email"], name=form.get("name", ""), company=form.get("company", ""),
            website=form["website"], goal=form.get("goal", ""), source=form["source"], source_url=form["source_url"],
            consent=form.get("consent") == "on", notice_version=form["notice_version"],
            contact_opt_in=form.get("contact_opt_in") == "on", audit_authorized=form.get("audit_authorized") == "on")
        execution.capture_lead(db, ctx.tenant.id, body.model_dump(exclude={"honeypot"}), ip=ctx.ip)
        return {"notice": "lead_recorded"}
    elif action == "lead_audit":
        execution.lead_audit(db, ctx, _id(form, "lead_id"))
        return {"notice": "audit_queued"}
    elif action == "lead_route":
        execution.route_lead(db, ctx, _id(form, "lead_id"), owner_id=_id(form, "owner_id") if form.get("owner_id") else None)
        return {"notice": "delivery_queued"}
    elif action == "lead_suppress":
        execution.suppress_lead(db, ctx, _id(form, "lead_id"), form["reason"])
        return {"notice": "suppressed"}
    elif action == "lead_attribution":
        occurred_at = datetime.fromisoformat(form["occurred_at"])
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=UTC)
        evidence = [{"source": form["evidence_source"], "reference": form["evidence_reference"]}] if form.get("evidence_reference") else []
        body = execution_api.AttributionIn(event=form["event"], relation=form["relation"], source=form.get("attribution_source", ""),
                                          occurred_at=occurred_at, evidence=evidence)
        execution.attribute_lead(db, ctx, _id(form, "lead_id"), **body.model_dump())
    elif action == "lead_outreach":
        body = execution_api.OutreachIn(subject=form["subject"], body=form["message"], approval_reason=form["approval_reason"],
                                       idempotency_key=form["form_key"])
        execution.queue_outreach(db, ctx, _id(form, "lead_id"), **body.model_dump())
        return {"notice": "delivery_queued"}
    elif action == "delivery_retry":
        execution_api.retry_delivery(_id(form, "delivery_id"), ctx, db)
        return {"notice": "delivery_queued"}
    elif action == "notification_preferences":
        body = execution_api.PreferencesIn(email_enabled=form.get("email_enabled") == "on", digest=form["digest"],
                                           events=[key for key in NOTIFICATION_EVENTS if form.get(f"notify_{key}") == "on"])
        execution.set_notification_preferences(db, ctx, **body.model_dump())
    elif action in {"checkout", "billing_portal", "billing_reconcile"}:
        execution._owner(ctx)
        if form.get("billing_ack") != "on":
            raise AppError(422, "Confirm the requested billing action")
        if action == "checkout":
            body = execution_api.CheckoutIn(plan=form["plan"], idempotency_key=form["form_key"])
            return _provider_redirect(execution.create_checkout(db, ctx, body.plan, idempotency_key=body.idempotency_key).get("url"))
        if action == "billing_portal":
            return _provider_redirect(execution.billing_portal(db, ctx).get("url"))
        execution.reconcile_subscription(db, ctx)
    elif action == "incident":
        operations.create_incident(db, ctx, operations.IncidentIn(title=form["title"], severity=form["severity"], impact=form["impact"]))
    elif action == "resolve_incident":
        operations.resolve_incident(_id(form, "incident_id"), operations.ResolutionIn(resolution=form["resolution"]), ctx, db)
    elif action == "acceptance":
        operations.record_acceptance(db, ctx, operations.ReviewIn(requirement_id=form["requirement_id"],
            reviewer_role=form["reviewer_role"], decision=form["decision"], evidence=form["evidence"]))
    elif action == "crawl_settings":
        ctx.require("site.manage")
        site = tenancy.get_site(db, ctx, _id(form, "site_id"))
        if form["render_mode"] not in {"raw", "javascript"}:
            raise AppError(422, "Choose a supported rendering mode")
        crawl_policy = {}
        if form.get("crawl_policy_present") == "1":
            excluded = _csv(form, "excluded_paths")
            if len(excluded) > 20 or any(not p.startswith("/") or ".." in p or "?" in p or "#" in p for p in excluded):
                raise AppError(422, "Use up to 20 absolute no-go path prefixes without parent segments, queries or fragments")
            crawl_policy = {"audit_images": form.get("audit_images") == "on", "excluded_paths": excluded}
        site.profile = {**site.profile, "render_mode": form["render_mode"],
                        "tags": [x.strip()[:50] for x in form.get("tags", "").split(",") if x.strip()][:20], **crawl_policy}
        tenancy.log(db, ctx, "site.settings_changed", "site", site.id, render_mode=form["render_mode"])
        db.commit()
    else:
        raise AppError(422, "Unknown workflow action")


@router.post("/t/{tenant_id}/workflows")
async def workflow_submit(request: Request, ctx=Depends(web_ctx), db: Session = Depends(get_db)):
    form = dict(await request.form())
    check_csrf(request, form.get("csrf"))
    try:
        result = await run_in_threadpool(_submit, form, ctx, db)
    except (ValidationError, ValueError, KeyError) as exc:
        db.rollback()
        raise AppError(422, "Check the required fields, dates and selected records") from exc
    area = form.get("area", "changes")
    if result and result.get("billing_url"):
        return web.render(request, "workflows.html", area="billing", billing_url=result["billing_url"], workflow_message=None)
    notice = (result or {}).get("notice", "saved")
    return web.redirect(f"/t/{ctx.tenant.id}/workflows?area={area if area in AREAS else 'changes'}&saved={notice}")
