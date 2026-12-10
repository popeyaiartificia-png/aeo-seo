"""Engine/session setup. Tenant context is pushed into Postgres (`app.tenant_id`) on every transaction so
row-level security enforces isolation even if an application query forgets a tenant filter."""

from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings


@lru_cache
def get_engine():
    engine = create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10)
    event.listen(engine, "connect", require_restricted_role)
    return engine


def require_restricted_role(connection, _record):
    """Application connections must never bypass tenant row-level security."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
        role = cursor.fetchone()
    connection.rollback()
    if not role or any(role):
        raise RuntimeError("The application database role must be NOSUPERUSER NOBYPASSRLS")


@lru_cache
def _factory():
    return sessionmaker(get_engine(), expire_on_commit=False)


def SessionLocal() -> Session:  # noqa: N802 - conventional name
    return _factory()()


@event.listens_for(Session, "after_begin")
def _push_tenant(session, transaction, connection):
    tid = session.info.get("tenant_id")
    connection.exec_driver_sql("SELECT set_config('app.tenant_id', %s, true)", (str(tid) if tid else "",))


def bind_tenant(db: Session, tenant_id: UUID | str | None) -> None:
    """Scope this session to one tenant for the rest of its life (also applies to the open transaction)."""
    db.info["tenant_id"] = tenant_id
    db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id) if tenant_id else ""})
