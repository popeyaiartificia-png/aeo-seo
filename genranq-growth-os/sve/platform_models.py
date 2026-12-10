"""Catalog-completion tables: workspace API keys, authorized social feeds, browser push subscriptions, refund requests.

All rows are tenant-scoped and protected by the same forced row-level security policy as the rest of the schema
(migration 0004). Partner/affiliate codes and the opt-in directory profile live on `tenants` because they are read
publicly by code or slug before any tenant context exists.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


def _pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _tenant():
    return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


def _created():
    return mapped_column(server_default=func.now())


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(10), default="read")  # read | write
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class SocialFeed(Base):
    __tablename__ = "social_feeds"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    site_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    source_url: Mapped[str] = mapped_column(Text)
    consent: Mapped[dict] = mapped_column(default=dict)  # who confirmed they own/are licensed to show the account
    filters: Mapped[dict] = mapped_column(default=dict)
    items: Mapped[list] = mapped_column(default=list)  # last fetched items (normalised, capped)
    approved: Mapped[list] = mapped_column(default=list)  # approved item ids, in display order
    embed_token_hash: Mapped[str | None] = mapped_column(String(64))
    fetched_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    revoked_at: Mapped[datetime | None]


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("tenant_id", "endpoint_hash"),)
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text)
    endpoint_hash: Mapped[str] = mapped_column(String(64))
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    receipts: Mapped[list] = mapped_column(default=list)  # last delivery results (status, at, event)
    created_at: Mapped[datetime] = _created()
    revoked_at: Mapped[datetime | None]


class RefundRequest(Base):
    __tablename__ = "refund_requests"
    id: Mapped[uuid.UUID] = _pk()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    invoice_id: Mapped[str] = mapped_column(String(200))
    amount_cents: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3), default="usd")
    reason: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20), default="requested")  # requested | approved | rejected | submitted
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    detail: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()
