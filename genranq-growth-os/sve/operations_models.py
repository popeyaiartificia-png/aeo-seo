"""Operations, acceptance evidence, and explicitly delegated support access."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, _created, _pk, _tenant, _user_ref


class AcceptanceRecord(Base):
    __tablename__ = "acceptance_records"
    __table_args__ = (UniqueConstraint("tenant_id", "requirement_id", "reviewer_role"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    requirement_id: Mapped[str] = mapped_column(String(30))
    reviewer_role: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(30))
    evidence: Mapped[str] = mapped_column(Text)
    reviewer_id: Mapped[uuid.UUID | None] = _user_ref()
    reviewed_at: Mapped[datetime] = _created()


class OperationalIncident(Base):
    __tablename__ = "operational_incidents"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30), default="open")
    owner_id: Mapped[uuid.UUID | None] = _user_ref()
    impact: Mapped[str] = mapped_column(Text)
    timeline: Mapped[list] = mapped_column(default=list)
    resolution: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()
    resolved_at: Mapped[datetime | None]


class SupportGrant(Base):
    __tablename__ = "support_grants"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    granted_by: Mapped[uuid.UUID | None] = _user_ref()
    reason: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    seen_at: Mapped[datetime]


TENANT_TABLES = ("acceptance_records", "operational_incidents", "support_grants")
