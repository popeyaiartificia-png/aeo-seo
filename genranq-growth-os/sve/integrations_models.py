"""Tenant-owned integrations, measurements and immutable reporting snapshots."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, _created, _pk, _tenant, _user_ref


class Connection(Base):
    __tablename__ = "connections"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(default=dict)
    granted_scopes: Mapped[list] = mapped_column(default=list)
    credentials_enc: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="unverified")
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    last_success_at: Mapped[datetime | None]
    last_attempt_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    retry_after: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    created_at: Mapped[datetime] = _created()


class OAuthState(Base):
    __tablename__ = "oauth_states"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)
    verifier_enc: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (UniqueConstraint("connection_id", "idempotency_key"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"), index=True)
    requested_by: Mapped[uuid.UUID | None] = _user_ref()
    state: Mapped[str] = mapped_column(String(30), default="queued")
    request: Mapped[dict] = mapped_column(default=dict)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    row_count: Mapped[int] = mapped_column(default=0)
    source_metadata: Mapped[dict] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None]


class MetricPoint(Base):
    __tablename__ = "metric_points"
    __table_args__ = (UniqueConstraint("connection_id", "fingerprint"), Index("ix_metric_site_period", "site_id", "period_start"))
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"))
    sync_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sync_runs.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    metric: Mapped[str] = mapped_column(String(80))
    value: Mapped[float]
    unit: Mapped[str] = mapped_column(String(30))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    dimensions: Mapped[dict] = mapped_column(default=dict)
    source: Mapped[str] = mapped_column(String(200))
    filters: Mapped[dict] = mapped_column(default=dict)
    retrieved_at: Mapped[datetime] = _created()
    limitations: Mapped[list] = mapped_column(default=list)


class Benchmark(Base):
    __tablename__ = "visibility_benchmarks"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(default=1)
    brands: Mapped[list] = mapped_column(default=list)
    methods: Mapped[list] = mapped_column(default=list)
    schedule_days: Mapped[int | None]
    collection: Mapped[dict] = mapped_column(default=dict)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    approved_by: Mapped[uuid.UUID | None] = _user_ref()
    approved_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class BenchmarkQuery(Base):
    __tablename__ = "benchmark_queries"
    __table_args__ = (UniqueConstraint("benchmark_id", "fingerprint"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visibility_benchmarks.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    query: Mapped[str] = mapped_column(Text)
    intent: Mapped[str] = mapped_column(String(50))
    country: Mapped[str] = mapped_column(String(10))
    language: Mapped[str] = mapped_column(String(20))
    region: Mapped[str] = mapped_column(String(100), default="")
    audience: Mapped[str] = mapped_column(String(200), default="")
    product: Mapped[str] = mapped_column(String(200), default="")
    funnel_stage: Mapped[str] = mapped_column(String(50), default="")
    weight: Mapped[float] = mapped_column(default=1.0)


class VisibilityObservation(Base):
    __tablename__ = "visibility_observations"
    __table_args__ = (UniqueConstraint("benchmark_id", "external_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visibility_benchmarks.id", ondelete="CASCADE"), index=True)
    query_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_queries.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(200))
    platform: Mapped[str] = mapped_column(String(100))
    method: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(200))
    run_label: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(20))
    context: Mapped[dict] = mapped_column(default=dict)
    evidence_url: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    extraction: Mapped[dict] = mapped_column(default=dict)
    accuracy_review: Mapped[dict] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime]
    retained_until: Mapped[datetime]
    imported_at: Mapped[datetime] = _created()


class BaselineSnapshot(Base):
    __tablename__ = "baseline_snapshots"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(default=dict)
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    created_at: Mapped[datetime] = _created()


class MeasurementAnnotation(Base):
    __tablename__ = "measurement_annotations"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[datetime]
    description: Mapped[str] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = _user_ref()


class MeasurementAlert(Base):
    __tablename__ = "measurement_alerts"
    __table_args__ = (UniqueConstraint("tenant_id", "dedupe_key"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(50))
    severity: Mapped[str] = mapped_column(String(20))
    detail: Mapped[dict] = mapped_column(default=dict)
    acknowledged_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class ReportSchedule(Base):
    __tablename__ = "report_schedules"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    interval_days: Mapped[int]
    window_days: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)
    next_run_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None] = _user_ref()


class ReportArtifact(Base):
    __tablename__ = "report_artifacts"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("report_schedules.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class WebhookReceipt(Base):
    __tablename__ = "webhook_receipts"
    __table_args__ = (UniqueConstraint("connection_id", "external_id"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(200))
    body_hash: Mapped[str] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict] = mapped_column(default=dict)
    received_at: Mapped[datetime] = _created()


class NotificationChannel(Base):
    __tablename__ = "notification_channels"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(default=dict)
    secret_enc: Mapped[str | None] = mapped_column(Text)
    events: Mapped[list] = mapped_column(default=list)
    active: Mapped[bool] = mapped_column(default=True)
    last_delivery_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    created_at: Mapped[datetime] = _created()


class ReportShare(Base):
    __tablename__ = "report_shares"
    __table_args__ = (UniqueConstraint("tenant_id", "token_hash"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    artifact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("report_artifacts.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    views: Mapped[int] = mapped_column(default=0)
    last_viewed_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = _user_ref()
    created_at: Mapped[datetime] = _created()
