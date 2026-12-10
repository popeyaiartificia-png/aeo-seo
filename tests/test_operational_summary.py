from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from sve import auth, operations, tenancy
from sve.errors import AppError
from sve.execution_models import UsageEvent
from sve.integrations_models import Connection, SyncRun
from sve.intelligence_models import ModelInvocation, ModelPolicy, PromptVersion
from sve.models import CrawlRun, Job


def test_quota_values_preserve_only_bounded_finite_numeric_counters():
    value = operations.quota_numbers({"tokensPerDay": {"consumed": 20, "remaining": 100},
        "access_token": "must-not-leak", "invalid": float("nan"), "flag": True})
    assert value == {"tokensPerDay": {"consumed": 20, "remaining": 100}}


def test_operational_window_is_scoped_and_keeps_unknown_quota_and_estimates_distinct(db, make_user):
    owner, tenant = make_user()
    ctx = tenancy.context_for(db, owner, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://operations.test", authorized=True)
    for kind, state in [("crawl", "succeeded"), ("crawl", "failed"), ("crawl", "queued"), ("model", "partial")]:
        db.add(Job(tenant_id=tenant.id, kind=kind, state=state))
    db.add(Job(tenant_id=tenant.id, kind="crawl", state="dead_letter", created_at=auth.utcnow() - timedelta(days=3)))
    db.add(CrawlRun(tenant_id=tenant.id, site_id=site.id, state="failed"))
    policy = ModelPolicy(tenant_id=tenant.id, task="draft", monthly_budget_cents=100)
    prompt = PromptVersion(tenant_id=tenant.id, task="draft", version=1, instructions="Fixture instructions", owner_id=owner.id)
    db.add_all([policy, prompt])
    db.flush()
    db.add_all([ModelInvocation(tenant_id=tenant.id, policy_id=policy.id, prompt_id=prompt.id, task="draft",
        state="needs_review", charged_cents=7, elapsed_ms=100), ModelInvocation(tenant_id=tenant.id, policy_id=policy.id,
        prompt_id=prompt.id, task="draft", state="failed", charged_cents=3), ModelInvocation(tenant_id=tenant.id,
        policy_id=policy.id, prompt_id=prompt.id, task="draft", state="reserved", reserved_cents=20)])
    db.add(UsageEvent(tenant_id=tenant.id, metric="model_calls", quantity=2, cost_usd=0.10,
        source="model_rate_card_estimate", idempotency_key="fixture-cost"))
    known = Connection(tenant_id=tenant.id, site_id=site.id, provider="ga4", name="Known quota", status="connected",
                       credentials_enc="secret-credentials-never-returned")
    unknown = Connection(tenant_id=tenant.id, site_id=site.id, provider="gsc", name="No measured quota", status="unverified")
    db.add_all([known, unknown])
    db.flush()
    db.add(SyncRun(tenant_id=tenant.id, connection_id=known.id, state="succeeded", idempotency_key="quota",
        created_at=auth.utcnow() - timedelta(days=3), finished_at=auth.utcnow() - timedelta(days=3),
        source_metadata={"quota": {"tokensPerDay": {"remaining": 123, "consumed": 7}, "access_token": "private"}}))
    db.add(SyncRun(tenant_id=tenant.id, connection_id=unknown.id, state="failed", idempotency_key="no-quota"))
    db.commit()
    result = operations.health_summary(db, ctx)
    crawl = next(row for row in result["jobs_by_kind"] if row["kind"] == "crawl")
    assert crawl["failure_rate"] == 0.5 and crawl["terminal_count"] == 2
    assert "dead_letter" not in crawl["counts"]
    assert result["crawls"]["failed"] == 1
    assert result["models"]["failure_rate"] == 0.5 and result["models"]["terminal_count"] == 2
    assert result["models"]["charged_cents"] == 10 and result["models"]["reserved_cents"] == 20
    assert result["models"]["average_observed_ms"] == 100
    assert "not provider invoices" in result["models"]["cost_method"]
    assert result["cost_records"][0]["recorded_usd"] == 0.1
    providers = {row["provider"]: row for row in result["providers"]}
    assert providers["ga4"]["quota"] == {"tokensPerDay": {"remaining": 123, "consumed": 7}}
    assert providers["ga4"]["quota_stale"] is True
    assert providers["gsc"]["quota_state"] == "unavailable" and providers["gsc"]["quota"] is None
    assert result["http"] == {"scope": "platform operator only"}
    with pytest.raises(AppError, match="role"):
        operations.health_summary(db, replace(ctx, role="viewer"))
    other, other_tenant = make_user("other-operations@example.com")
    other_ctx = tenancy.context_for(db, other, other_tenant.id)
    other_result = operations.health_summary(db, other_ctx)
    assert other_result["jobs_by_kind"] == [] and other_result["providers"] == []
    assert other_result["models"]["failure_rate"] is None
    assert other_result["models"]["average_observed_ms"] is None


def test_operational_ui_renders_named_summary_and_absence(client, make_user, login):
    _, tenant = make_user()
    login()
    response = client.get(f"/t/{tenant.id}/workflows?area=operations")
    assert response.status_code == 200
    for label in ["Operational activity", "Models and recorded cost", "Provider health and quota", "No configured provider connections"]:
        assert label in response.text


def test_conflicting_reviewer_decisions_keep_requirement_open(db, make_user):
    owner, tenant = make_user()
    ctx = tenancy.context_for(db, owner, tenant.id)
    for role, decision in [("engineering", "accepted"), ("qa", "rejected"), ("security", "deferred")]:
        operations.record_acceptance(db, ctx, operations.ReviewIn(requirement_id="PLT-001", decision=decision,
            reviewer_role=role, evidence="Actual fixture evidence for independently recorded decisions"))
    review = operations.release_review(db, ctx)
    assert review["accepted_count"] == 0 and "PLT-001" in review["open_p0"]
    operations.record_acceptance(db, ctx, operations.ReviewIn(requirement_id="PLT-001", decision="accepted",
        reviewer_role="qa", evidence="QA fixture regression checks have now passed"))
    assert operations.release_review(db, ctx)["accepted_count"] == 0  # security deferral still blocks
    operations.record_acceptance(db, ctx, operations.ReviewIn(requirement_id="PLT-001", decision="accepted",
        reviewer_role="security", evidence="Security fixture evidence has now been reviewed"))
    review = operations.release_review(db, ctx)
    assert review["accepted_count"] == 1 and "PLT-001" not in review["open_p0"]
    assert "not the repository release gate" in review["note"]
