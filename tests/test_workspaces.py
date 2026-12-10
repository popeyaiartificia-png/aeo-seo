import json

import pytest
from conftest import csrf_of
from sqlalchemy import select

from sve import execution, integrations, tenancy
from sve.errors import AppError
from sve.execution_models import ChangeProposal, Delivery, Lead, LeadPolicy, NotificationPreference, ServiceTask
from sve.intelligence_models import BrandKnowledge, ContentAsset
from sve.models import Membership


@pytest.mark.parametrize("area", ["changes", "managed", "leads", "progress", "operations"])
def test_delivery_pages_render(client, make_user, login, area):
    _, tenant = make_user()
    login()
    response = client.get(f"/t/{tenant.id}/workflows?area={area}")
    assert response.status_code == 200, response.text
    assert 'name="csrf"' in response.text


def test_managed_task_journey_and_csrf(client, db, make_user, login):
    _, tenant = make_user()
    login()
    path = f"/t/{tenant.id}/workflows"
    form = {"action": "task", "area": "managed", "title": "Review audit evidence", "description": "Check findings",
            "kind": "review", "priority": "normal", "acceptance_criteria": "Each finding has current evidence", "form_key": "one"}
    assert client.post(path, data=form).status_code == 403
    page = client.get(path + "?area=managed")
    response = client.post(path, data={**form, "csrf": csrf_of(page.text)})
    assert response.status_code == 200 and "Review audit evidence" in response.text
    assert db.scalar(select(ServiceTask.title)) == "Review audit evidence"


@pytest.fixture
def delivery_workspace(db, make_user, login, monkeypatch):
    monkeypatch.setenv("SVE_EMAIL_DELIVERY_ENABLED", "false")
    monkeypatch.setenv("SVE_BILLING_ENABLED", "false")
    user, tenant = make_user()
    tenant.plan = "pro"
    db.commit()
    ctx = tenancy.context_for(db, user, tenant.id)
    login()
    return ctx


def submit(client, tenant_id, area, action, **fields):
    path = f"/t/{tenant_id}/workflows"
    page = client.get(path + f"?area={area}")
    assert page.status_code == 200, page.text
    return client.post(path, data={"csrf": csrf_of(page.text), "area": area, "action": action, **fields})


def configure_capture(client, ctx):
    response = submit(client, ctx.tenant.id, "leads", "lead_policy", capture_enabled="on", permitted_sources="website_form",
                      purpose="Requested website audit", privacy_notice_url="https://agency.test/privacy",
                      jurisdiction_policy="Consent-only review approved", sender_identity="reviews@agency.test",
                      max_contacts="1", retention_days="90", crm_fields="email, name, status")
    assert response.status_code == 200, response.text


def capture_request(client, ctx):
    response = submit(client, ctx.tenant.id, "leads", "capture_lead", name="Interested contact", email="lead@customer.test",
                      company="Customer", website="https://customer.test/", goal="Improve useful enquiries",
                      source="website_form", source_url="https://agency.test/audit", consent="on", notice_version="v1",
                      contact_opt_in="on", audit_authorized="on")
    assert response.status_code == 200, response.text
    return response


def test_lead_policy_capture_attribution_and_suppression_journey(client, db, delivery_workspace):
    ctx = delivery_workspace
    configure_capture(client, ctx)
    response = capture_request(client, ctx)
    assert "Email is disabled or awaiting SMTP setup" in response.text
    lead = db.scalar(select(Lead).where(Lead.tenant_id == ctx.tenant.id))
    assert lead.status == "pending_verification" and lead.consent["notice_version"] == "v1"
    assert db.get(LeadPolicy, ctx.tenant.id).capture_enabled
    response = submit(client, ctx.tenant.id, "leads", "lead_attribution", lead_id=str(lead.id), event="booked_call",
                      relation="unknown", occurred_at="2026-11-02T12:00", attribution_source="", evidence_source="", evidence_reference="")
    assert response.status_code == 200 and "Unknown source" in response.text
    db.refresh(lead)
    assert lead.attribution[0]["relation"] == "unknown"
    response = submit(client, ctx.tenant.id, "leads", "lead_suppress", lead_id=str(lead.id), reason="Contact opted out")
    assert response.status_code == 200 and "Contact suppressed" in response.text
    db.refresh(lead)
    assert lead.status == "suppressed"
    assert db.scalar(select(Delivery).where(Delivery.lead_id == lead.id)).state == "cancelled"


def test_lead_form_cannot_omit_consent_or_bypass_verification(client, db, delivery_workspace):
    ctx = delivery_workspace
    configure_capture(client, ctx)
    response = submit(client, ctx.tenant.id, "leads", "capture_lead", email="lead@customer.test", website="https://customer.test",
                      source="website_form", source_url="https://agency.test/form", notice_version="v1")
    assert response.status_code == 422
    assert db.scalar(select(Lead)) is None
    capture_request(client, ctx)
    lead = db.scalar(select(Lead))
    assert submit(client, ctx.tenant.id, "leads", "lead_audit", lead_id=str(lead.id)).status_code == 409
    report = client.get(f"/t/{ctx.tenant.id}/workflows?area=leads&report_id={lead.id}")
    assert report.status_code == 200 and "no authorized audit" in report.text


def test_verified_lead_audit_and_crm_controls_queue_without_network(client, db, delivery_workspace):
    ctx = delivery_workspace
    configure_capture(client, ctx)
    capture_request(client, ctx)
    lead = db.scalar(select(Lead))
    delivery = db.scalar(select(Delivery).where(Delivery.lead_id == lead.id))
    token = execution._secret_box().decrypt(delivery.payload["token_enc"].encode()).decode()
    execution.verify_lead(db, ctx.tenant.id, token)
    result = submit(client, ctx.tenant.id, "leads", "lead_audit", lead_id=str(lead.id))
    assert result.status_code == 200 and "sample audit queued" in result.text
    db.refresh(lead)
    connection = integrations.create_connection(db, ctx, lead.audit_site_id, "webhook", "CRM review destination",
                                                {"endpoint": "https://crm.test/events"}, {"signing_secret": "fixture-signing-key"},
                                                ["leads.write"])
    execution.save_lead_policy(db, ctx, {"crm_connection_id": connection.id})
    result = submit(client, ctx.tenant.id, "leads", "lead_route", lead_id=str(lead.id), owner_id=str(ctx.user.id))
    assert result.status_code == 200 and "Delivery queued" in result.text
    assert db.scalar(select(Delivery).where(Delivery.kind == "crm_handoff")).state == "queued"


def test_progress_renders_named_usage_and_preferences_without_json_serialization(client, db, delivery_workspace):
    ctx = delivery_workspace
    execution.meter_usage(db, ctx.tenant.id, "model_calls", 2, source="fixture_rate_card", key="fixture", cost_usd=0.02)
    db.commit()
    page = client.get(f"/t/{ctx.tenant.id}/workflows?area=progress")
    assert page.status_code == 200, page.text
    assert "Setup progress" in page.text and "Plan comparison" in page.text and "Recorded usage" in page.text
    assert "$0.0200" in page.text and "fixture_rate_card" in page.text
    assert '<pre>' not in page.text and 'value="checkout"' not in page.text
    result = submit(client, ctx.tenant.id, "progress", "notification_preferences", email_enabled="on", digest="weekly",
                    notify_task_assigned="on", notify_weekly_digest="on")
    assert result.status_code == 200
    preferences = db.scalar(select(NotificationPreference))
    assert preferences.email_enabled and set(preferences.events) == {"task_assigned", "weekly_digest"}
    assert db.scalar(select(Delivery)) is None


def test_schema_proposal_form_binds_asset_and_named_review(client, db, delivery_workspace):
    ctx = delivery_workspace
    site = tenancy.create_site(db, ctx, url="https://clean.test/", authorized=True)
    connection = integrations.create_connection(db, ctx, site.id, "wordpress", "Staging WordPress",
                                                {"base_url": "https://clean.test"},
                                                {"username": "editor", "application_password": "fixture-password"},
                                                ["posts.read", "posts.write"])
    brand = BrandKnowledge(tenant_id=ctx.tenant.id, site_id=site.id, version=1, state="approved", facts=[])
    db.add(brand)
    db.flush()
    asset = ContentAsset(tenant_id=ctx.tenant.id, site_id=site.id, brand_id=brand.id, kind="schema", state="approved",
                         title="Organization schema", target_url="https://clean.test/about/", body=json.dumps({"@type": "Organization"}))
    db.add(asset)
    db.commit()
    fields = {"site_id": str(site.id), "connection_id": str(connection.id), "change_action": "schema_deploy", "resource_id": "42",
              "title": "Schema deployment", "content": '<p>Existing text</p><script type="application/ld+json">{}</script>',
              "rationale": "Reviewed structured data", "source": asset.target_url, "observation": "Visible business facts",
              "observed_at": "2026-11-02T10:00:00Z", "schema_asset_id": str(asset.id), "form_key": "schema-form"}
    assert submit(client, ctx.tenant.id, "changes", "proposal", **fields).status_code == 422
    response = submit(client, ctx.tenant.id, "changes", "proposal", **fields, reviewed_by="Named reviewer", content_validated="on")
    assert response.status_code == 200, response.text
    change = db.scalar(select(ChangeProposal))
    assert set(change.proposed) == {"content"} and change.state == "proposed"
    assert change.evidence[0]["schema_asset_id"] == str(asset.id) and change.evidence[0]["reviewed_by"] == "Named reviewer"


def test_billing_ui_requires_configuration_explicit_intent_and_safe_provider_url(client, db, delivery_workspace, monkeypatch):
    from sve.workspace import _provider_redirect

    ctx = delivery_workspace
    called = []
    monkeypatch.setenv("SVE_BILLING_ENABLED", "true")
    monkeypatch.setenv("SVE_STRIPE_SECRET_KEY", "fixture-key")
    monkeypatch.setenv("SVE_STRIPE_WEBHOOK_SECRET", "fixture-webhook-key")
    monkeypatch.setenv("SVE_STRIPE_PRICE_MAP", '{"pro":"price_fixture"}')
    monkeypatch.setattr(execution, "create_checkout", lambda *a, **k: called.append(k) or {"url": "https://checkout.stripe.com/c/pay/fixture"})
    path = f"/t/{ctx.tenant.id}/workflows"
    page = client.get(path + "?area=progress")
    assert 'value="checkout"' in page.text
    body = {"csrf": csrf_of(page.text), "area": "progress", "action": "checkout", "plan": "pro", "form_key": "checkout-fixture"}
    assert client.post(path, data=body).status_code == 422 and not called
    response = client.post(path, data={**body, "billing_ack": "on"}, follow_redirects=False)
    assert response.status_code == 200 and 'href="https://checkout.stripe.com/c/pay/fixture"' in response.text
    assert "Continue to Stripe" in response.text and "form-action 'self'" in response.headers["content-security-policy"]
    assert len(called) == 1
    with pytest.raises(AppError, match="unexpected destination"):
        _provider_redirect("https://checkout.stripe.com.evil.test/payment")


def test_viewer_cannot_access_leads_or_change_billing_and_never_sees_usage(client, db, delivery_workspace):
    ctx = delivery_workspace
    membership = db.scalar(select(Membership).where(Membership.tenant_id == ctx.tenant.id, Membership.user_id == ctx.user.id))
    membership.role = "viewer"
    db.commit()
    path = f"/t/{ctx.tenant.id}/workflows"
    assert client.get(path + "?area=leads").status_code == 403
    page = client.get(path + "?area=progress")
    assert page.status_code == 200 and "Recorded usage" not in page.text and 'value="checkout"' not in page.text
    response = client.post(path, data={"csrf": csrf_of(page.text), "area": "progress", "action": "checkout",
                                      "plan": "pro", "form_key": "forbidden", "billing_ack": "on"})
    assert response.status_code == 403


def test_crawl_settings_validate_no_go_paths_and_preserve_existing_policy(client, db, delivery_workspace):
    ctx = delivery_workspace
    site = tenancy.create_site(db, ctx, url="https://clean.test", authorized=True,
                               profile={"audit_images": True, "excluded_paths": ["/private/"], "business_note": "Keep this"})
    result = submit(client, ctx.tenant.id, "progress", "crawl_settings", site_id=str(site.id), render_mode="raw", tags="pilot")
    assert result.status_code == 200
    db.refresh(site)
    assert site.profile["audit_images"] and site.profile["excluded_paths"] == ["/private/"]
    result = submit(client, ctx.tenant.id, "progress", "crawl_settings", site_id=str(site.id), render_mode="raw", tags="pilot",
                    crawl_policy_present="1", excluded_paths="/account/, /checkout/")
    assert result.status_code == 200
    db.refresh(site)
    assert not site.profile["audit_images"] and site.profile["excluded_paths"] == ["/account/", "/checkout/"]
    assert site.profile["business_note"] == "Keep this"
    result = submit(client, ctx.tenant.id, "progress", "crawl_settings", site_id=str(site.id), render_mode="raw", tags="pilot",
                    crawl_policy_present="1", excluded_paths="/../secret")
    assert result.status_code == 422
