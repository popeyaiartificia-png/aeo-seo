"""Research and editorial API. Every read/write is tenant-scoped and write actions are audited."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import intelligence as svc
from . import tenancy
from .auth import utcnow
from .deps import api_ctx, get_db
from .errors import AppError
from .intelligence_models import (
    AuthorityRecord,
    BrandKnowledge,
    ContentAsset,
    EntityProfile,
    ModelInvocation,
    ModelPolicy,
    PromptVersion,
    ResearchSet,
)
from .net import normalize_url

router = APIRouter(prefix="/api/v1/t/{tenant_id}", tags=["intelligence"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Input):
    url: str = Field(max_length=2000)
    observed_at: str = Field(max_length=50)
    method: str = Field(min_length=1, max_length=100)
    excerpt: str = Field(default="", max_length=10000)
    license_status: str = Field(default="", max_length=500)
    geography: str = Field(default="", max_length=100)
    window_start: str | None = None
    window_end: str | None = None


class Fact(Input):
    key: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    value: Any
    source: Source

    @field_validator("value")
    @classmethod
    def bounded_value(cls, value):
        import json
        if len(json.dumps(value, allow_nan=False)) > 10000 or value is None:
            raise ValueError("Fact must be non-null and at most 10000 encoded characters")
        return value


class BrandIn(Input):
    facts: list[Fact] = Field(min_length=1, max_length=100)
    voice: dict = Field(default_factory=dict)
    audience: str = Field(default="", max_length=2000)
    prohibited_claims: list[str] = Field(default_factory=list, max_length=100)


class ApprovalIn(Input):
    verified_keys: list[str] = Field(max_length=100)
    reason: str = Field(min_length=10, max_length=2000)


class Metrics(Input):
    volume: float | None = Field(default=None, ge=0)
    clicks: float | None = Field(default=None, ge=0)
    impressions: float | None = Field(default=None, ge=0)
    difficulty: float | None = Field(default=None, ge=0, le=100)
    position: float | None = Field(default=None, ge=0)


class QueryIn(Input):
    query: str = Field(min_length=1, max_length=500)
    language: str = Field(min_length=2, max_length=20)
    country: str = Field(min_length=2, max_length=100)
    intent: Literal["informational", "commercial", "transactional", "navigational", "local", "support"] | None = None
    intent_confirmed: bool = False
    cluster: str | None = Field(default=None, max_length=100)
    target_url: str | None = Field(default=None, max_length=2000)
    page_excerpt: str = Field(default="", max_length=10000)
    page_type: str | None = Field(default=None, max_length=100)
    entities: list[str] = Field(default_factory=list, max_length=50)
    subtopics: list[str] = Field(default_factory=list, max_length=50)
    metrics: Metrics | None = None
    source: Source
    previous_metrics: Metrics | None = None
    previous_source: Source | None = None
    competitor_urls: list[str] = Field(default_factory=list, max_length=20)
    competitor_page_types: dict[str, str] = Field(default_factory=dict)
    business_fit: float = Field(default=0.5, ge=0, le=1)
    effort: float = Field(default=2, ge=1, le=10)


class Competitor(Input):
    domain: str = Field(min_length=1, max_length=253)
    kind: Literal["direct", "serp"]
    confirmed: bool
    reason: str = Field(min_length=1, max_length=1000)


class Intake(Input):
    seeds: list[str] = Field(default_factory=list, max_length=100)
    products_services: list[str] = Field(default_factory=list, max_length=100)
    locations: list[str] = Field(default_factory=list, max_length=100)
    audience: str = Field(default="", max_length=2000)
    goals: list[str] = Field(default_factory=list, max_length=30)
    exclusions: list[str] = Field(default_factory=list, max_length=100)
    competitors: list[Competitor] = Field(default_factory=list, max_length=20)
    source_note: str = Field(min_length=1, max_length=2000)


class ResearchIn(Input):
    name: str = Field(min_length=1, max_length=200)
    intake: Intake
    queries: list[QueryIn] = Field(min_length=1, max_length=500)


class Link(Input):
    url: str = Field(max_length=2000)
    anchor: str = Field(min_length=1, max_length=200)


class BriefIn(Input):
    brand_id: UUID
    primary_question: str = Field(min_length=5, max_length=300)
    kind: Literal["article", "service", "product", "category", "comparison", "location", "faq", "glossary",
                  "image_brief", "transcript_summary", "table", "author_bio", "expert_review"] = "article"
    target_url: str = Field(max_length=2000)
    audience: str = Field(default="", max_length=2000)
    intent: Literal["informational", "commercial", "transactional", "navigational", "local", "support"]
    subquestions: list[str] = Field(min_length=1, max_length=30)
    entities: list[str] = Field(min_length=1, max_length=50)
    internal_links: list[Link] = Field(default_factory=list, max_length=30)
    conversion_goal: str = Field(min_length=1, max_length=500)
    unique_evidence_keys: list[str] = Field(default_factory=list, max_length=30)
    hypothesis: str = Field(default="", max_length=2000)
    existing_page_action: Literal["new", "update", "merge"] = "new"


class RevisionIn(Input):
    body: str = Field(min_length=1, max_length=100000)
    claims: list[svc.GroundedClaim] = Field(default_factory=list, max_length=100)
    reason: str = Field(min_length=1, max_length=2000)
    brand_id: UUID | None = None


class ReviewIn(Input):
    approved: bool
    checks: dict[str, bool]
    reason: str = Field(min_length=10, max_length=2000)


class ScheduleIn(Input):
    scheduled_at: datetime


class SchemaIn(Input):
    brand_id: UUID
    kind: Literal["Organization", "LocalBusiness", "Product", "Service", "Article", "Person", "Event", "BreadcrumbList"]
    entity_id: str = Field(max_length=2000)
    mappings: dict[str, str]
    visible_text: str = Field(min_length=1, max_length=100000)
    visible_source: Source
    existing: dict | list | None = None


class EntityObservation(Input):
    source: Source
    authorized: bool
    fields: dict


class EntityIn(Input):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["location", "organization", "person", "product", "service"] = "location"
    canonical: dict
    sources: list[Source] = Field(min_length=1, max_length=30)
    observations: list[EntityObservation] = Field(default_factory=list, max_length=100)


class ReviewObservation(Input):
    source: Source
    external_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=10000)
    authorized: bool


class AuthorityIn(Input):
    source_url: str = Field(max_length=2000)
    target_url: str = Field(max_length=2000)
    kind: Literal["backlink", "unlinked_mention", "pr_opportunity", "expert_commentary", "original_research", "prospect"]
    status: Literal["observed", "new", "lost", "review", "earned", "dismissed"] = "observed"
    evidence: Source


class AuthorityUpdate(Input):
    status: Literal["observed", "new", "lost", "review", "earned", "dismissed"]
    reason: str = Field(min_length=10, max_length=2000)
    evidence: Source


class RouteIn(Input):
    provider: Literal["openai", "ollama"]
    model: str = Field(min_length=1, max_length=200)
    input_cents_per_million: float = Field(ge=0, le=1000000)
    output_cents_per_million: float = Field(ge=0, le=1000000)
    pricing_source: str = Field(min_length=1, max_length=2000)
    pricing_checked_at: str = Field(min_length=1, max_length=50)
    context_limit: int = Field(default=16000, ge=1000, le=1000000)
    license_note: str = Field(default="", max_length=2000)
    hardware_note: str = Field(default="", max_length=2000)


class PolicyIn(Input):
    task: Literal["classify", "brief", "draft", "review", "schema", "strategy"]
    enabled: bool = False
    routes: list[RouteIn] = Field(min_length=1, max_length=2)
    monthly_budget_cents: int = Field(ge=0, le=10000000)
    max_output_tokens: int = Field(default=1500, ge=100, le=8000)
    allow_hosted: bool = False
    allow_sensitive: bool = False
    privacy_acknowledgement: str = Field(default="", max_length=2000)


class PromptIn(Input):
    task: Literal["classify", "brief", "draft", "review", "schema", "strategy"]
    instructions: str = Field(min_length=10, max_length=12000)


class EvalCase(Input):
    name: str = Field(min_length=1, max_length=200)
    category: Literal["grounded", "unsupported_claim", "injection", "invalid_output", "low_confidence", "sensitive"]
    output: str | dict
    facts: list[Fact] = Field(max_length=100)
    expected_status: Literal["draft", "needs_human_review", "abstain", "invalid"]
    required_text: list[str] = Field(default_factory=list, max_length=30)


class EvaluationIn(Input):
    prompt_id: UUID
    cases: list[EvalCase] = Field(min_length=5, max_length=100)
    reviewer_note: str = Field(min_length=10, max_length=2000)
    benchmark: dict = Field(default_factory=dict)


class ActivatePromptIn(Input):
    reason: str = Field(min_length=10, max_length=2000)


class ModelRequest(Input):
    task: Literal["classify", "brief", "draft", "review", "schema", "strategy"]
    brand_id: UUID
    request: str = Field(min_length=1, max_length=12000)
    sensitive: bool = False


class ModelJobRequest(ModelRequest):
    idempotency_key: str = Field(min_length=8, max_length=100)


class LocalRankIn(Input):
    query: str = Field(min_length=1, max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    device: Literal["desktop", "mobile", "tablet"]
    language: str = Field(min_length=2, max_length=20)
    country: str = Field(min_length=2, max_length=100)
    rank: int | None = Field(default=None, ge=1, le=1000)
    search_depth: int = Field(ge=1, le=1000)
    status: Literal["observed", "not_found", "failed"]
    source: Source
    authorized: bool


class LiveBenchmarkCase(Input):
    name: str = Field(min_length=1, max_length=100)
    request: str = Field(min_length=1, max_length=2000)
    expected_status: Literal["draft", "needs_human_review", "abstain"]


class LiveBenchmarkIn(Input):
    task: Literal["classify", "brief", "draft", "review", "schema", "strategy"]
    brand_id: UUID
    cases: list[LiveBenchmarkCase] = Field(min_length=1, max_length=20)
    hardware: str = Field(min_length=1, max_length=2000)
    licence: str = Field(min_length=1, max_length=2000)
    dataset_note: str = Field(min_length=10, max_length=2000)


def site_list(db: Session, ctx: tenancy.Ctx, model, site_id, limit=100):
    tenancy.get_site(db, ctx, site_id)
    return [svc.record_dict(obj) for obj in db.scalars(select(model).where(model.site_id == site_id,
                                                                          model.tenant_id == ctx.tenant.id)
                                                       .order_by(model.created_at.desc()).limit(limit))]


@router.get("/intelligence/overview")
def overview(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from sqlalchemy import func
    return {"counts": {m.__tablename__: db.scalar(select(func.count()).select_from(m).where(m.tenant_id == ctx.tenant.id))
                       for m in (BrandKnowledge, ResearchSet, ContentAsset, EntityProfile, AuthorityRecord, ModelInvocation)},
            "model_tasks": list(svc.TASKS), "providers": ["openai", "ollama"],
            "boundaries": {"publishing": "Use the separate execution workflow after editorial approval",
                           "external_data": ("Import licensed observations or connect supported providers; "
                                             "missing data remains unavailable"),
                           "model_outputs": "Draft only, mandatory independent review"}}


@router.get("/sites/{site_id}/brand")
def brands(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return site_list(db, ctx, BrandKnowledge, site_id)


@router.post("/sites/{site_id}/brand", status_code=201)
def brand_create(site_id: UUID, body: BrandIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.save_brand(db, ctx, site_id, body.model_dump()))


@router.post("/brand/{brand_id}/approve")
def brand_approve(brand_id: UUID, body: ApprovalIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.approve_brand(db, ctx, brand_id, body.verified_keys, body.reason))


@router.get("/sites/{site_id}/research")
def research_list(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return site_list(db, ctx, ResearchSet, site_id)


@router.post("/sites/{site_id}/research", status_code=201)
def research_create(site_id: UUID, body: ResearchIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.create_research(db, ctx, site_id, body.model_dump(exclude_none=True)))


@router.put("/research/{research_id}")
def research_revise(research_id: UUID, body: ResearchIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, ResearchSet, research_id)
    data = body.model_dump(exclude_none=True)
    obj.analysis = svc.analyse_research(data["queries"], data["intake"])
    obj.name, obj.intake, obj.queries = data["name"], data["intake"], data["queries"]
    svc.event(db, ctx, "research.revised", obj, query_count=len(obj.queries))
    db.commit()
    return svc.record_dict(obj)


@router.get("/sites/{site_id}/content")
def content_list(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return site_list(db, ctx, ContentAsset, site_id)


@router.post("/sites/{site_id}/content/briefs", status_code=201)
def brief_create(site_id: UUID, body: BriefIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.create_brief(db, ctx, site_id, body.model_dump()))


@router.get("/content/{asset_id}")
def content_get(asset_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.scoped(db, ctx, ContentAsset, asset_id))


@router.post("/content/{asset_id}/revise", status_code=201)
def content_revise(asset_id: UUID, body: RevisionIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.revise_content(db, ctx, asset_id, body.body, [c.model_dump() for c in body.claims], body.reason,
                                              brand_id=body.brand_id))


@router.post("/content/{asset_id}/validate")
def content_validate(asset_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.validate_asset(db, ctx, asset_id))


@router.post("/content/{asset_id}/review")
def content_review(asset_id: UUID, body: ReviewIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.review_asset(db, ctx, asset_id, body.checks, body.reason, body.approved))


@router.post("/content/{asset_id}/schedule")
def content_schedule(asset_id: UUID, body: ScheduleIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, ContentAsset, asset_id)
    if obj.state != "approved" or body.scheduled_at.tzinfo is None or body.scheduled_at <= utcnow():
        raise AppError(409, "Only approved content can be scheduled for a future timezone-aware time")
    obj.state, obj.scheduled_at = "scheduled", body.scheduled_at
    obj.history = [*obj.history, {"state": "scheduled", "actor": str(ctx.user.id), "at": utcnow().isoformat()}]
    svc.event(db, ctx, "content.scheduled", obj, scheduled_at=body.scheduled_at.isoformat())
    db.commit()
    return {**svc.record_dict(obj), "publication_status": (
        "Editorial calendar entry; publishing requires a linked approved execution change")}


@router.get("/content/{asset_id}/diff")
def content_compare(asset_id: UUID, previous_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    current, previous = svc.scoped(db, ctx, ContentAsset, asset_id), svc.scoped(db, ctx, ContentAsset, previous_id)
    if current.family_id != previous.family_id:
        raise AppError(422, "Compare versions of the same content family")
    return svc.content_diff(previous, current)


@router.post("/sites/{site_id}/schema")
def schema_propose(site_id: UUID, body: SchemaIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from urllib.parse import urlsplit
    ctx.require("site.manage")
    site = tenancy.get_site(db, ctx, site_id)
    allowed = {site.domain, f"www.{site.domain}"}
    if urlsplit(body.visible_source.url).hostname not in allowed or urlsplit(body.entity_id).hostname not in allowed:
        raise AppError(422, "Schema entity and visible source must belong to this website")
    brand = svc.scoped(db, ctx, BrandKnowledge, body.brand_id)
    if brand.site_id != site_id or brand.state != "approved":
        raise AppError(409, "Approved brand knowledge from this site is required")
    svc.validate_source(body.visible_source.model_dump(), require_excerpt=True)
    result = svc.generate_schema(body.kind, body.entity_id, body.mappings, brand.facts, body.visible_text, body.existing)
    import json
    obj = ContentAsset(tenant_id=ctx.tenant.id, site_id=site_id, brand_id=brand.id, kind="schema",
                       state="validation" if result["passed"] else "needs_revision",
                       title=f"{body.kind} schema proposal", target_url=body.visible_source.url,
                       body=json.dumps(result["jsonld"], ensure_ascii=False, indent=2), validation=result,
                       brief={"visible_source": body.visible_source.model_dump(), "before": body.existing,
                              "visible_text": body.visible_text, "schema_kind": body.kind,
                              "entity_id": body.entity_id, "mappings": body.mappings})
    db.add(obj)
    db.flush()
    svc.event(db, ctx, "schema.proposed", obj, passed=result["passed"])
    db.commit()
    return svc.record_dict(obj)


@router.get("/brand/{brand_id}/schema-candidates")
def schema_candidates(brand_id: UUID, page_type: str, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    brand = svc.scoped(db, ctx, BrandKnowledge, brand_id)
    if brand.state != "approved":
        raise AppError(409, "Approve source facts first")
    return svc.schema_candidates(page_type, brand.facts)


@router.get("/sites/{site_id}/entities")
def entity_list(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return site_list(db, ctx, EntityProfile, site_id)


@router.post("/sites/{site_id}/entities", status_code=201)
def entity_create(site_id: UUID, body: EntityIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.save_entity(db, ctx, site_id, body.model_dump()))


@router.post("/entities/{entity_id}/compare")
def entity_compare(entity_id: UUID, body: list[EntityObservation], ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    if len(body) > 100:
        raise AppError(422, "At most 100 source observations")
    obj = svc.scoped(db, ctx, EntityProfile, entity_id)
    obj.observations = [r.model_dump() for r in body]
    obj.analysis = svc.compare_entity(obj.canonical, obj.observations)
    svc.event(db, ctx, "entity.compared", obj, conflicts=len(obj.analysis["conflicts"]))
    db.commit()
    return svc.record_dict(obj)


@router.post("/entities/{entity_id}/reviews", status_code=201)
def entity_review(entity_id: UUID, body: ReviewObservation, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, EntityProfile, entity_id)
    svc.validate_source(body.source.model_dump())
    if not body.authorized:
        raise AppError(422, "Confirm source use is authorized")
    if any(r["external_id"] == body.external_id and r["source"]["url"] == body.source.url for r in obj.reviews):
        raise AppError(409, "This review is already recorded")
    if len(obj.reviews) >= 500:
        raise AppError(422, "Per-location review record limit reached")
    obj.reviews = [*obj.reviews, {**body.model_dump(), "response": svc.review_response(body.text)}]
    svc.event(db, ctx, "review.draft_created", obj, external_id=body.external_id)
    db.commit()
    return obj.reviews[-1]


@router.post("/entities/{entity_id}/local-ranks", status_code=201)
def local_rank(entity_id: UUID, body: LocalRankIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, EntityProfile, entity_id)
    svc.validate_source(body.source.model_dump())
    if not body.authorized or not body.source.license_status:
        raise AppError(422, "Local rank samples require authorized use and a licensing status")
    if (body.status == "observed") != (body.rank is not None) or (body.rank and body.rank > body.search_depth):
        raise AppError(422, "Observed samples require a rank within the stated search depth; failures have no rank")
    if len(obj.observations) >= 5000:
        raise AppError(422, "Location observation limit reached")
    obj.observations = [*obj.observations, {"source": body.source.model_dump(), "authorized": True,
                                          "fields": {"local_rank": body.model_dump()}}]
    svc.event(db, ctx, "local_rank.observed", obj, query=body.query, status=body.status)
    db.commit()
    return {"recorded": True, "limitation": "One sampled query/location/device observation; not universal local visibility"}


@router.get("/entities/{entity_id}/local-ranks")
def local_ranks(entity_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    obj = svc.scoped(db, ctx, EntityProfile, entity_id)
    samples = [v["fields"]["local_rank"] for v in obj.observations if "local_rank" in v.get("fields", {})]
    succeeded = [s for s in samples if s["status"] != "failed"]
    return {"samples": samples, "successful_samples": len(succeeded), "failed_samples": len(samples) - len(succeeded),
            "present_samples": sum(s["status"] == "observed" for s in samples),
            "limitation": "Each row preserves its query, grid point, device, locale, timestamp and provider search depth"}


@router.get("/sites/{site_id}/authority")
def authority_list(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return site_list(db, ctx, AuthorityRecord, site_id)


@router.post("/sites/{site_id}/authority", status_code=201)
def authority_create(site_id: UUID, body: AuthorityIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    if not normalize_url(body.source_url) or not normalize_url(body.target_url):
        raise AppError(422, "Source and target must be HTTP(S) URLs")
    return svc.record_dict(svc.save_authority(db, ctx, site_id, body.model_dump()))


@router.post("/authority/{record_id}/status")
def authority_status(record_id: UUID, body: AuthorityUpdate, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, AuthorityRecord, record_id)
    svc.validate_source(body.evidence.model_dump())
    obj.status = body.status
    obj.evidence = body.evidence.model_dump()
    obj.history = [*obj.history, {"status": body.status, "reason": body.reason, "evidence": obj.evidence,
                                "actor": str(ctx.user.id), "at": utcnow().isoformat()}]
    svc.event(db, ctx, "authority.status_updated", obj, status=body.status, reason=body.reason)
    db.commit()
    return svc.record_dict(obj)


@router.get("/sites/{site_id}/internal-link-opportunities")
def link_opportunities(site_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.internal_link_opportunities(db, ctx, site_id)


@router.get("/models/policies")
def model_policies(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [svc.record_dict(p) for p in db.scalars(select(ModelPolicy).where(ModelPolicy.tenant_id == ctx.tenant.id))]


@router.get("/models/capabilities")
def model_capabilities(ctx: tenancy.Ctx = Depends(api_ctx)):
    import os

    return {"providers": [{"provider": provider, "configuration_available": bool(os.environ.get(key)),
                            "schema_outputs": True, "tool_access": "none", "network_health": "not_probed",
                            "latency": "measured per invocation", "cost": "tenant supplied dated rate card"}
                           for provider, key in (("openai", "SVE_AI_OPENAI_API_KEY"), ("ollama", "SVE_AI_OLLAMA_URL"))],
            "tasks": svc.TASKS, "retention": "OpenAI requests set store=false; tenant must review provider data terms"}


@router.put("/models/policies")
def model_policy(body: PolicyIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("members.manage")
    data = body.model_dump()
    svc.validate_routes(data["routes"])
    svc._site_lock(db, ctx.tenant.id)
    obj = db.scalar(select(ModelPolicy).where(ModelPolicy.tenant_id == ctx.tenant.id, ModelPolicy.task == body.task))
    if obj is None:
        obj = ModelPolicy(tenant_id=ctx.tenant.id, **data)
        db.add(obj)
    else:
        for key, value in data.items():
            setattr(obj, key, value)
    db.flush()
    svc.event(db, ctx, "model.policy_updated", obj, enabled=obj.enabled, monthly_budget_cents=obj.monthly_budget_cents)
    db.commit()
    return svc.record_dict(obj)


@router.get("/models/prompts")
def prompt_list(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [svc.record_dict(p) for p in db.scalars(select(PromptVersion).where(PromptVersion.tenant_id == ctx.tenant.id)
                                                  .order_by(PromptVersion.created_at.desc()).limit(100))]


@router.post("/models/prompts", status_code=201)
def prompt_create(body: PromptIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from sqlalchemy import func
    ctx.require("site.manage")
    svc._site_lock(db, ctx.tenant.id)
    version = (db.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.tenant_id == ctx.tenant.id,
                                                                      PromptVersion.task == body.task)) or 0) + 1
    obj = PromptVersion(tenant_id=ctx.tenant.id, version=version, owner_id=ctx.user.id, **body.model_dump())
    db.add(obj)
    db.flush()
    svc.event(db, ctx, "prompt.version_created", obj, version=version)
    db.commit()
    return svc.record_dict(obj)


@router.post("/models/evaluate")
def model_evaluate(body: EvaluationIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    obj = svc.scoped(db, ctx, PromptVersion, body.prompt_id)
    categories = {case.category for case in body.cases}
    if not {"grounded", "unsupported_claim", "injection", "invalid_output", "low_confidence"} <= categories:
        raise AppError(422, "Include grounded, unsupported claim, injection, invalid output and low-confidence cases")
    report = svc.evaluate_outputs([c.model_dump() for c in body.cases])
    policy = db.scalar(select(ModelPolicy).where(ModelPolicy.tenant_id == ctx.tenant.id, ModelPolicy.task == obj.task))
    if policy is None:
        raise AppError(409, "Configure the task's model routes before evaluating its prompt")
    previous = obj.evaluation
    report.update(reviewer=str(ctx.user.id), reviewer_note=body.reviewer_note, benchmark=body.benchmark,
                  previous_pass_rate=previous.get("pass_rate"), contract=svc.model_contract(policy))
    obj.evaluation = report
    if report["pass_rate"] != 1:
        obj.active = False
    svc.event(db, ctx, "prompt.evaluated", obj, passed=report["passed"], total=report["total"])
    db.commit()
    return report


@router.post("/models/prompts/{prompt_id}/activate")
def prompt_activate(prompt_id: UUID, body: ActivatePromptIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("members.manage")
    svc._site_lock(db, ctx.tenant.id)
    obj = svc.scoped(db, ctx, PromptVersion, prompt_id)
    if obj.evaluation.get("pass_rate") != 1 or obj.evaluation.get("total", 0) < 5:
        raise AppError(409, "Evaluate this prompt version before activation or rollback")
    policy = db.scalar(select(ModelPolicy).where(ModelPolicy.tenant_id == ctx.tenant.id, ModelPolicy.task == obj.task))
    if policy is None or obj.evaluation.get("contract") != svc.model_contract(policy):
        raise AppError(409, "Re-evaluate this prompt for the current model routes and output contract")
    for other in db.scalars(select(PromptVersion).where(PromptVersion.tenant_id == ctx.tenant.id, PromptVersion.task == obj.task)):
        other.active = other.id == obj.id
    svc.event(db, ctx, "prompt.activated", obj, reason=body.reason, version=obj.version)
    db.commit()
    return svc.record_dict(obj)


@router.post("/models/run")
def model_run(body: ModelRequest, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.record_dict(svc.run_model(db, ctx, body.task, body.brand_id, body.request, body.sensitive))


@router.post("/models/jobs", status_code=202)
def model_job(body: ModelJobRequest, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from .jobs import enqueue
    ctx.require("site.manage")
    brand = svc.scoped(db, ctx, BrandKnowledge, body.brand_id)
    if brand.state != "approved":
        raise AppError(409, "Approve source facts first")
    jid = enqueue(db, "model_task", {"actor_id": str(ctx.user.id), "brand_id": str(brand.id),
                                     "site_id": str(brand.site_id), "task": body.task,
                                     "request": svc.redact_input(body.request), "sensitive": body.sensitive},
                  tenant_id=ctx.tenant.id, key=f"model:{ctx.tenant.id}:{body.idempotency_key}", max_attempts=1)
    db.commit()
    return {"job_id": jid, "state": "queued", "note": "Permissions, provider availability and budgets are rechecked by the worker"}


@router.post("/models/benchmark")
def model_benchmark(body: LiveBenchmarkIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    import time
    ctx.require("members.manage")
    results = []
    start = time.monotonic()
    for case in body.cases:
        try:
            run = svc.run_model(db, ctx, body.task, body.brand_id, case.request)
        except AppError as exc:
            results.append({"name": case.name, "passed": False, "state": "blocked", "reason": exc.message})
            break  # hard policy/availability failure stops the bounded benchmark
        results.append({"name": case.name, "run_id": str(run.id), "passed": run.result.get("status") == case.expected_status,
                        "state": run.state, "latency_ms": run.elapsed_ms, "charged_cents": run.charged_cents,
                        "input_tokens": run.input_tokens, "output_tokens": run.output_tokens})
    seconds = max(time.monotonic() - start, 0.001)
    report = {"results": results, "requested_cases": len(body.cases), "completed_cases": sum("run_id" in r for r in results),
              "pass_rate": sum(r["passed"] for r in results) / len(body.cases),
              "wall_seconds": round(seconds, 3), "tasks_per_minute": round(60 * len(results) / seconds, 2),
              "charged_cents": sum(r.get("charged_cents", 0) for r in results), "hardware": body.hardware,
              "licence": body.licence, "dataset_note": body.dataset_note, "observed_at": utcnow().isoformat(),
              "limitation": "Sequential bounded benchmark with exact expected status checks; semantic quality needs human labels"}
    prompt = db.scalar(select(PromptVersion).where(PromptVersion.tenant_id == ctx.tenant.id,
                                                  PromptVersion.task == body.task, PromptVersion.active.is_(True)))
    if prompt:
        prompt.evaluation = {**prompt.evaluation, "live_benchmark": report}
        svc.event(db, ctx, "model.benchmarked", prompt, completed=report["completed_cases"], passed=report["pass_rate"])
        db.commit()
    return report


@router.get("/models/runs")
def model_runs(limit: int = Query(100, ge=1, le=500), ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [svc.record_dict(p) for p in db.scalars(select(ModelInvocation).where(ModelInvocation.tenant_id == ctx.tenant.id)
                                                  .order_by(ModelInvocation.created_at.desc()).limit(limit))]
