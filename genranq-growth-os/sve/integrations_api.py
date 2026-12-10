"""Tenant-scoped connection, observation and report contracts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import integrations as svc
from . import tenancy
from .auth import utcnow
from .deps import api_ctx, get_db, get_fetcher, web_user
from .errors import AppError
from .integrations_models import (
    BaselineSnapshot,
    Benchmark,
    BenchmarkQuery,
    Connection,
    MeasurementAlert,
    MeasurementAnnotation,
    OAuthState,
    ReportArtifact,
    ReportSchedule,
    SyncRun,
    VisibilityObservation,
)
from .models import User

router = APIRouter(prefix="/api/v1/t/{tenant_id}", tags=["integrations and measurement"])
browser_router = APIRouter(include_in_schema=False)


@browser_router.get("/oauth/google/callback")
def google_browser_callback(state: str, code: str = "", error: str = "", user: User = Depends(web_user), db: Session = Depends(get_db)):
    import hashlib

    try:
        tenant_id = UUID(state.split(".", 1)[0])
    except (ValueError, AttributeError) as exc:
        raise AppError(400, "Invalid OAuth state") from exc
    ctx = tenancy.context_for(db, user, tenant_id)
    pending = db.scalar(
        select(OAuthState).where(
            OAuthState.tenant_id == tenant_id,
            OAuthState.user_id == user.id,
            OAuthState.state_hash == hashlib.sha256(state.encode()).hexdigest(),
        )
    )
    if not pending or pending.used_at or pending.expires_at <= utcnow():
        raise AppError(400, "OAuth state expired or already used")
    if error or not code:
        pending.used_at = utcnow()
        db.commit()
        raise AppError(400, "Google authorization was declined or did not return a code")
    c = svc.get_connection(db, ctx, pending.connection_id)
    svc.oauth_complete(db, ctx, c, state, code)
    return RedirectResponse(f"/t/{tenant_id}", status_code=303)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectionIn(Input):
    site_id: UUID
    provider: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    config: dict = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict)
    scopes: list[str] = Field(default_factory=list, max_length=20)
    expires_at: datetime | None = None


class RotateIn(Input):
    credentials: dict[str, str]
    scopes: list[str] = Field(max_length=20)
    expires_at: datetime | None = None


class OAuthIn(Input):
    state: str = Field(min_length=16, max_length=200)
    code: str = Field(min_length=1, max_length=2000)


class SyncIn(Input):
    idempotency_key: str = Field(min_length=1, max_length=100)
    start_date: date
    end_date: date
    dimensions: list[str] | None = None
    metrics: list[str] | None = None
    dimension_filter_groups: list[dict] | None = None
    dimension_filter: dict | None = None
    search_type: str | None = None
    url: str | None = Field(default=None, max_length=2000)
    strategy: Literal["mobile", "desktop"] | None = None


class SyncScheduleIn(Input):
    interval_days: int = Field(ge=0, le=90)
    lookback_days: int = Field(default=7, ge=1, le=366)


class BrandIn(Input):
    name: str = Field(min_length=1, max_length=200)
    client: bool = False
    aliases: list[str] = Field(default_factory=list, max_length=20)
    domains: list[str] = Field(min_length=1, max_length=20)


class MethodIn(Input):
    platform: str = Field(min_length=1, max_length=100)
    method: str = Field(min_length=1, max_length=100)
    terms_url: str = Field(min_length=1, max_length=2000)
    authorization_basis: str = Field(min_length=1, max_length=2000)
    retention_days: int = Field(default=30, ge=1, le=365)
    limitations: str = Field(default="", max_length=2000)


class BenchmarkIn(Input):
    site_id: UUID
    name: str = Field(min_length=1, max_length=200)
    brands: list[BrandIn] = Field(min_length=1, max_length=20)
    methods: list[MethodIn] = Field(min_length=1, max_length=20)
    schedule_days: int | None = Field(default=None, ge=1, le=90)


class QueryIn(Input):
    query: str = Field(min_length=1, max_length=2000)
    intent: str = Field(min_length=1, max_length=50)
    country: str = Field(min_length=2, max_length=10)
    language: str = Field(min_length=2, max_length=20)
    region: str = Field(default="", max_length=100)
    audience: str = Field(default="", max_length=200)
    product: str = Field(default="", max_length=200)
    funnel_stage: str = Field(default="", max_length=50)
    weight: float = Field(default=1, gt=0, le=100)


class ApprovalIn(Input):
    rationale: str = Field(min_length=1, max_length=4000)


class ObservationIn(Input):
    query_id: UUID
    external_id: str = Field(min_length=1, max_length=200)
    exact_query: str = Field(min_length=1, max_length=2000)
    platform: str = Field(min_length=1, max_length=100)
    method: str = Field(min_length=1, max_length=100)
    model_version: str = Field(default="", max_length=200)
    run_label: str = Field(min_length=1, max_length=100)
    state: Literal["succeeded", "failed", "blocked", "absent"]
    context: dict
    evidence_url: str = Field(default="", max_length=2000)
    answer: str | None = Field(default=None, max_length=100000)
    citations: list[dict] = Field(default_factory=list, max_length=100)
    error: str | None = Field(default=None, max_length=2000)
    observed_at: datetime


class CollectIn(Input):
    connection_ids: list[UUID] = Field(min_length=1, max_length=7)
    run_label: str = Field(default="", max_length=100)


class CollectScheduleIn(Input):
    connection_ids: list[UUID] = Field(default_factory=list, max_length=7)
    interval_days: int = Field(ge=0, le=90)


class AssessmentIn(Input):
    brand: str = Field(min_length=1, max_length=200)
    sentiment: Literal["positive", "neutral", "mixed", "negative"]
    recommendation: Literal["recommended", "not_recommended"]
    rationale: str = Field(min_length=1, max_length=4000)


class AccuracyIn(Input):
    accuracy: Literal["accurate", "inaccurate", "mixed", "uncertain"]
    rationale: str = Field(min_length=1, max_length=4000)
    evidence_refs: list[str] = Field(min_length=1, max_length=30)


class CitationReviewIn(Input):
    url: str = Field(min_length=1, max_length=2000)
    relevance: Literal["relevant", "irrelevant", "uncertain"]
    rationale: str = Field(min_length=1, max_length=4000)


class BaselineIn(Input):
    site_id: UUID
    name: str = Field(min_length=1, max_length=200)
    start: date
    end: date


class AnnotationIn(Input):
    site_id: UUID
    kind: Literal["deployment", "campaign", "seasonality", "platform_change", "measurement_change", "other"]
    occurred_at: datetime
    description: str = Field(min_length=1, max_length=4000)
    evidence_url: str | None = Field(default=None, max_length=2000)


class ReportScheduleIn(Input):
    site_id: UUID
    name: str = Field(min_length=1, max_length=200)
    interval_days: int = Field(ge=1, le=90)
    window_days: int = Field(default=28, ge=1, le=366)


def row_data(row):
    return jsonable_encoder({col.name: getattr(row, col.name) for col in row.__table__.columns})


@router.get("/capabilities")
def capabilities(ctx: tenancy.Ctx = Depends(api_ctx)):
    return {
        "providers": svc.CAPABILITIES,
        "pricing": "Provider contracts/quotas apply; no current vendor pricing is assumed.",
        "visibility_collection": "User-authorized evidence import. Consumer answer interfaces are not scraped.",
    }


@router.get("/metric-dictionary")
def dictionary(ctx: tenancy.Ctx = Depends(api_ctx)):
    return svc.METRIC_DICTIONARY


@router.get("/connections")
def connections(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), site_id: UUID | None = None):
    q = select(Connection).where(Connection.tenant_id == ctx.tenant.id)
    if site_id:
        tenancy.get_site(db, ctx, site_id)
        q = q.where(Connection.site_id == site_id)
    return [svc.public_connection(c) for c in db.scalars(q.order_by(Connection.created_at.desc()))]


@router.post("/connections", status_code=201)
def connection_create(body: ConnectionIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.public_connection(svc.create_connection(db, ctx, **body.model_dump()))


@router.post("/connections/{connection_id}/rotate")
def connection_rotate(connection_id: UUID, body: RotateIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.public_connection(svc.rotate_connection(db, ctx, connection_id, **body.model_dump()))


@router.post("/connections/{connection_id}/disconnect")
def connection_disconnect(connection_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    c = svc.get_connection(db, ctx, connection_id)
    svc.disconnect(db, ctx, c)
    return svc.public_connection(c)


@router.post("/connections/{connection_id}/oauth/start")
def oauth_start(connection_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.oauth_start(db, ctx, svc.get_connection(db, ctx, connection_id))


@router.post("/connections/{connection_id}/oauth/complete")
def oauth_complete(connection_id: UUID, body: OAuthIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.public_connection(svc.oauth_complete(db, ctx, svc.get_connection(db, ctx, connection_id), body.state, body.code))


@router.post("/connections/{connection_id}/sync", status_code=202)
def sync(connection_id: UUID, body: SyncIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    req = body.model_dump(mode="json", exclude={"idempotency_key"}, exclude_none=True)
    return row_data(svc.queue_sync(db, ctx, svc.get_connection(db, ctx, connection_id), req, body.idempotency_key))


@router.get("/connections/{connection_id}/syncs")
def syncs(connection_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    svc.get_connection(db, ctx, connection_id)
    return [
        row_data(r)
        for r in db.scalars(select(SyncRun).where(SyncRun.connection_id == connection_id).order_by(SyncRun.created_at.desc()).limit(100))
    ]


@router.post("/connections/{connection_id}/schedule")
def sync_schedule(connection_id: UUID, body: SyncScheduleIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.public_connection(svc.schedule_sync(db, ctx, svc.get_connection(db, ctx, connection_id), **body.model_dump()))


@router.get("/connections/{connection_id}/wordpress/{resource}/{resource_id}")
def wordpress_read(
    connection_id: UUID,
    resource: Literal["pages", "posts"],
    resource_id: int,
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
):
    ctx.require("site.manage")
    try:
        return svc.wordpress_snapshot(svc.get_connection(db, ctx, connection_id, provider="wordpress"), resource_id, resource)
    except svc.ProviderFailure as exc:
        raise AppError(502, str(exc)) from exc


@router.post("/connections/{connection_id}/webhook")
async def webhook(connection_id: UUID, request: Request, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > 1_000_000:
            raise AppError(413, "Webhook exceeds 1 MB")
    row, duplicate = svc.receive_webhook(
        db, ctx, connection_id, bytes(buf), request.headers.get("x-sve-timestamp", ""), request.headers.get("x-sve-signature", "")
    )
    return {"receipt_id": row.id, "duplicate": duplicate}


@router.get("/connections/{connection_id}/business-profile")
def business_profile(connection_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    try:
        return svc.business_profile_snapshot(svc.get_connection(db, ctx, connection_id, provider="gbp"))
    except svc.ProviderFailure as exc:
        raise AppError(502, str(exc)) from exc


@router.get("/sites/{site_id}/metrics")
def metrics(
    site_id: UUID,
    start: date,
    end: date,
    connection_id: UUID | None = None,
    metric: str | None = None,
    page: str | None = None,
    query: str | None = None,
    country: str | None = None,
    language: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
):
    rows = svc.metric_rows(
        db, ctx, site_id, start, end, connection_id=connection_id, metric=metric, page=page, query=query, country=country, language=language
    )
    return {"total": len(rows), "summary": svc.aggregate_metrics(rows), "rows": [row_data(r) for r in rows[offset : offset + limit]]}


@router.post("/benchmarks", status_code=201)
def benchmark_create(body: BenchmarkIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.create_benchmark(db, ctx, **body.model_dump()))


@router.get("/benchmarks")
def benchmarks(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), site_id: UUID | None = None):
    q = select(Benchmark).where(Benchmark.tenant_id == ctx.tenant.id)
    if site_id:
        q = q.where(Benchmark.site_id == site_id)
    return [row_data(b) for b in db.scalars(q)]


@router.post("/benchmarks/{benchmark_id}/queries", status_code=201)
def query_create(benchmark_id: UUID, body: QueryIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.add_query(db, ctx, benchmark_id, body.model_dump()))


@router.get("/benchmarks/{benchmark_id}/queries")
def queries(benchmark_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    svc._scoped(db, ctx, Benchmark, benchmark_id)
    return [row_data(q) for q in db.scalars(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == benchmark_id))]


@router.post("/benchmarks/{benchmark_id}/approve")
def benchmark_approve(benchmark_id: UUID, body: ApprovalIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.approve_benchmark(db, ctx, benchmark_id, body.rationale))


@router.post("/benchmarks/{benchmark_id}/observations", status_code=201)
def observation_import(benchmark_id: UUID, body: ObservationIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.import_observation(db, ctx, benchmark_id, body.model_dump()))


@router.get("/benchmarks/{benchmark_id}/observations")
def observations(
    benchmark_id: UUID,
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    platform: str | None = None,
):
    svc._scoped(db, ctx, Benchmark, benchmark_id)
    q = select(VisibilityObservation).where(VisibilityObservation.benchmark_id == benchmark_id)
    if platform:
        q = q.where(VisibilityObservation.platform == platform)
    return [row_data(o) for o in db.scalars(q.order_by(VisibilityObservation.observed_at.desc()).offset(offset).limit(limit))]


@router.post("/observations/{observation_id}/verify-citations")
def citation_verify(observation_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    return row_data(svc.verify_citations(db, ctx, observation_id, fetcher))


@router.post("/observations/{observation_id}/review")
def observation_review(observation_id: UUID, body: AccuracyIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.review_observation(db, ctx, observation_id, **body.model_dump()))


@router.post("/connections/{connection_id}/inspect")
def url_inspection(connection_id: UUID, url: str = Body(..., embed=True, max_length=2000), ctx: tenancy.Ctx = Depends(api_ctx),
                   db: Session = Depends(get_db)):
    ctx.require("site.manage")
    c = svc.get_connection(db, ctx, connection_id, provider="gsc")
    with svc.AdapterHTTP() as http:
        result = svc.inspect_url(c, url, http)
    tenancy.log(db, ctx, "connection.url_inspected", "connection", c.id, url=result["url"], verdict=result["verdict"])
    db.commit()
    return result


@router.post("/connections/{connection_id}/bing/submit")
def bing_submit(connection_id: UUID, urls: list[str] = Body(..., embed=True, max_length=500), ctx: tenancy.Ctx = Depends(api_ctx),
                db: Session = Depends(get_db)):
    ctx.require("site.manage")
    c = svc.get_connection(db, ctx, connection_id, provider="bing")
    with svc.AdapterHTTP() as http:
        result = svc.bing_submit_urls(c, urls, http)
    tenancy.log(db, ctx, "connection.bing_submitted", "connection", c.id, count=result["submitted"])
    db.commit()
    return result


@router.post("/observations/{observation_id}/assessment")
def observation_assessment(observation_id: UUID, body: AssessmentIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.review_brand_assessment(db, ctx, observation_id, **body.model_dump()))


@router.get("/answer-engines")
def answer_engines_catalogue(ctx: tenancy.Ctx = Depends(api_ctx)):
    from .answer_engines import API_LIMITATION, ENGINES, UNSUPPORTED, method_entry

    return {"engines": {k: {**{f: v for f, v in e.items() if f != "credentials"}, "credential_fields": sorted(e["credentials"]),
                            "benchmark_method": method_entry(k)} for k, e in ENGINES.items()},
            "unsupported": UNSUPPORTED, "limitation": API_LIMITATION}


@router.post("/benchmarks/{benchmark_id}/collect")
def benchmark_collect(benchmark_id: UUID, body: CollectIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    from .answer_engines import collect

    return collect(db, ctx, benchmark_id, body.connection_ids, body.run_label)


@router.post("/benchmarks/{benchmark_id}/collect/schedule")
def benchmark_collect_schedule(benchmark_id: UUID, body: CollectScheduleIn, ctx: tenancy.Ctx = Depends(api_ctx),
                               db: Session = Depends(get_db)):
    from .answer_engines import schedule_collection

    bench = schedule_collection(db, ctx, benchmark_id, body.connection_ids, body.interval_days)
    return {"benchmark_id": str(bench.id), "collection": bench.collection, "schedule_days": bench.schedule_days}


@router.post("/observations/{observation_id}/citations/review")
def citation_review(observation_id: UUID, body: CitationReviewIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.review_citation(db, ctx, observation_id, **body.model_dump()))


@router.get("/benchmarks/{benchmark_id}/summary")
def visibility_summary(
    benchmark_id: UUID,
    start: date | None = None,
    end: date | None = None,
    platform: str | None = None,
    country: str | None = None,
    language: str | None = None,
    query_id: UUID | None = None,
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
):
    return svc.visibility_summary(
        db, ctx, benchmark_id, start, end, platform=platform, country=country, language=language, query_id=query_id
    )


@router.post("/baselines", status_code=201)
def baseline_create(body: BaselineIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.save_baseline(db, ctx, **body.model_dump()))


@router.get("/baselines")
def baselines(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [row_data(b) for b in db.scalars(select(BaselineSnapshot).where(BaselineSnapshot.tenant_id == ctx.tenant.id))]


@router.get("/baselines/{baseline_id}/compare")
def baseline_compare(baseline_id: UUID, start: date, end: date, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return svc.compare_baseline(db, ctx, baseline_id, start, end)


@router.post("/annotations", status_code=201)
def annotation_create(body: AnnotationIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    tenancy.get_site(db, ctx, body.site_id)
    if body.occurred_at.tzinfo is None:
        raise AppError(422, "Annotation time must include a timezone")
    row = MeasurementAnnotation(tenant_id=ctx.tenant.id, created_by=ctx.user.id, **body.model_dump())
    db.add(row)
    db.flush()
    tenancy.log(db, ctx, "measurement.annotated", "annotation", row.id, kind=row.kind)
    db.commit()
    return row_data(row)


@router.get("/sites/{site_id}/reports")
def report(
    site_id: UUID,
    start: date,
    end: date,
    format: Literal["json", "csv", "pdf"] = "json",
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
):
    result = svc.build_report(db, ctx, site_id, start, end)
    if format == "csv":
        return Response(
            svc.report_csv(result), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="visibility-report.csv"'}
        )
    if format == "pdf":
        from .reports import render_pdf

        return Response(
            render_pdf(result, (ctx.tenant.branding or {}).get("logo_base64")),
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="visibility-report.pdf"'},
        )
    return result


@router.post("/report-schedules", status_code=201)
def report_schedule(body: ReportScheduleIn, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return row_data(svc.schedule_report(db, ctx, **body.model_dump()))


@router.get("/report-schedules")
def report_schedules(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [row_data(r) for r in db.scalars(select(ReportSchedule).where(ReportSchedule.tenant_id == ctx.tenant.id))]


@router.post("/report-schedules/{schedule_id}/cancel")
def report_cancel(schedule_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("site.manage")
    schedule = svc._scoped(db, ctx, ReportSchedule, schedule_id)
    schedule.active = False
    tenancy.log(db, ctx, "report.schedule_cancelled", "report_schedule", schedule.id)
    db.commit()
    return row_data(schedule)


@router.get("/reports")
def report_artifacts(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [
        row_data(r)
        for r in db.scalars(
            select(ReportArtifact).where(ReportArtifact.tenant_id == ctx.tenant.id).order_by(ReportArtifact.created_at.desc()).limit(100)
        )
    ]


@router.post("/sites/{site_id}/alerts/check")
def alerts_check(
    site_id: UUID,
    baseline_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    drop_threshold: float = Query(0.3, ge=0.05, le=1),
    ctx: tenancy.Ctx = Depends(api_ctx),
    db: Session = Depends(get_db),
):
    return [
        row_data(a)
        for a in svc.check_alerts(db, ctx, site_id, baseline_id=baseline_id, start=start, end=end, drop_threshold=drop_threshold)
    ]


@router.get("/alerts")
def alerts(ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    return [
        row_data(a)
        for a in db.scalars(
            select(MeasurementAlert)
            .where(MeasurementAlert.tenant_id == ctx.tenant.id)
            .order_by(MeasurementAlert.created_at.desc())
            .limit(200)
        )
    ]


@router.post("/alerts/{alert_id}/acknowledge")
def alert_ack(alert_id: UUID, ctx: tenancy.Ctx = Depends(api_ctx), db: Session = Depends(get_db)):
    ctx.require("finding.triage")
    alert = svc._scoped(db, ctx, MeasurementAlert, alert_id)
    alert.acknowledged_at = utcnow()
    tenancy.log(db, ctx, "alert.acknowledged", "alert", alert.id)
    db.commit()
    return row_data(alert)
