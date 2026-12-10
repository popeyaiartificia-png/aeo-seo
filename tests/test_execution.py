"""Execution and service acceptance: no live website, billing or email calls.

Injecting a deterministic adapter exercises durable transitions, snapshots, budgets,
approval invalidation, uncertain writes, verified rollback and replay handling.
"""

import copy
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select

from sve import cms_automation, integrations, tenancy
from sve import execution as ex
from sve.errors import AppError
from sve.execution_models import ChangeProposal, Delivery, Lead, ServiceTask, Subscription, Suppression, UsageEvent
from sve.integrations import AdapterHTTP
from sve.models import Finding, PauseSwitch

EVIDENCE = [{"source": "https://clean.test/about/", "observed_at": "2026-11-01T00:00:00Z",
             "reviewed_by": "Domain reviewer", "content_validated": True}]
BEFORE = {"id": 42, "status": "draft", "title": "Existing title", "content": "<p>Verified service information.</p>",
          "excerpt": "A service", "slug": "about", "link": "https://clean.test/about/", "modified_gmt": "2026-11-01T00:00:00"}


class FakeWordPress:
    def __init__(self, *, before=None, mismatch=False, uncertain=False, rollback_fails=False):
        self.current = copy.deepcopy(before or BEFORE)
        self.writes = []
        self.mismatch, self.uncertain, self.rollback_fails = mismatch, uncertain, rollback_fails

    def read(self, resource_id):
        return copy.deepcopy(self.current)

    def write(self, resource_id, proposed):
        self.writes.append(copy.deepcopy(proposed))
        if self.uncertain:
            raise TimeoutError("possible write")
        if self.rollback_fails and len(self.writes) > 1:
            raise OSError("rollback unavailable")
        self.current.update(proposed)
        if not resource_id:
            self.current["id"] = 99
        if self.mismatch and len(self.writes) == 1:
            self.current["title"] = "Unexpected provider rewrite"
        return copy.deepcopy(self.current)

    def public_check(self, expected):
        return {"check": "public_page", "passed": True, "detail": "Fixture public check"}

    def preflight(self, before, proposed):
        return [{"check": "public_preflight", "passed": True, "detail": "Fixture preflight"}]

    def close(self):
        pass


@pytest.fixture
def workspace(db, make_user):
    owner, tenant = make_user()
    tenant.plan = "pro"
    db.commit()
    reviewer, _ = make_user("reviewer@example.com", org="Reviewer workspace")
    ctx = tenancy.context_for(db, owner, tenant.id)
    tenancy.add_member(db, ctx, reviewer.email, "specialist")
    site = tenancy.create_site(db, ctx, url="https://clean.test", authorized=True)
    site.verified_at = ex.now()
    db.commit()
    connection = integrations.create_connection(db, ctx, site.id, "wordpress", "Staging WordPress",
                                                {"base_url": "https://clean.test"},
                                                {"username": "editor", "application_password": "fixture-password"},
                                                ["posts.read", "posts.write", "pages.read", "media.read", "media.write",
                                                 "products.read", "products.write"])
    policy = ex.save_policy(db, ctx, site.id, {"enabled": True, "mode": "approval_required", "environment": "staging",
                                              "allowed_actions": ["update_draft", "publish", "create_draft"],
                                              "allowed_resource_ids": [42], "max_changes_per_day": 3})
    review_ctx = tenancy.context_for(db, reviewer, tenant.id)
    return SimpleNamespace(ctx=ctx, reviewer=review_ctx, site=site, connection=connection, policy=policy)


def proposal(db, w, *, proposed=None, action="update_draft", key=None, **kwargs):
    return ex.propose_change(db, w.ctx, site_id=w.site.id, connection_id=w.connection.id, action=action,
                             resource_id=None if action == "create_draft" else 42, title="Review title", rationale="Verified correction",
                             evidence=EVIDENCE, proposed=proposed or {"title": "Improved verified title"},
                             idempotency_key=key or str(uuid.uuid4()), **kwargs)


def test_metadata_batch_rejects_stale_preview_and_replays(workspace, db):
    w = workspace
    items = [{"id": i, "title": {"raw": f"Page {i}"}, "slug": f"old-{i}"} for i in (42, 43)]

    class Catalogue:
        def request(self, *args, **kwargs):
            return httpx.Response(200, json=items)

    http = Catalogue()
    rule = {"resource": "pages", "field": "slug", "template": "{title}", "preserve_existing": False}
    args = (db, w.ctx, w.site.id, w.connection.id, rule)
    initial = cms_automation.preview_rule(*args, http=http)
    items[0]["slug"] = "changed-since-preview"
    with pytest.raises(AppError, match="preview again"):
        cms_automation.apply_rule(*args, initial["preview_digest"], "Reviewed", http=http)
    current = cms_automation.preview_rule(*args, http=http)
    first = cms_automation.apply_rule(*args, current["preview_digest"], "Reviewed", http=http)
    replay = cms_automation.apply_rule(*args, current["preview_digest"], "Reviewed", http=http)
    assert first["batch_id"] == replay["batch_id"]
    assert set(first["proposals"]) == set(replay["proposals"])
    assert len(replay["proposals"]) == 2
    assert replay["canaries"] == 1


def test_metadata_batch_rolls_back_when_a_proposal_fails(workspace, db, monkeypatch):
    w = workspace
    preview = {"preview_digest": "test-preview", "previewed_at": "2026-11-01T00:00:00Z",
               "rule": {"resource": "pages", "name": "Page slugs"},
               "rows": [{"id": i, "action": "change", "proposed": f"page-{i}", "payload": {"slug": f"page-{i}"}}
                        for i in (42, 43)]}
    monkeypatch.setattr(cms_automation, "preview_rule", lambda *a, **kw: preview)
    original = ex.propose_change

    def reject_second(*args, **kwargs):
        if kwargs["resource_id"] == 43:
            raise AppError(422, "Second proposal rejected")
        return original(*args, **kwargs)

    monkeypatch.setattr(ex, "propose_change", reject_second)
    with pytest.raises(AppError, match="Second proposal rejected"):
        cms_automation.apply_rule(db, w.ctx, w.site.id, w.connection.id, {}, "test-preview", "Reviewed")
    db.rollback()
    assert db.scalar(select(func.count()).select_from(ChangeProposal)) == 0


def approved(db, w, adapter, **kwargs):
    p = proposal(db, w, **kwargs)
    ex.preview_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "awaiting_approval", p.validations
    ex.approve_change(db, w.reviewer, p.id, "Reviewed the evidence and exact diff")
    return p


def test_readonly_policy_and_snapshot_bound_approval(workspace, db):
    w = workspace
    p = proposal(db, w)
    ex.preview_change(db, w.ctx, p.id, adapter=FakeWordPress())
    with pytest.raises(AppError, match="cannot approve"):
        ex.approve_change(db, w.ctx, p.id, "Self approval")
    ex.approve_change(db, w.reviewer, p.id, "Independent review")
    p.proposed = {"title": "Different unapproved title"}
    with pytest.raises(AppError, match="exact snapshot"):
        ex.queue_change(db, w.ctx, p.id)
    p.proposed = {"title": "Improved verified title"}
    ex.save_policy(db, w.ctx, w.site.id, {"enabled": False, "mode": "read_only"})
    with pytest.raises(AppError, match="disabled"):
        ex.queue_change(db, w.ctx, p.id)


def test_publish_requires_draft_preview_and_independent_approval(workspace, db, monkeypatch):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter, action="publish", proposed={"status": "publish", "title": "Approved publication"})
    assert p.risk == "red" and p.diff and p.before_snapshot["status"] == "draft"
    ex.queue_change(db, w.ctx, p.id)
    monkeypatch.setattr(tenancy, "request_crawl", lambda *args, **kw: None)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "completed" and p.verified_at and len(adapter.writes) == 1
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert len(adapter.writes) == 1
    assert db.scalar(select(func.count()).select_from(UsageEvent)) == 1


def test_remote_edit_invalidates_preview_without_overwrite(workspace, db):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    adapter.current["content"] = "An editor changed this meanwhile"
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "awaiting_approval" and not p.approval_digest and not adapter.writes


def test_mismatch_restores_snapshot_and_pauses_site(workspace, db):
    w, adapter = workspace, FakeWordPress(mismatch=True)
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "rolled_back" and p.rolled_back_at and len(adapter.writes) == 2
    assert adapter.current["title"] == BEFORE["title"]
    assert db.scalar(select(PauseSwitch).where(PauseSwitch.site_id == w.site.id, PauseSwitch.kind == "execute"))


def test_uncertain_create_never_retries_and_recovery_is_visible(workspace, db):
    w, adapter = workspace, FakeWordPress(uncertain=True)
    p = approved(db, w, adapter, action="create_draft", proposed={"title": "A draft", "status": "draft", "content": "<p>Useful facts.</p>"})
    ex.queue_change(db, w.ctx, p.id)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "needs_human" and len(adapter.writes) == 1
    with pytest.raises(AppError, match="not queued"):
        ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert len(adapter.writes) == 1


def test_worker_recovery_after_write_marker_needs_reconciliation(workspace, db):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    ex.transition(p, "executing")
    db.commit()
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "needs_human" and not adapter.writes


def test_failed_rollback_stops_writes(workspace, db):
    w, adapter = workspace, FakeWordPress(mismatch=True, rollback_fails=True)
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "rollback_failed" and p.last_error


def test_revoked_approver_cannot_authorize_queued_write(workspace, db):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    member = ex._membership(db, w.ctx.tenant.id, w.reviewer.user.id)
    db.delete(member)
    db.commit()
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes


def test_paused_execution_does_not_touch_provider(workspace, db):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    tenancy.set_pause(db, w.ctx, scope="site", reason="Client revoked approval", site_id=w.site.id, kind=None)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes


def test_change_idempotency_rejects_different_content(workspace, db):
    w = workspace
    p = proposal(db, w, key="same")
    assert proposal(db, w, key="same").id == p.id
    with pytest.raises(AppError, match="different content"):
        proposal(db, w, key="same", proposed={"title": "Other"})


def test_canary_and_daily_budget_are_enforced(workspace, db, monkeypatch):
    w, adapter = workspace, FakeWordPress()
    p = approved(db, w, adapter, batch_id="release", canary=False)
    with pytest.raises(AppError, match="canary"):
        ex.queue_change(db, w.ctx, p.id)
    canary = approved(db, w, adapter, batch_id="release", canary=True)
    ex.queue_change(db, w.ctx, canary.id)
    monkeypatch.setattr(tenancy, "request_crawl", lambda *args, **kw: None)
    ex.execute_change(db, w.ctx, canary.id, adapter=adapter)
    assert canary.state == "completed"
    ex.queue_change(db, w.ctx, p.id)
    assert p.state == "queued"


@pytest.mark.parametrize("html", ['<script>alert(1)</script>', '<p onclick="evil()">A</p>', '<a href="javascript:x">A</a>',
                                  '<div hidden>Hidden text</div>', '<p style="display: none">Hidden</p>',
                                  '<meta name="robots" content="noindex">'])
def test_content_preflight_blocks_active_hidden_and_index_markup(html):
    checks = ex.validate_change("create_draft", {}, {"title": "Draft", "status": "draft", "content": html}, EVIDENCE)
    assert not next(c for c in checks if c["check"] == "content_markup")["passed"]


def test_cannot_disguise_published_update_as_draft():
    checks = ex.validate_change("update_draft", {**BEFORE, "status": "publish"}, {"title": "Changed", "status": "draft"}, EVIDENCE)
    assert not next(c for c in checks if c["check"] == "draft_target")["passed"]
    assert ex.change_risk("create_draft", {"regulated": True}, {}, {"status": "draft"}) == "red"


def test_wordpress_adapter_uses_edit_snapshot_and_never_follows_redirects(workspace, db):
    w, requests = workspace, []

    def handle(req):
        requests.append(req)
        return httpx.Response(200, json={**BEFORE, **{k: {"raw": BEFORE[k]} for k in ("title", "content", "excerpt")}})

    http = AdapterHTTP(transport=httpx.MockTransport(handle), resolver=lambda *_: ["93.184.216.34"])
    p = proposal(db, w)
    adapter = ex.WordPressAdapter(db, w.ctx, p, transport=http)
    assert adapter.read(42)["title"] == BEFORE["title"]
    adapter.write(42, {"title": "Changed"})
    assert requests[0].url.params["context"] == "edit"
    assert requests[0].headers["host"] == "clean.test"
    assert requests[1].method == "POST"
    assert requests[1].headers["authorization"].startswith("Basic ")
    adapter.close()
    integrations.disconnect(db, w.ctx, w.connection)
    with pytest.raises(Exception, match="revoked|disconnected|credential"):
        ex.WordPressAdapter(db, w.ctx, p)


def lead_policy(db, w):
    return ex.save_lead_policy(db, w.ctx, {"capture_enabled": True, "permitted_sources": ["website_form"],
                                          "purpose": "Requested website audit and optional follow-up",
                                          "privacy_notice_url": "https://agency.test/privacy", "jurisdiction_policy": "Reviewed consent-only workflow"})


LEAD = {"email": "person@customer.test", "name": "Prospect", "company": "Company", "website": "https://customer.test/",
        "goal": "Improve useful qualified enquiries", "source": "website_form", "source_url": "https://agency.test/audit",
        "consent": True, "notice_version": "1", "contact_opt_in": True, "audit_authorized": True}


def captured(db, w):
    lead_policy(db, w)
    ex.capture_lead(db, w.ctx.tenant.id, LEAD, ip="1.2.3.4")
    lead = db.scalar(select(Lead).where(Lead.tenant_id == w.ctx.tenant.id))
    delivery = db.scalar(select(Delivery).where(Delivery.lead_id == lead.id))
    token = ex._secret_box().decrypt(delivery.payload["token_enc"].encode()).decode()
    return lead, delivery, token


def test_capture_deduplicates_verifies_once_and_suppression_survives_delete(workspace, db):
    w = workspace
    lead, delivery, token = captured(db, w)
    ex.capture_lead(db, w.ctx.tenant.id, {**LEAD, "email": " PERSON@customer.test "}, ip="1.2.3.4")
    assert db.scalar(select(func.count()).select_from(Lead)) == 1
    assert token not in str(delivery.payload) and lead.verified_at is None
    ex.verify_lead(db, w.ctx.tenant.id, token)
    assert lead.status == "verified" and lead.score == 80
    with pytest.raises(AppError, match="invalid or expired"):
        ex.verify_lead(db, w.ctx.tenant.id, token)
    ex.suppress_lead(db, w.ctx, lead.id, "delete request", purge=True)
    ex.capture_lead(db, w.ctx.tenant.id, LEAD, ip="1.2.3.4")
    assert db.scalar(select(func.count()).select_from(Lead)) == 0
    assert db.scalar(select(func.count()).select_from(Suppression)) == 1
    assert db.scalar(select(func.count()).select_from(Delivery)) == 0


def test_capture_requires_consent_and_permitted_source(workspace, db):
    w = workspace
    lead_policy(db, w)
    with pytest.raises(AppError, match="privacy notice"):
        ex.capture_lead(db, w.ctx.tenant.id, {**LEAD, "consent": False}, ip="ip")
    with pytest.raises(AppError, match="not been approved"):
        ex.capture_lead(db, w.ctx.tenant.id, {**LEAD, "source": "scraped_directory"}, ip="ip")
    ex.capture_lead(db, w.ctx.tenant.id, LEAD, ip="ip", honeypot="bot")
    assert db.scalar(select(func.count()).select_from(Lead)) == 0
    with pytest.raises(AppError, match="privacy notice"):
        ex.save_lead_policy(db, w.ctx, {"privacy_notice_url": ""})


def test_unconfigured_delivery_is_blocked_not_falsely_sent(workspace, db, monkeypatch):
    w = workspace
    _, delivery, _ = captured(db, w)
    monkeypatch.setenv("SVE_EMAIL_DELIVERY_ENABLED", "false")
    ex.process_delivery(db, w.ctx, delivery.id)
    assert delivery.state == "blocked_configuration" and delivery.sent_at is None and delivery.attempts == 0


def test_suppression_is_rechecked_at_delivery(workspace, db):
    w = workspace
    lead, delivery, _ = captured(db, w)
    ex.suppress_lead(db, w.ctx, lead.id)
    sent = []
    ex.process_delivery(db, w.ctx, delivery.id, sender=lambda *args: sent.append(True))
    assert not sent and delivery.state == "cancelled"


def test_tenant_kill_switch_blocks_outbound_delivery(workspace, db):
    w = workspace
    _, delivery, _ = captured(db, w)
    tenancy.set_pause(db, w.ctx, scope="tenant", reason="Incident: stop all writes")
    sent = []
    ex.process_delivery(db, w.ctx, delivery.id, sender=lambda *_: sent.append(True))
    assert not sent and delivery.state == "blocked_configuration" and delivery.attempts == 0


def test_email_timeout_is_never_silently_retried(workspace, db):
    w = workspace
    _, delivery, _ = captured(db, w)

    def uncertain(*_):
        raise TimeoutError("smtp may have accepted")

    ex.process_delivery(db, w.ctx, delivery.id, sender=uncertain)
    assert delivery.state == "needs_human" and delivery.sent_at is None
    sent = []
    ex.process_delivery(db, w.ctx, delivery.id, sender=lambda *args: sent.append(True))
    assert not sent


def test_lead_scoring_does_not_use_sensitive_fields():
    a = ex.lead_score({**LEAD, "verified": True}, issue_severity="high")
    b = ex.lead_score({**LEAD, "verified": True, "ethnicity": "anything", "health": "anything"}, issue_severity="high")
    assert a == b and a[0] == 95


def test_conversion_audit_inspects_without_submitting():
    html = '<form action="/send" method="post"><input name="name" required><label for="email">Email</label>'
    html += '<input name="email" id="email"><button>Send</button></form><a href="tel:123">Call</a>'
    result = ex.inspect_conversion_paths(html, "https://customer.test/contact")
    assert result["forms"][0]["unlabelled_fields"] == ["name"]
    assert result["forms"][0]["action"] == "https://customer.test/send"
    assert result["calls"] == ["tel:123"] and "no submissions" in result["limitations"].lower()


def test_task_requires_dependencies_evidence_and_independent_acceptance(workspace, db):
    w = workspace
    task = ex.create_task(db, w.ctx, title="Review baseline", owner_id=w.ctx.user.id, acceptance_criteria="Evidence checked")
    ex.update_task(db, w.ctx, task.id, status="in_progress")
    ex.update_task(db, w.ctx, task.id, status="awaiting_review")
    with pytest.raises(AppError, match="verification evidence"):
        ex.update_task(db, w.reviewer, task.id, status="completed")
    with pytest.raises(AppError, match="different specialist"):
        ex.update_task(db, w.ctx, task.id, status="completed", evidence=EVIDENCE)
    ex.update_task(db, w.reviewer, task.id, status="completed", evidence=EVIDENCE)
    assert task.completed_at and ex.task_sla(task)["response_hours"] is not None
    assert ex.create_task(db, w.ctx, title="Weekly review", source_key="weekly:2026w45").id == ex.create_task(
        db, w.ctx, title="Weekly review", source_key="weekly:2026w45").id


def test_cross_tenant_changes_leads_tasks_are_invisible(workspace, db, make_user):
    w = workspace
    p = proposal(db, w)
    task = ex.create_task(db, w.ctx, title="Private task")
    lead, _, _ = captured(db, w)
    other_user, other_tenant = make_user("other@example.com", org="Another client")
    ctx = tenancy.context_for(db, other_user, other_tenant.id)
    for model, key in ((ChangeProposal, p.id), (ServiceTask, task.id), (Lead, lead.id)):
        with pytest.raises(AppError, match="Not found"):
            ex.scoped(db, ctx, model, key)
    assert db.scalars(select(ChangeProposal)).all() == []


def signature(body, secret, stamp):
    return f"t={stamp},v1=" + hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()


def test_stripe_signature_checks_exact_raw_body_and_replay_window():
    body = b'{"id":"evt_1"}'
    header = signature(body, "secret", 1_000_000)
    assert ex.verify_stripe_signature(body, header, "secret", timestamp=1_000_001)["id"] == "evt_1"
    with pytest.raises(AppError, match="signature"):
        ex.verify_stripe_signature(body + b" ", header, "secret", timestamp=1_000_001)
    with pytest.raises(AppError, match="replay window"):
        ex.verify_stripe_signature(body, header, "secret", timestamp=1_001_000)


def billing_event(tid, *, id="evt_1", created=100, status="active"):
    return {"id": id, "created": created, "type": "customer.subscription.updated", "data": {"object": {
        "id": "sub_1", "customer": "cus_1", "metadata": {"tenant_id": str(tid)}, "status": status,
        "current_period_end": int((ex.now() + timedelta(days=30)).timestamp()), "items": {"data": [{"price": {"id": "price_pro"}}]}}}}


def test_billing_replays_out_of_order_events_and_failed_payment_grace(workspace, db):
    w, prices = workspace, {"pro": "price_pro"}
    event = billing_event(w.ctx.tenant.id)
    assert ex.apply_billing_event(db, event, prices)["status"] == "applied"
    assert w.ctx.tenant.plan == "pro"
    assert ex.apply_billing_event(db, event, prices)["status"] == "duplicate"
    assert ex.apply_billing_event(db, billing_event(w.ctx.tenant.id, id="evt_old", created=90, status="canceled"), prices)["status"] == "stale"
    ex.apply_billing_event(db, billing_event(w.ctx.tenant.id, id="evt_due", created=101, status="past_due"), prices)
    sub = db.get(Subscription, w.ctx.tenant.id)
    assert sub.grace_until and w.ctx.tenant.plan == "pro"
    ex.apply_billing_event(db, billing_event(w.ctx.tenant.id, id="evt_cancel", created=102, status="canceled"), prices)
    assert w.ctx.tenant.plan == "free"


def test_checkout_completion_alone_never_grants_paid_access(workspace, db):
    w = workspace
    w.ctx.tenant.plan = "free"
    db.commit()
    event = {"id": "evt_checkout", "created": 100, "type": "checkout.session.completed", "data": {"object": {
        "metadata": {"tenant_id": str(w.ctx.tenant.id)}, "customer": "cus_1"}}}
    ex.apply_billing_event(db, event, {"pro": "price_pro"})
    assert w.ctx.tenant.plan == "free"


@pytest.mark.parametrize("status", ["canceled", "unpaid", "incomplete", "incomplete_expired", "paused", "free"])
def test_nonpaying_states_have_no_paid_entitlement(status):
    assert ex.subscription_entitlement(status, "managed") == "free"


def test_grace_and_period_expiration():
    stamp = datetime(2026, 11, 1, tzinfo=UTC)
    assert ex.subscription_entitlement("past_due", "pro", grace_until=stamp + timedelta(days=1), at=stamp) == "pro"
    assert ex.subscription_entitlement("past_due", "pro", grace_until=stamp, at=stamp) == "free"
    assert ex.subscription_entitlement("active", "pro", current_period_end=stamp, at=stamp) == "free"


def test_usage_is_idempotent_and_costs_are_not_invented(workspace, db):
    w = workspace
    ex.meter_usage(db, w.ctx.tenant.id, "model_runs", 1, source="run:1", key="run:1", cost_usd=0.12)
    db.commit()
    ex.meter_usage(db, w.ctx.tenant.id, "model_runs", 1, source="run:1", key="run:1", cost_usd=0.12)
    db.commit()
    assert db.scalar(select(func.count()).select_from(UsageEvent)) == 1
    with pytest.raises(AppError, match="different measurement"):
        ex.meter_usage(db, w.ctx.tenant.id, "model_runs", 2, source="run:1", key="run:1")
    with pytest.raises(AppError, match="finite"):
        ex.meter_usage(db, w.ctx.tenant.id, "model_runs", float("nan"), source="run:2", key="run:2")


def test_production_policy_needs_recorded_pilot_evidence(workspace, db):
    w = workspace
    with pytest.raises(AppError, match="staging verification"):
        ex.save_policy(db, w.ctx, w.site.id, {"enabled": True, "mode": "approval_required", "environment": "production",
                                             "allowed_actions": ["publish"]})


def test_progress_rewards_observed_work_only(workspace, db):
    w = workspace
    summary = ex.progress_summary(db, w.ctx)
    assert summary["milestones"]["baseline_sites"] == 0
    assert summary["milestones"]["verified_resolutions"] == 0
    assert summary["badges"] == [{"name": "Ownership verified", "basis": "1 verified site(s)"}]
    assert summary["progress"]["value"] == 40
    assert "not search performance" in summary["progress"]["limitation"]


def test_disabled_approver_and_changed_sensitivity_block_queued_write(workspace, db):
    w = workspace
    adapter = FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    w.reviewer.user.disabled_at = ex.now()
    db.commit()
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes
    w.reviewer.user.disabled_at = None
    db.commit()
    ex.preview_change(db, w.ctx, p.id, adapter=adapter)
    ex.approve_change(db, w.reviewer, p.id, "Reviewed again")
    ex.queue_change(db, w.ctx, p.id)
    w.site.profile = {"regulated": True}
    db.commit()
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and "sensitivity changed" in p.last_error and not adapter.writes


def test_connection_revocation_after_queue_is_recorded_without_write(workspace, db):
    w = workspace
    p = approved(db, w, FakeWordPress())
    ex.queue_change(db, w.ctx, p.id)
    integrations.disconnect(db, w.ctx, w.connection)
    ex.execute_change(db, w.ctx, p.id)
    assert p.state == "blocked_permission" and p.attempts == 0


def test_daily_execution_cap_blocks_an_additional_change(workspace, db):
    w = workspace
    w.policy.max_changes_per_day = 1
    db.commit()
    first = approved(db, w, FakeWordPress())
    ex.queue_change(db, w.ctx, first.id)
    ex.execute_change(db, w.ctx, first.id, adapter=FakeWordPress())
    second = approved(db, w, FakeWordPress())
    with pytest.raises(AppError, match="Daily"):
        ex.queue_change(db, w.ctx, second.id)


def test_outreach_requires_reviewed_consent_and_frequency_cap(workspace, db):
    w = workspace
    lead, _, token = captured(db, w)
    ex.save_lead_policy(db, w.ctx, {"sender_identity": "reviews@agency.test"})
    args = {"subject": "Requested review", "body": "Here is your requested follow-up", "approval_reason": "Requested and reviewed",
            "idempotency_key": "one"}
    with pytest.raises(AppError, match="verified"):
        ex.queue_outreach(db, w.ctx, lead.id, **args)
    ex.verify_lead(db, w.ctx.tenant.id, token)
    row = ex.queue_outreach(db, w.ctx, lead.id, **args)
    assert ex.queue_outreach(db, w.ctx, lead.id, **args).id == row.id
    with pytest.raises(AppError, match="frequency"):
        ex.queue_outreach(db, w.ctx, lead.id, **{**args, "idempotency_key": "two"})
    sent = []
    ex.process_delivery(db, w.ctx, row.id, sender=lambda *_: sent.append(True))
    assert sent == [True] and row.state == "sent"


def test_outreach_rechecks_approval_and_sender_before_delivery(workspace, db):
    w = workspace
    lead, _, token = captured(db, w)
    ex.verify_lead(db, w.ctx.tenant.id, token)
    policy = ex.save_lead_policy(db, w.ctx, {"sender_identity": "reviews@agency.test"})
    row = ex.queue_outreach(db, w.ctx, lead.id, subject="Requested review", body="Requested follow-up",
                           approval_reason="Reviewed", idempotency_key="one")
    policy.sender_identity = "different@agency.test"
    db.commit()
    sent = []
    ex.process_delivery(db, w.ctx, row.id, sender=lambda *_: sent.append(True))
    assert not sent and row.state == "blocked_configuration" and row.attempts == 0


def test_notification_email_preferences_are_rechecked(workspace, db):
    w = workspace
    ex.set_notification_preferences(db, w.ctx, email_enabled=True, events=["task_assigned"])
    notification = ex.notify_member(db, w.ctx, w.ctx.user.id, "task_assigned", "A review is ready", {}, "task:one")
    db.commit()
    email = db.scalar(select(Delivery).where(Delivery.kind == "notification_email"))
    assert notification.state == "sent" and email.state == "queued"
    ex.set_notification_preferences(db, w.ctx, email_enabled=False, events=["task_assigned"])
    sent = []
    ex.process_delivery(db, w.ctx, email.id, sender=lambda *_: sent.append(True))
    assert email.state == "cancelled" and not sent


def test_weekly_digest_is_idempotent_and_sends_only_with_current_preference(workspace, db):
    w = workspace
    ex.set_notification_preferences(db, w.ctx, email_enabled=True, events=["weekly_digest"], digest="weekly")
    monday = datetime(2026, 11, 2, 10, tzinfo=UTC)
    ex.queue_service_digests(db, w.ctx.tenant, at=monday)
    ex.queue_service_digests(db, w.ctx.tenant, at=monday)
    db.commit()
    assert db.scalar(select(func.count()).select_from(Delivery)) == 2
    email = db.scalar(select(Delivery).where(Delivery.kind == "notification_email"))
    sent = []
    ex.process_delivery(db, w.ctx, email.id, sender=lambda *_: sent.append(True))
    assert email.state == "sent" and sent == [True]


def test_lead_report_refuses_to_invent_an_audit(workspace, db):
    lead, _, _ = captured(db, workspace)
    with pytest.raises(AppError, match="no authorized audit"):
        ex.lead_report(db, workspace.ctx, lead.id)


def schema_proposal(db, w):
    from sve.intelligence import generate_schema
    from sve.intelligence_models import BrandKnowledge, ContentAsset

    facts = [{"key": "name", "value": "Verified service information.", "source": {"url": BEFORE["link"]}}]
    brand = BrandKnowledge(tenant_id=w.ctx.tenant.id, site_id=w.site.id, version=1, state="approved", facts=facts)
    db.add(brand)
    db.flush()
    brief = {"schema_kind": "Organization", "entity_id": BEFORE["link"] + "#organization", "mappings": {"name": "name"},
             "visible_text": "Verified service information.", "before": None}
    result = generate_schema(brief["schema_kind"], brief["entity_id"], brief["mappings"], facts, brief["visible_text"])
    asset = ContentAsset(tenant_id=w.ctx.tenant.id, site_id=w.site.id, brand_id=brand.id, kind="schema", state="approved",
                         title="Organization facts", target_url=BEFORE["link"], brief=brief, body=json.dumps(result["jsonld"]),
                         validation=result, reviewed_by=w.reviewer.user.id, reviewed_at=ex.now())
    db.add(asset)
    db.flush()
    w.policy.allowed_actions = [*w.policy.allowed_actions, "schema_deploy"]
    db.commit()
    content = BEFORE["content"] + '<script type="application/ld+json">' + asset.body + "</script>"
    p = ex.propose_change(db, w.ctx, site_id=w.site.id, connection_id=w.connection.id, action="schema_deploy", resource_id=42,
                          title="Reviewed organization schema", rationale="Reflect visible approved facts", evidence=[
                              {**EVIDENCE[0], "schema_asset_id": str(asset.id)}], proposed={"content": content},
                          idempotency_key=str(uuid.uuid4()))
    return p, asset, brand


def test_schema_deployment_requires_approved_exact_facts_and_preserves_visible_content(workspace, db):
    w = workspace
    p, asset, _ = schema_proposal(db, w)
    adapter = FakeWordPress()
    ex.preview_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "awaiting_approval" and p.risk == "red", p.validations
    ex.approve_change(db, w.reviewer, p.id, "Reviewed exact schema deployment and visible facts")
    ex.queue_change(db, w.ctx, p.id)
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "completed" and asset.body in adapter.current["content"]
    ex.rollback_change(db, w.ctx, p.id, "Restore schema before further review", adapter=adapter)
    assert p.state == "rolled_back" and adapter.current["content"] == BEFORE["content"]


def test_schema_source_revocation_blocks_before_write(workspace, db):
    w = workspace
    p, _, brand = schema_proposal(db, w)
    adapter = FakeWordPress()
    ex.preview_change(db, w.ctx, p.id, adapter=adapter)
    ex.approve_change(db, w.reviewer, p.id, "Reviewed schema")
    ex.queue_change(db, w.ctx, p.id)
    brand.state = "draft"
    db.commit()
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes


def test_schema_deployment_rejects_visible_edits_and_injected_executable_script(workspace, db):
    w = workspace
    p, _, _ = schema_proposal(db, w)
    p.proposed = {"content": p.proposed["content"].replace("Verified service information.", "Invented information.")}
    db.commit()
    ex.preview_change(db, w.ctx, p.id, adapter=FakeWordPress())
    assert p.state == "blocked_validation"
    assert any(c["check"] == "visible_content_unchanged" and not c["passed"] for c in p.validations)
    checks = ex.validate_change("schema_deploy", BEFORE, {"content": BEFORE["content"] + '<script>alert(1)</script>'}, EVIDENCE)
    assert any(c["check"] == "content_markup" and not c["passed"] for c in checks)


def test_pause_raised_during_preflight_read_prevents_write(workspace, db):
    w = workspace
    adapter = FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)

    def paused_read(_):
        tenancy.set_pause(db, w.ctx, scope="site", site_id=w.site.id, kind="execute", reason="Pause during remote read")
        return copy.deepcopy(BEFORE)

    adapter.read = paused_read
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes


def test_equal_timestamp_billing_events_need_current_provider_reconciliation(workspace, db, monkeypatch):
    w = workspace
    ex.apply_billing_event(db, billing_event(w.ctx.tenant.id), {"pro": "price_pro"})
    result = ex.apply_billing_event(db, billing_event(w.ctx.tenant.id, id="evt_equal", status="canceled"), {"pro": "price_pro"})
    assert result["status"] == "needs_reconciliation" and w.ctx.tenant.plan == "free"
    monkeypatch.setenv("SVE_BILLING_ENABLED", "true")
    monkeypatch.setenv("SVE_STRIPE_SECRET_KEY", "sk_fixture")
    monkeypatch.setenv("SVE_STRIPE_PRICE_MAP", '{"pro":"price_pro"}')
    calls = []

    class CurrentSubscription:
        def request(self, method, url, **kwargs):
            calls.append((method, url))
            return httpx.Response(200, json=billing_event(w.ctx.tenant.id)["data"]["object"])

    result = ex.reconcile_subscription(db, w.ctx, transport=CurrentSubscription())
    assert result["status"] == "applied" and w.ctx.tenant.plan == "pro"
    assert calls == [("GET", "https://api.stripe.com/v1/subscriptions/sub_1")]


def test_recommendations_expose_plan_evidence_and_existing_task_dependencies(workspace, db):
    w = workspace
    finding = Finding(tenant_id=w.ctx.tenant.id, site_id=w.site.id, fingerprint="one", rule_id="ONP-001", rule_version="1",
                      category="onpage", severity="high", confidence=0.9, title="Missing title", target=BEFORE["link"],
                      evidence=EVIDENCE, observation="Title was absent in the fetched response", recommendation="Add accurate title",
                      validation_method="Fetch again", fix_risk="amber", effort="low", priority=80,
                      score_explanation=[{"factor": "confidence", "value": 0.9}])
    db.add(finding)
    db.commit()
    prerequisite = ex.create_task(db, w.ctx, title="Confirm page intent", acceptance_criteria="Source verified")
    task = ex.create_task(db, w.ctx, title="Review title", acceptance_criteria="Title evidence", dependencies=[prerequisite.id],
                          source_key=f"finding:{finding.id}")
    recommended = ex.recommend_next_actions(db, w.ctx)
    assert len(recommended) == 1 and recommended[0]["existing_task_id"] == str(task.id)
    assert recommended[0]["depends_on"][0]["task_id"] == str(prerequisite.id)
    assert recommended[0]["plan"] == "pro" and recommended[0]["evidence"] == EVIDENCE


def test_crm_retries_are_bounded_and_do_not_duplicate_events(workspace, db):
    w = workspace
    lead, _, token = captured(db, w)
    ex.verify_lead(db, w.ctx.tenant.id, token)
    connection = integrations.create_connection(db, w.ctx, w.site.id, "webhook", "CRM fixture",
                                                {"endpoint": "https://crm.test/events"}, {"signing_secret": "fixture-signing-key"},
                                                ["leads.write"])
    ex.save_lead_policy(db, w.ctx, {"crm_connection_id": connection.id, "crm_fields": ["email", "status"]})
    row = ex.route_lead(db, w.ctx, lead.id)
    assert ex.route_lead(db, w.ctx, lead.id).id == row.id
    calls = []

    def temporary_failure(_lead, delivery, _policy):
        calls.append(delivery.id)
        raise integrations.ProviderFailure("rate_limited", "Fixture limit", retry_after_s=120)

    for attempt in range(3):
        row.run_after = ex.now() - timedelta(seconds=1)
        db.commit()
        ex.process_delivery(db, w.ctx, row.id, sender=temporary_failure)
        assert row.state == ("retry" if attempt < 2 else "dead_letter")
    assert calls == [row.id] * 3 and row.sent_at is None


def test_attribution_requires_evidence_and_keeps_unknown_distinct(workspace, db):
    w = workspace
    lead, _, _ = captured(db, w)
    with pytest.raises(AppError, match="source and evidence"):
        ex.attribute_lead(db, w.ctx, lead.id, event="sale", relation="sourced", source="", occurred_at=ex.now(), evidence=[])
    ex.attribute_lead(db, w.ctx, lead.id, event="booked_call", relation="unknown", source="", occurred_at=ex.now(), evidence=[])
    ex.attribute_lead(db, w.ctx, lead.id, event="audit_signup", relation="influenced", source="consented form",
                      occurred_at=ex.now(), evidence=[{"source": LEAD["source_url"], "event_id": "form-1"}])
    assert [a["relation"] for a in lead.attribution] == ["unknown", "influenced"]


def test_internal_notes_are_hidden_from_client_viewers(workspace, db, make_user):
    from sve.execution_api import notes

    w = workspace
    task = ex.create_task(db, w.ctx, title="Client review")
    ex.add_note(db, w.ctx, task.id, text="Private operator decision", kind="decision")
    public = ex.add_note(db, w.ctx, task.id, text="Agreed next step", kind="next_step", client_visible=True)
    user, _ = make_user("viewer@example.com", org="Viewer workspace")
    tenancy.context_for(db, w.ctx.user, w.ctx.tenant.id)
    tenancy.add_member(db, w.ctx, user.email, "viewer")
    viewer_ctx = tenancy.context_for(db, user, w.ctx.tenant.id)
    result = notes(task.id, viewer_ctx, db)
    assert len(result) == 1 and result[0]["id"] == public.id


def test_authorized_lead_audit_keeps_unverified_site_page_cap(workspace, db):
    w = workspace
    lead, _, token = captured(db, w)
    with pytest.raises(AppError, match="verified"):
        ex.lead_audit(db, w.ctx, lead.id)
    ex.verify_lead(db, w.ctx.tenant.id, token)
    run = ex.lead_audit(db, w.ctx, lead.id)
    assert run.tenant_id == w.ctx.tenant.id and run.site_id == lead.audit_site_id
    assert run.config["max_pages"] <= tenancy.UNVERIFIED_MAX_PAGES
    assert run.state == "queued"


@pytest.mark.parametrize("head", ['<meta name="robots" content="noindex">', '<link rel="canonical" href="https://clean.test/other/">'])
def test_public_preflight_rejects_existing_index_or_canonical_conflicts(head):
    from fixtures.sites import FixtureWeb, R

    web = FixtureWeb({"clean.test": {"/robots.txt": R(status=404), "/about/": R(body=f"<html><head>{head}</head><body>Visible</body></html>")}})
    fetcher = web.fetcher()
    try:
        checks = ex.publication_preflight({**BEFORE, "status": "publish"}, {"title": "Edited"}, "https://clean.test", fetcher=fetcher)
    finally:
        fetcher.close()
    assert any(c["check"] == "public_target_preflight" and not c["passed"] for c in checks)


def test_public_preflight_checks_new_internal_targets_and_bounded_redirects():
    from fixtures.sites import FixtureWeb, R, redirect

    web = FixtureWeb({"clean.test": {"/robots.txt": R(status=404), "/old/": redirect("/good/"),
                                    "/good/": R(body="<p>Valid destination</p>"), "/missing/": R(status=404)}})
    fetcher = web.fetcher()
    try:
        checks = ex.publication_preflight(BEFORE, {"content": '<a href="/old/">Good</a><a href="/missing/">Missing</a>'},
                                          "https://clean.test", fetcher=fetcher)
    finally:
        fetcher.close()
    links = {c["url"]: c for c in checks if c["check"] == "new_internal_link"}
    assert links["https://clean.test/old/"]["passed"] and links["https://clean.test/old/"]["final_url"].endswith("/good/")
    assert not links["https://clean.test/missing/"]["passed"]
    assert len(web.requests) == 4


def test_preflight_never_follows_private_redirects_or_robots_disallowed_targets():
    from fixtures.sites import FixtureWeb, R, redirect

    web = FixtureWeb({"clean.test": {"/robots.txt": R(body="User-agent: *\nDisallow: /private/", ctype="text/plain"),
                                    "/unsafe/": redirect("https://127.0.0.1/secret")}})
    fetcher = web.fetcher()
    try:
        checks = ex.publication_preflight(BEFORE, {"content": '<a href="/private/">Private</a><a href="/unsafe/">Unsafe</a>'},
                                          "https://clean.test", fetcher=fetcher)
    finally:
        fetcher.close()
    links = [c for c in checks if c["check"] == "new_internal_link"]
    assert len(links) == 2 and not any(c["passed"] for c in links)
    assert {request.url.path for request in web.requests} == {"/robots.txt", "/unsafe/"}


def test_new_draft_defers_public_target_and_preflight_link_budget_needs_no_network():
    from fixtures.sites import FixtureWeb

    web = FixtureWeb({"clean.test": {}})
    fetcher = web.fetcher()
    try:
        checks = ex.publication_preflight({"status": "absent"}, {"content": '<h2 id="intro">Intro</h2><a href="#intro">Jump</a>'},
                                          "https://clean.test", fetcher=fetcher)
        assert checks[0]["passed"] and checks[0]["deferred"]
        content = "".join(f'<a href="/page-{i}/">Page</a>' for i in range(11))
        checks = ex.publication_preflight(BEFORE, {"content": content}, "https://clean.test", fetcher=fetcher)
        assert not checks[0]["passed"] and "at most 10" in checks[0]["detail"]
    finally:
        fetcher.close()
    assert not web.requests


def test_preflight_respects_customer_no_go_paths():
    from fixtures.sites import FixtureWeb, R

    web = FixtureWeb({"clean.test": {"/robots.txt": R(status=404)}})
    fetcher = web.fetcher()
    try:
        checks = ex.publication_preflight(BEFORE, {"content": '<a href="/private/report">Restricted</a>'},
                                          "https://clean.test", excluded_paths=["/private/"], fetcher=fetcher)
    finally:
        fetcher.close()
    assert any(not check["passed"] and "no-go" in check["detail"] for check in checks)
    assert [request.url.path for request in web.requests] == ["/robots.txt"]


def test_execution_rechecks_public_preflight_and_preserves_failure_details(workspace, db):
    w = workspace
    adapter = FakeWordPress()
    p = approved(db, w, adapter)
    ex.queue_change(db, w.ctx, p.id)
    adapter.preflight = lambda *_: [{"check": "new_internal_link", "passed": False, "detail": "Target became unavailable"}]
    ex.execute_change(db, w.ctx, p.id, adapter=adapter)
    assert p.state == "blocked_permission" and not adapter.writes
    assert "Target became unavailable" in p.last_error


def test_approval_notifications_only_target_independent_reviewers_and_deduplicate_preview(workspace, db):
    w = workspace
    ex.set_notification_preferences(db, w.reviewer, email_enabled=False, events=["approval_required"])
    p = proposal(db, w)
    ex.preview_change(db, w.ctx, p.id, adapter=FakeWordPress())
    ex.preview_change(db, w.ctx, p.id, adapter=FakeWordPress())
    notifications = db.scalars(select(Delivery).where(Delivery.kind == "notification")).all()
    assert len(notifications) == 1 and notifications[0].payload["recipient_id"] == str(w.reviewer.user.id)
    assert notifications[0].payload["event"] == "approval_required"


def test_lead_suppression_hash_survives_session_secret_rotation(monkeypatch):
    monkeypatch.setenv("SVE_LEAD_HASH_KEY", "separate-stable-lead-key-" + "x" * 32)
    before = ex.email_hash(" Contact@Example.test ")
    monkeypatch.setattr(ex.get_settings(), "secret_key", "rotated-session-secret-" + "z" * 32)
    assert ex.email_hash("contact@example.test") == before


def test_production_capture_requires_independent_strong_hash_key(workspace, db, monkeypatch):
    monkeypatch.setattr(ex.get_settings(), "env", "prod")
    monkeypatch.delenv("SVE_LEAD_HASH_KEY", raising=False)
    with pytest.raises(AppError, match="dedicated SVE_LEAD_HASH_KEY"):
        lead_policy(db, workspace)
    monkeypatch.setenv("SVE_LEAD_HASH_KEY", ex.get_settings().secret_key)
    with pytest.raises(AppError, match="independent of the session secret"):
        ex.email_hash("contact@example.test")
    monkeypatch.setenv("SVE_LEAD_HASH_KEY", "short-key")
    with pytest.raises(AppError, match="at least 32"):
        ex.email_hash("contact@example.test")
