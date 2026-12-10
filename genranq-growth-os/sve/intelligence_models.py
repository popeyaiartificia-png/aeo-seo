"""Tenant-scoped research, editorial, entity and model execution records."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class ScopedRecord:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BrandKnowledge(ScopedRecord, Base):
    __tablename__ = "brand_knowledge"
    __table_args__ = (UniqueConstraint("site_id", "version"),)
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    version: Mapped[int]
    state: Mapped[str] = mapped_column(String(20), default="draft")
    facts: Mapped[list] = mapped_column(default=list)
    voice: Mapped[dict] = mapped_column(default=dict)
    audience: Mapped[str] = mapped_column(Text, default="")
    prohibited_claims: Mapped[list] = mapped_column(default=list)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None]


class ResearchSet(ScopedRecord, Base):
    __tablename__ = "research_sets"
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    intake: Mapped[dict] = mapped_column(default=dict)
    queries: Mapped[list] = mapped_column(default=list)
    analysis: Mapped[dict] = mapped_column(default=dict)
    revised_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class ContentAsset(ScopedRecord, Base):
    __tablename__ = "content_assets"
    __table_args__ = (UniqueConstraint("site_id", "family_id", "version"),)
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4, index=True)
    version: Mapped[int] = mapped_column(default=1)
    kind: Mapped[str] = mapped_column(String(30), default="article")
    state: Mapped[str] = mapped_column(String(30), default="brief")
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brand_knowledge.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(300))
    target_url: Mapped[str] = mapped_column(Text)
    brief: Mapped[dict] = mapped_column(default=dict)
    body: Mapped[str] = mapped_column(Text, default="")
    metadata_fields: Mapped[dict] = mapped_column(default=dict)
    claims: Mapped[list] = mapped_column(default=list)
    validation: Mapped[dict] = mapped_column(default=dict)
    history: Mapped[list] = mapped_column(default=list)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None]
    scheduled_at: Mapped[datetime | None]
    publication: Mapped[dict] = mapped_column(default=dict)


class ModelPolicy(ScopedRecord, Base):
    __tablename__ = "model_policies"
    __table_args__ = (UniqueConstraint("tenant_id", "task"),)
    task: Mapped[str] = mapped_column(String(50))
    enabled: Mapped[bool] = mapped_column(default=False)
    routes: Mapped[list] = mapped_column(default=list)
    monthly_budget_cents: Mapped[int] = mapped_column(default=0)
    max_output_tokens: Mapped[int] = mapped_column(default=1500)
    allow_hosted: Mapped[bool] = mapped_column(default=False)
    allow_sensitive: Mapped[bool] = mapped_column(default=False)
    privacy_acknowledgement: Mapped[str] = mapped_column(Text, default="")


class PromptVersion(ScopedRecord, Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("tenant_id", "task", "version"),)
    task: Mapped[str] = mapped_column(String(50))
    version: Mapped[int]
    instructions: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=False)
    evaluation: Mapped[dict] = mapped_column(default=dict)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class ModelInvocation(ScopedRecord, Base):
    __tablename__ = "model_invocations"
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_policies.id", ondelete="CASCADE"), index=True)
    prompt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prompt_versions.id", ondelete="CASCADE"))
    state: Mapped[str] = mapped_column(String(30), default="reserved")
    task: Mapped[str] = mapped_column(String(50))
    provider: Mapped[str] = mapped_column(String(30), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    reserved_cents: Mapped[int] = mapped_column(default=0)
    charged_cents: Mapped[int] = mapped_column(default=0)
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    elapsed_ms: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[list] = mapped_column(default=list)
    result: Mapped[dict] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class EntityProfile(ScopedRecord, Base):
    __tablename__ = "entity_profiles"
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="location")
    canonical: Mapped[dict] = mapped_column(default=dict)
    sources: Mapped[list] = mapped_column(default=list)
    observations: Mapped[list] = mapped_column(default=list)
    reviews: Mapped[list] = mapped_column(default=list)
    analysis: Mapped[dict] = mapped_column(default=dict)


class AuthorityRecord(ScopedRecord, Base):
    __tablename__ = "authority_records"
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    source_url: Mapped[str] = mapped_column(Text)
    target_url: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default="observed")
    evidence: Mapped[dict] = mapped_column(default=dict)
    history: Mapped[list] = mapped_column(default=list)


TENANT_TABLES = (
    "brand_knowledge", "research_sets", "content_assets", "model_policies", "prompt_versions",
    "model_invocations", "entity_profiles", "authority_records",
)
