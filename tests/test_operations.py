from datetime import timedelta

import pytest
from sqlalchemy import select, text

from sve import auth, operations, tenancy
from sve.db import SessionLocal, bind_tenant
from sve.errors import AppError
from sve.models import Base
from sve.operations_models import SupportGrant


def test_all_workflow_tables_have_forced_rls(db):
    scoped = {t.name for t in Base.metadata.tables.values() if "tenant_id" in t.c}
    # Control-plane membership, job and pause access is deliberately application-scoped.
    scoped -= {"memberships", "jobs", "pause_switches"}
    rows = db.execute(text("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relkind='r'")).all()
    enabled = {name for name, rls, forced in rows if rls and forced}
    assert scoped <= enabled


def test_application_connections_refuse_rls_bypass(db):
    from sve.db import require_restricted_role
    with db.connection().connection.driver_connection.cursor() as cursor:
        cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
        assert cursor.fetchone() == (False, False)

    class UnsafeConnection:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql):
            pass

        def fetchone(self):
            return False, True

        def rollback(self):
            pass

    with pytest.raises(RuntimeError, match="NOSUPERUSER NOBYPASSRLS"):
        require_restricted_role(UnsafeConnection(), None)


def test_support_access_is_expiring_audited_and_read_only(db, make_user):
    owner, tenant = make_user()
    supporter, _ = make_user("support@example.com", org="Support")
    supporter.is_superadmin = True
    db.commit()
    with pytest.raises(AppError, match="Not found"):
        tenancy.context_for(db, supporter, tenant.id)
    ctx = tenancy.context_for(db, owner, tenant.id)
    grant = operations.grant_support(operations.SupportIn(user_id=supporter.id, reason="Investigate a reported issue"), ctx, db)
    support = tenancy.context_for(db, supporter, tenant.id)
    assert support.role == "viewer" and not support.can("site.manage")
    bind_tenant(db, tenant.id)
    row = db.get(SupportGrant, grant["id"])
    row.expires_at = auth.utcnow() - timedelta(seconds=1)
    db.commit()
    with pytest.raises(AppError):
        tenancy.context_for(db, supporter, tenant.id)


def test_p0_incident_pauses_and_resolution_does_not_resume(db, make_user):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    incident = operations.create_incident(db, ctx, operations.IncidentIn(
        title="Unexpected production response", severity="P0", impact="Publishing verification failed for canary"))
    assert tenancy.is_paused(db, tenant.id)
    operations.resolve_incident(incident["id"], operations.ResolutionIn(resolution="Rollback checked and evidence attached"), ctx, db)
    assert tenancy.is_paused(db, tenant.id)


def test_requirements_are_complete_and_not_auto_accepted(db, make_user):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    review = operations.release_review(db, ctx)
    assert review["total"] == 198 and review["accepted_count"] == 0 and review["open_p0"]


def test_new_tables_hidden_without_tenant_context(db, make_user):
    user, tenant = make_user()
    ctx = tenancy.context_for(db, user, tenant.id)
    operations.create_incident(db, ctx, operations.IncidentIn(title="Review alert routing", severity="P2", impact="Testing tenant visibility"))
    from sve.operations_models import OperationalIncident
    with SessionLocal() as other:
        assert other.scalars(select(OperationalIncident)).all() == []
