"""Tenant exports are portable sanitized copies; deletion remains scoped and cascades workflow data."""

import json
import uuid

import pytest
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from sve import integrations, tenancy
from sve.errors import AppError
from sve.execution_models import Delivery, Lead
from sve.integrations_models import Connection, OAuthState, WebhookReceipt
from sve.models import AuditEvent, Base, Job, Tenant, User


def workspace(db, make_user, email):
    user, tenant = make_user(email=email)
    ctx = tenancy.context_for(db, user, tenant.id)
    site = tenancy.create_site(db, ctx, url="https://example.com", authorized=True)
    return ctx, site


def test_tenant_export_removes_nested_credentials_and_auth_hashes_without_mutating_records(db, make_user):
    ctx, site = workspace(db, make_user, "export@example.com")
    connection = integrations.create_connection(
        db,
        ctx,
        site.id,
        "webhook",
        "CRM",
        {"endpoint": "https://crm.example/ingest"},
        {"signing_secret": "stored-signing-secret"},
        ["events.receive"],
    )
    # Legacy or imported configuration must also remain safe in public views and exports.
    connection.config = {"endpoint": "https://legacy-user:legacy-password@crm.example/ingest?key=legacy-api-key"}
    lead = Lead(
        tenant_id=ctx.tenant.id,
        email="lead@example.com",
        email_hash="a" * 64,
        source="consented_form",
        source_url="https://example.com/form",
        collection_purpose="Requested assessment",
        verification_hash="verification-auth-hash",
        unsubscribe_hash="unsubscribe-auth-hash",
    )
    db.add(lead)
    db.flush()
    receipt = WebhookReceipt(
        tenant_id=ctx.tenant.id,
        connection_id=connection.id,
        external_id="export-event",
        body_hash="b" * 64,
        event_type="lead.created",
        payload={
            "nested": [{"access_token": "received-token", "safe": "kept"}],
            "request_url": "https://example.com/callback?code=callback-secret",
            "detail": "Authorization: Bearer received-bearer",
        },
    )
    delivery = Delivery(
        tenant_id=ctx.tenant.id,
        lead_id=lead.id,
        kind="lead_verification",
        idempotency_key="export-delivery",
        payload={"Token_Enc": "encrypted-token", "nested": {"credentials": {"other": "nested-credential"}}, "safe": "kept"},
    )
    job = Job(
        tenant_id=ctx.tenant.id,
        kind="integration_sync",
        payload={"connection_id": str(connection.id), "metadata": {"password": "job-secret"}},
        last_error="RuntimeError: token=job-error-secret status=500",
    )
    db.add_all([receipt, delivery, job])
    tenancy.log(db, ctx, "test.source", "site", site.id, note="Bearer audit-bearer", status=403)
    db.commit()
    original_event = db.scalar(select(AuditEvent).where(AuditEvent.action == "test.source"))
    original_hash = original_event.hash
    result = tenancy.export_tenant(db, ctx)
    text = json.dumps(jsonable_encoder(result))
    for secret in (
        "stored-signing-secret",
        "legacy-user",
        "legacy-password",
        "legacy-api-key",
        "verification-auth-hash",
        "unsubscribe-auth-hash",
        "received-token",
        "callback-secret",
        "received-bearer",
        "encrypted-token",
        "nested-credential",
        "job-secret",
        "job-error-secret",
        "audit-bearer",
    ):
        assert secret not in text
    assert "credentials_enc" not in result["connections"][0]
    assert "verification_hash" not in result["leads"][0] and "unsubscribe_hash" not in result["leads"][0]
    assert result["webhook_receipts"][0]["payload"]["nested"][0] == {"safe": "kept"}
    assert result["delivery_outbox"][0]["payload"]["safe"] == "kept"
    exported_event = next(e for e in result["audit_events"] if e["action"] == "test.source")
    assert exported_event["hash"] == original_hash and exported_event["detail"]["status"] == 403
    assert result["export_security"]["sanitized"] and "cannot" in result["export_security"]["audit_integrity"]
    assert "oauth_states" not in result and "sessions" not in result
    db.refresh(receipt)
    db.refresh(original_event)
    assert receipt.payload["nested"][0]["access_token"] == "received-token"
    assert original_event.hash == original_hash and original_event.detail["note"] == "Bearer audit-bearer"


def test_export_cannot_read_another_tenant_and_viewers_cannot_export(db, make_user):
    from sve.models import Membership

    first, first_site = workspace(db, make_user, "export-first@example.com")
    integrations.create_connection(db, first, first_site.id, "ga4", "First secret source", {"property_id": "123"}, {}, [])
    second, second_site = workspace(db, make_user, "export-second@example.com")
    result = tenancy.export_tenant(db, second)
    assert result["connections"] == [] and [s["id"] for s in result["sites"]] == [second_site.id]
    membership = db.scalar(select(Membership).where(Membership.user_id == second.user.id, Membership.tenant_id == second.tenant.id))
    membership.role = "viewer"
    db.commit()
    viewer = tenancy.context_for(db, second.user, second.tenant.id)
    with pytest.raises(AppError, match="role"):
        tenancy.export_tenant(db, viewer)


def test_workspace_deletion_cascades_workflow_rows_and_preserves_other_tenant_and_user(db, make_user):
    first, site = workspace(db, make_user, "delete-first@example.com")
    first_id, user_id = first.tenant.id, first.user.id
    connection = integrations.create_connection(
        db, first, site.id, "ga4", "Delete source", {"property_id": "123"}, {"access_token": "stored-token"}, []
    )
    from sve.auth import utcnow

    db.add(
        OAuthState(
            tenant_id=first_id,
            connection_id=connection.id,
            user_id=user_id,
            state_hash="s" * 64,
            verifier_enc="encrypted-pkce",
            expires_at=utcnow(),
        )
    )
    db.add(Job(tenant_id=first_id, kind="integration_sync", payload={"connection_id": str(connection.id)}))
    db.add(
        WebhookReceipt(
            tenant_id=first_id,
            connection_id=connection.id,
            external_id="delete-event",
            event_type="example",
            body_hash="d" * 64,
            payload={"private": "data"},
        )
    )
    db.commit()
    other, other_site = workspace(db, make_user, "delete-other@example.com")
    integrations.create_connection(db, other, other_site.id, "ga4", "Retained source", {"property_id": "456"}, {}, [])
    first = tenancy.context_for(db, first.user, first_id)
    tenancy.delete_tenant(db, first, first.tenant.name)
    assert db.get(Tenant, first_id) is None and db.get(User, user_id) is not None
    assert db.scalar(select(func.count()).select_from(Job).where(Job.tenant_id == first_id)) == 0
    # Every extended table declares the direct tenant cascade, including tables not populated by this fixture.
    for table in Base.metadata.sorted_tables:
        if "tenant_id" in table.c:
            assert any(f.target_fullname == "tenants.id" and f.ondelete == "CASCADE" for f in table.c.tenant_id.foreign_keys)
    tenancy.context_for(db, other.user, other.tenant.id)
    assert db.scalar(select(Connection.name)) == "Retained source"
    assert db.get(Tenant, other.tenant.id) is not None


@pytest.mark.parametrize(
    "provider,config",
    [
        ("wordpress", {"base_url": "https://user:password@example.com/"}),
        ("wordpress", {"base_url": "https://example.com/?key=secret"}),
        ("webhook", {"endpoint": "https://crm.example/hook?api_key=secret"}),
        ("webhook", {"endpoint": "https://crm.example/hook#access_token=secret"}),
        ("gsc", {"property": "https://user:password@example.com/"}),
        ("gsc", {"property": "https://example.com/?token=secret"}),
    ],
)
def test_connection_configuration_rejects_credential_bearing_urls(db, make_user, provider, config):
    ctx, site = workspace(db, make_user, "connection-boundary@example.com")
    with pytest.raises(AppError, match="Connection URLs"):
        integrations.create_connection(db, ctx, site.id, provider, "Unsafe URL", config, {}, [])
    assert db.scalar(select(func.count()).select_from(Connection)) == 0


def test_public_connection_sanitizes_legacy_url_without_changing_internal_target():
    from sve.auth import utcnow

    connection = Connection(
        id=uuid.uuid4(),
        site_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        provider="webhook",
        name="CRM",
        config={"endpoint": "https://username:password@crm.example/hook?key=old-key"},
        granted_scopes=[],
        status="unverified",
        expires_at=None,
        revoked_at=None,
        last_success_at=utcnow(),
        credentials_enc=None,
    )
    result = integrations.public_connection(connection)
    assert "old-key" not in result["config"]["endpoint"] and "username" not in result["config"]["endpoint"]
    assert "old-key" in connection.config["endpoint"]
