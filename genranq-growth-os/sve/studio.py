"""Server-rendered workflows for knowledge, research, editorial work, entities and model policy."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import intelligence as svc
from . import intelligence_api as api
from . import tenancy, web
from .auth import utcnow
from .deps import check_csrf, get_db, web_ctx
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
from .models import Site

router = APIRouter(include_in_schema=False)
AREAS = ("knowledge", "research", "content", "entities", "models")


def _lines(value: str) -> list[str]:
    return [v.strip() for v in value.splitlines() if v.strip()][:100]


def _source(form) -> dict:
    return {"url": form.get("source_url", ""), "excerpt": form.get("source_excerpt", ""),
            "observed_at": form.get("observed_at") or utcnow().isoformat(), "method": "human_supplied",
            "license_status": form.get("license_status", "first-party or authorized source")}


def _id(value: str) -> UUID:
    try:
        return UUID(value)
    except (ValueError, TypeError):
        raise AppError(422, "Choose an existing record") from None


def render_studio(request: Request, ctx: tenancy.Ctx, db: Session, *, site_id=None, area="knowledge", error=None, status=200):
    sites = list(db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)))
    site = tenancy.get_site(db, ctx, site_id) if site_id else (sites[0] if sites else None)
    scoped_lists = {}
    for key, model in (("brands", BrandKnowledge), ("research", ResearchSet), ("assets", ContentAsset),
                       ("entities", EntityProfile), ("authority", AuthorityRecord)):
        scoped_lists[key] = list(db.scalars(select(model).where(model.tenant_id == ctx.tenant.id, model.site_id == site.id)
                                            .order_by(model.created_at.desc()).limit(100))) if site else []
    policies = list(db.scalars(select(ModelPolicy).where(ModelPolicy.tenant_id == ctx.tenant.id)))
    prompts = list(db.scalars(select(PromptVersion).where(PromptVersion.tenant_id == ctx.tenant.id)
                              .order_by(PromptVersion.created_at.desc()).limit(30)))
    runs = list(db.scalars(select(ModelInvocation).where(ModelInvocation.tenant_id == ctx.tenant.id)
                           .order_by(ModelInvocation.created_at.desc()).limit(20)))
    return web.render(request, "studio.html", status, sites=sites, site=site, area=area if area in AREAS else "knowledge",
                      areas=AREAS, error=error, policies=policies, prompts=prompts, model_runs=runs,
                      saved=request.query_params.get("saved") == "1", now=utcnow().isoformat(), **scoped_lists)


@router.get("/t/{tenant_id}/studio")
def studio(request: Request, site_id: UUID | None = None, area: str = "knowledge",
           ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    return render_studio(request, ctx, db, site_id=site_id, area=area)


@router.post("/t/{tenant_id}/studio/action")
async def studio_action(request: Request, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    form = await request.form(max_fields=100)
    check_csrf(request, str(form.get("csrf", "")))
    ctx.require("site.manage")
    site_id, area = _id(str(form.get("site_id", ""))), str(form.get("area", "knowledge"))
    tenancy.get_site(db, ctx, site_id)
    action = form.get("action", "")
    try:
        if action == "brand_fact":
            latest = db.scalar(select(BrandKnowledge).where(BrandKnowledge.site_id == site_id)
                                .order_by(BrandKnowledge.version.desc()).limit(1))
            facts = [f for f in (latest.facts if latest else []) if f["key"] != form["fact_key"]]
            facts.append({"key": form["fact_key"], "value": form["fact_value"], "source": _source(form)})
            body = api.BrandIn(facts=facts, audience=str(form.get("audience", "")),
                               voice={"notes": str(form.get("voice", ""))},
                               prohibited_claims=_lines(str(form.get("prohibited", ""))))
            svc.save_brand(db, ctx, site_id, body.model_dump())
        elif action == "brand_approve":
            svc.approve_brand(db, ctx, _id(form["brand_id"]), form.getlist("verified_keys"), form.get("reason", ""))
        elif action == "research":
            source = _source(form)
            source["excerpt"] = source["excerpt"] or "Queries supplied by a workspace specialist"
            queries = [{"query": query, "language": form["language"], "country": form["country"], "source": source}
                       for query in _lines(form["queries"])]
            data = api.ResearchIn(name=form["name"], intake={"seeds": _lines(form["queries"]),
                "audience": form.get("audience", ""), "goals": _lines(form.get("goals", "")),
                "exclusions": _lines(form.get("exclusions", "")), "source_note": form.get("source_note", "")}, queries=queries)
            svc.create_research(db, ctx, site_id, data.model_dump(exclude_none=True))
        elif action == "brief":
            links = []
            for line in _lines(form.get("links", "")):
                anchor, _, url = line.partition(" | ")
                if not url:
                    raise AppError(422, "Write internal links as descriptive label | https://your-site/page")
                links.append({"anchor": anchor, "url": url})
            body = api.BriefIn(brand_id=_id(form["brand_id"]), kind=form["kind"], target_url=form["target_url"],
                primary_question=form["question"], intent=form["intent"], subquestions=_lines(form["subquestions"]),
                entities=_lines(form["entities"]), conversion_goal=form["conversion_goal"], internal_links=links,
                unique_evidence_keys=_lines(form.get("evidence_keys", "")), hypothesis=form.get("hypothesis", ""),
                existing_page_action=form.get("existing_page_action", "new"))
            svc.create_brief(db, ctx, site_id, body.model_dump())
        elif action == "research_edit":
            obj = svc.scoped(db, ctx, ResearchSet, _id(form["research_id"]))
            index = int(form["query_index"])
            if index < 0 or index >= len(obj.queries):
                raise AppError(422, "Query no longer exists")
            rows = list(obj.queries)
            rows[index] = {**rows[index], "intent": form["intent"], "intent_confirmed": True,
                           "cluster": form["cluster"].strip() or None, "target_url": form["target_url"].strip() or None,
                           "page_excerpt": form["page_excerpt"], "business_fit": float(form["business_fit"]),
                           "effort": float(form["effort"])}
            body = api.ResearchIn(name=obj.name, intake=obj.intake, queries=rows)
            api.research_revise(obj.id, body, ctx, db)
        elif action == "revise":
            claims = []
            for line in _lines(form.get("claims", "")):
                key, _, assertion = line.partition(" | ")
                if not assertion:
                    raise AppError(422, "Write claim citations as fact_key | exact approved fact text")
                claims.append({"fact_key": key, "text": assertion})
            svc.revise_content(db, ctx, _id(form["asset_id"]), form["body"], claims, form["reason"],
                               brand_id=_id(form["brand_id"]) if form.get("brand_id") else None)
        elif action == "validate":
            svc.validate_asset(db, ctx, _id(form["asset_id"]))
        elif action == "review":
            checks = {k: form.get(k) == "yes" for k in svc.REVIEW_CHECKS}
            svc.review_asset(db, ctx, _id(form["asset_id"]), checks, form["reason"], form.get("decision") == "approve")
        elif action == "schedule":
            when = datetime.fromisoformat(form["scheduled_at"]).replace(tzinfo=UTC)
            api.content_schedule(_id(form["asset_id"]), api.ScheduleIn(scheduled_at=when), ctx, db)
        elif action == "schema":
            mappings = {}
            for line in _lines(form["mappings"]):
                prop, _, key = line.partition(" | ")
                if not key:
                    raise AppError(422, "Write schema mappings as property | fact_key")
                mappings[prop] = key
            body = api.SchemaIn(brand_id=_id(form["brand_id"]), kind=form["kind"], entity_id=form["entity_id"],
                                mappings=mappings, visible_text=form["visible_text"], visible_source=_source(form))
            api.schema_propose(site_id, body, ctx, db)
        elif action == "entity":
            canonical = {key: form.get(key, "") for key in ("name", "address", "telephone", "url", "hours")}
            canonical.update(categories=_lines(form.get("categories", "")), service_areas=_lines(form.get("service_areas", "")))
            svc.save_entity(db, ctx, site_id, api.EntityIn(name=form["name"], canonical=canonical,
                                                         sources=[_source(form)], observations=[]).model_dump())
        elif action == "entity_observe":
            obj = svc.scoped(db, ctx, EntityProfile, _id(form["entity_id"]))
            observation = api.EntityObservation(source=_source(form), authorized=form.get("authorized") == "yes",
                fields={key: form[key] for key in ("name", "address", "telephone", "hours") if form.get(key)})
            obj.observations = [*obj.observations, observation.model_dump()]
            obj.analysis = svc.compare_entity(obj.canonical, obj.observations)
            svc.event(db, ctx, "entity.compared", obj, conflicts=len(obj.analysis["conflicts"]))
            db.commit()
        elif action == "review_draft":
            body = api.ReviewObservation(source=_source(form), external_id=form["external_id"], text=form["text"],
                                         authorized=form.get("authorized") == "yes")
            api.entity_review(_id(form["entity_id"]), body, ctx, db)
        elif action == "local_rank":
            body = api.LocalRankIn(query=form["query"], latitude=float(form["latitude"]), longitude=float(form["longitude"]),
                device=form["device"], language=form["language"], country=form["country"], search_depth=int(form["search_depth"]),
                rank=int(form["rank"]) if form.get("rank") else None, status=form["status"], source=_source(form),
                authorized=form.get("authorized") == "yes")
            api.local_rank(_id(form["entity_id"]), body, ctx, db)
        elif action == "authority":
            body = api.AuthorityIn(source_url=form["source_url"], target_url=form["target_url"], kind=form["kind"],
                                   status=form["status"], evidence=_source(form))
            api.authority_create(site_id, body, ctx, db)
        elif action == "authority_status":
            body = api.AuthorityUpdate(status=form["status"], reason=form["reason"], evidence=_source(form))
            api.authority_status(_id(form["record_id"]), body, ctx, db)
        elif action == "model_policy":
            body = api.PolicyIn(task=form["task"], enabled=form.get("enabled") == "yes",
                routes=[{"provider": form["provider"], "model": form["model"],
                         "input_cents_per_million": float(form["input_rate"]), "output_cents_per_million": float(form["output_rate"]),
                         "pricing_source": form["pricing_source"], "pricing_checked_at": utcnow().isoformat(),
                         "context_limit": int(form.get("context_limit", 16000))}],
                monthly_budget_cents=int(form["budget"]), max_output_tokens=int(form["max_output_tokens"]),
                allow_hosted=form.get("allow_hosted") == "yes", allow_sensitive=form.get("allow_sensitive") == "yes",
                privacy_acknowledgement=form.get("privacy_acknowledgement", ""))
            api.model_policy(body, ctx, db)
        elif action == "prompt":
            api.prompt_create(api.PromptIn(task=form["task"], instructions=form["instructions"]), ctx, db)
        elif action == "prompt_activate":
            api.prompt_activate(_id(form["prompt_id"]), api.ActivatePromptIn(reason=form["reason"]), ctx, db)
        elif action == "model_run":
            svc.run_model(db, ctx, form["task"], _id(form["brand_id"]), form["request"])
        else:
            raise AppError(422, "Unknown studio action")
    except (AppError, ValidationError, ValueError, KeyError) as exc:
        db.rollback()
        message = exc.message if isinstance(exc, AppError) else "Check the required fields, lengths and formats before saving."
        return render_studio(request, ctx, db, site_id=site_id, area=area, error=message,
                             status=exc.status if isinstance(exc, AppError) else 422)
    return web.redirect(f"/t/{ctx.tenant.id}/studio?site_id={site_id}&area={area}&saved=1")
