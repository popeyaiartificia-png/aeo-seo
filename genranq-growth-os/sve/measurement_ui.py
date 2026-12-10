"""Cookie-authenticated, CSRF-protected measurement workbench with named forms."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import integrations as svc
from . import integrations_api as schemas
from . import search_data, tenancy, web
from .answer_engines import API_LIMITATION, ENGINES, call_engine, method_entry, schedule_collection
from .auth import utcnow
from .deps import check_csrf, get_db, get_fetcher, web_ctx
from .errors import AppError
from .integrations_models import (
    BaselineSnapshot,
    Benchmark,
    BenchmarkQuery,
    Connection,
    MeasurementAlert,
    MeasurementAnnotation,
    ReportArtifact,
    ReportSchedule,
    SyncRun,
    VisibilityObservation,
)
from .models import Site

router = APIRouter(include_in_schema=False)
AREAS = {"connections", "visibility", "reports"}
EXTRA_CREDENTIALS = {
    "bing": ("api_key",),
    "dataforseo": ("login", "password"),
    "moz": ("access_id", "secret_key"),
    "ahrefs": ("api_key",),
    **{name: tuple(sorted(keys)) for name, keys in svc.ANSWER_ENGINE_CREDENTIALS.items()},
}


def _url(ctx, site_id, area, **params):
    return f"/t/{ctx.tenant.id}/measurements?" + urlencode({"site_id": str(site_id), "area": area, **params})


def _page(
    request,
    ctx,
    db,
    site_id=None,
    area="connections",
    benchmark_id=None,
    start=None,
    end=None,
    baseline_id=None,
    error=None,
    status=200,
    filters=None,
    lookup=None,
):
    filters = filters or {}
    if area not in AREAS:
        raise AppError(404, "Unknown measurement area")
    sites = list(db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)))
    site = tenancy.get_site(db, ctx, site_id) if site_id else (sites[0] if sites else None)
    end = end or utcnow().date()
    start = start or end - timedelta(days=27)
    if end < start or (end - start).days > 366:
        raise AppError(422, "Select an ordered date range of at most 367 days")
    data = {
        "sites": sites,
        "site": site,
        "area": area,
        "start": start,
        "end": end,
        "capabilities": svc.CAPABILITIES,
        "google_providers": svc.GOOGLE_SCOPES,
        "extra_credentials": EXTRA_CREDENTIALS,
        "answer_engines": ENGINES,
        "form_key": str(uuid.uuid4()),
        "now": utcnow().strftime("%Y-%m-%dT%H:%M"),
        "saved": request.query_params.get("saved") == "1",
        "error": error,
        "filters": filters,
        "lookup": lookup,
    }
    if site:
        data["base"] = f"/t/{ctx.tenant.id}/measurements"
        connections = list(db.scalars(select(Connection).where(Connection.site_id == site.id).order_by(Connection.created_at)))
        data["connections"] = [svc.public_connection(c) for c in connections]
        data["syncs"] = list(
            db.scalars(select(SyncRun).join(Connection).where(Connection.site_id == site.id).order_by(SyncRun.created_at.desc()).limit(30))
        )
        data["connection_names"] = {c.id: c.name for c in connections}
        benchmarks = list(db.scalars(select(Benchmark).where(Benchmark.site_id == site.id).order_by(Benchmark.created_at.desc())))
        bench = svc._scoped(db, ctx, Benchmark, benchmark_id) if benchmark_id else (benchmarks[0] if benchmarks else None)
        if bench and bench.site_id != site.id:
            raise AppError(404, "Benchmark not found for this website")
        data.update(benchmarks=benchmarks, benchmark=bench)
        if bench:
            data["queries"] = list(db.scalars(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == bench.id)))
            data["observations"] = list(
                db.scalars(
                    select(VisibilityObservation)
                    .where(VisibilityObservation.benchmark_id == bench.id)
                    .order_by(VisibilityObservation.observed_at.desc())
                    .limit(30)
                )
            )
            data["visibility"] = svc.visibility_summary(
                db, ctx, bench.id, start, end, **{k: filters.get(k) for k in ("platform", "country", "language", "query_id")}
            )
            every = list(db.scalars(select(VisibilityObservation).where(VisibilityObservation.benchmark_id == bench.id)
                                    .order_by(VisibilityObservation.observed_at).limit(5000)))
            data["story"] = visibility_story(every, bench, data["queries"], request.query_params.get("cite", "")[:200])
        data["baselines"] = list(
            db.scalars(select(BaselineSnapshot).where(BaselineSnapshot.site_id == site.id).order_by(BaselineSnapshot.created_at.desc()))
        )
        if baseline_id:
            baseline = svc._scoped(db, ctx, BaselineSnapshot, baseline_id)
            if baseline.site_id != site.id:
                raise AppError(404, "Baseline not found for this website")
            data["comparison"] = svc.compare_baseline(db, ctx, baseline.id, start, end)
            data["selected_baseline"] = baseline
        if area == "reports":
            data["report"] = svc.build_report(db, ctx, site.id, start, end)
            detail_rows = svc.metric_rows(
                db,
                ctx,
                site.id,
                start,
                end,
                **{k: filters.get(k) for k in ("connection_id", "metric", "page", "query", "country", "language")},
            )
            data.update(metric_rows=detail_rows[:200], metric_count=len(detail_rows), metric_summary=svc.aggregate_metrics(detail_rows))
            data["report_schedules"] = list(db.scalars(select(ReportSchedule).where(ReportSchedule.site_id == site.id)))
            data["artifacts"] = list(
                db.scalars(
                    select(ReportArtifact).where(ReportArtifact.site_id == site.id).order_by(ReportArtifact.created_at.desc()).limit(30)
                )
            )
            data["alerts"] = list(
                db.scalars(
                    select(MeasurementAlert)
                    .where(MeasurementAlert.site_id == site.id)
                    .order_by(MeasurementAlert.created_at.desc())
                    .limit(100)
                )
            )
    return web.render(request, "measurements.html", status=status, **data)


def visibility_story(observations, bench, queries, cite: str = "") -> dict:
    """Trend by collection round per brand, the citation-source ledger, and (when a domain is chosen) the source answers
    behind it. Everything is derived from stored, authorized observations; nothing is fetched here."""
    from collections import Counter, OrderedDict
    from urllib.parse import urlsplit

    ok = [o for o in observations if o.state == "succeeded"]
    rounds: OrderedDict = OrderedDict()
    for o in ok:
        rounds.setdefault(o.run_label or o.observed_at.date().isoformat(), []).append(o)
    brands = sorted(bench.brands or [], key=lambda b: not b.get("client"))
    series = []
    for b in brands[:6]:
        vals = []
        for rows in rounds.values():
            hits = sum(any(x.get("brand") == b["name"] and x.get("mentioned") for x in o.extraction.get("brands", [])) for o in rows)
            vals.append(round(100 * hits / len(rows), 1) if rows else None)
        series.append({"name": b["name"] + (" (you)" if b.get("client") else ""), "values": vals})
    owners = {d.lower().removeprefix("www."): b["name"] for b in brands for d in b.get("domains", [])}

    def domain_of(c):
        return ((c.get("verification") or {}).get("domain") or urlsplit(c.get("url", "")).hostname or "").lower().removeprefix("www.")

    counts = Counter(domain_of(c) for o in ok for c in o.extraction.get("citations", []))
    ledger = [{"domain": d, "answers": n, "owner": next((owners[k] for k in owners if d == k or d.endswith("." + k)), "Third party")}
              for d, n in counts.most_common(30) if d]
    qmap = {str(q.id): q.query for q in queries}
    answers = []
    if cite:
        for o in reversed(ok):
            urls = [c.get("url") for c in o.extraction.get("citations", []) if domain_of(c) == cite.lower()]
            if urls:
                text = o.answer or ""
                answers.append({"id": str(o.id), "question": qmap.get(str(o.query_id), "Question removed"), "platform": o.platform,
                                "model": o.model_version, "round": o.run_label, "observed_at": o.observed_at,
                                "evidence_url": o.evidence_url,
                                "cited_urls": urls, "excerpt": text[:700] + ("…" if len(text) > 700 else ""),
                                "mentions": [x["brand"] for x in o.extraction.get("brands", []) if x.get("mentioned")]})
                if len(answers) >= 25:
                    break
    return {"labels": list(rounds.keys()), "series": series, "ledger": ledger, "cite": cite.lower(), "answers": answers,
            "successful": len(ok), "attempted": len(observations)}


@router.get("/t/{tenant_id}/measurements")
def measurements(
    request: Request,
    site_id: uuid.UUID | None = None,
    area: str = "connections",
    benchmark_id: uuid.UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    baseline_id: str = "",
    ctx=Depends(web_ctx),
    db: Session = Depends(get_db),
):
    try:
        baseline = uuid.UUID(baseline_id) if baseline_id else None
        filters = {k: request.query_params.get(k, "")[:2000] for k in ("platform", "country", "language", "metric", "page", "query")}
        filters.update(
            {k: uuid.UUID(request.query_params[k]) if request.query_params.get(k) else None for k in ("query_id", "connection_id")}
        )
    except ValueError as exc:
        raise AppError(422, "Select a valid baseline") from exc
    return _page(request, ctx, db, site_id, area, benchmark_id, start, end, baseline, filters=filters)


def _export(report, format, logo=None):
    if format == "pdf":
        from .reports import render_pdf

        payload, media = render_pdf(report, logo), "application/pdf"
    elif format == "csv":
        payload, media = svc.report_csv(report), "text/csv"
    else:
        payload, media = json.dumps(report, ensure_ascii=False), "application/json"
    return Response(payload, media_type=media, headers={"Content-Disposition": f'attachment; filename="visibility-report.{format}"'})


@router.get("/t/{tenant_id}/measurements/export")
def export(
    site_id: uuid.UUID,
    start: date,
    end: date,
    format: Literal["pdf", "csv", "json"] = "pdf",
    ctx=Depends(web_ctx),
    db: Session = Depends(get_db),
):
    return _export(svc.build_report(db, ctx, site_id, start, end), format, (ctx.tenant.branding or {}).get("logo_base64"))


@router.get("/t/{tenant_id}/measurements/reports/{report_id}")
def saved_export(report_id: uuid.UUID, format: Literal["pdf", "csv", "json"] = "pdf", ctx=Depends(web_ctx), db: Session = Depends(get_db)):
    return _export(svc._scoped(db, ctx, ReportArtifact, report_id).payload, format, (ctx.tenant.branding or {}).get("logo_base64"))


def _text(form, key, default="", max_length=4000, strip=True):
    value = form.get(key, default)
    if not isinstance(value, str) or len(value) > max_length:
        raise AppError(422, f"Invalid {key.replace('_', ' ')}")
    return value.strip() if strip else value


def _id(form, key):
    try:
        return uuid.UUID(_text(form, key))
    except ValueError as exc:
        raise AppError(422, f"Select a valid {key.replace('_id', '').replace('_', ' ')}") from exc


def _when(form, key):
    try:
        value = datetime.fromisoformat(_text(form, key))
        # All datetime-local controls on this screen are explicitly labelled UTC.
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    except ValueError as exc:
        raise AppError(422, f"Enter a valid {key.replace('_', ' ')} in UTC") from exc


def _list(form, key):
    return [s.strip() for s in _text(form, key).replace("\n", ",").split(",") if s.strip()]


def _credentials(form, provider):
    keys = {
        "gsc": ["access_token", "refresh_token"],
        "ga4": ["access_token", "refresh_token"],
        "gbp": ["access_token", "refresh_token"],
        "pagespeed": ["api_key"],
        "wordpress": ["username", "application_password"],
        "webhook": ["signing_secret"],
        **EXTRA_CREDENTIALS,
    }[provider]
    values = {key: _text(form, f"{provider}_{key}" if provider in EXTRA_CREDENTIALS else key, max_length=10000) for key in keys}
    return {key: value for key, value in values.items() if value}


def _scopes(form, provider, credentials):
    if provider in svc.GOOGLE_SCOPES:
        return [svc.GOOGLE_SCOPES[provider]] if credentials else []
    if provider == "wordpress":
        return ["pages.read", "posts.read"] + (["pages.write", "posts.write"] if _text(form, "wordpress_write") == "on" else [])
    if provider == "webhook":
        return ["events.receive"] + (["leads.write"] if _text(form, "crm_write") == "on" else [])
    return []


@router.post("/t/{tenant_id}/measurements/{action}")
async def action(request: Request, action: str, ctx=Depends(web_ctx), db: Session = Depends(get_db), fetcher=Depends(get_fetcher)):
    form = await request.form(max_fields=100, max_files=0, max_part_size=150000)
    check_csrf(request, _text(form, "csrf"))
    ctx.require("finding.triage" if action in {"review", "citation-review", "alert-ack"} else "site.manage")
    site_id = _id(form, "site_id")
    site = tenancy.get_site(db, ctx, site_id)
    area = _text(form, "area", "connections")
    if area not in AREAS:
        raise AppError(422, "Unknown measurement area")
    benchmark_id = None

    def owned(model, key):
        row = svc._scoped(db, ctx, model, _id(form, key))
        if getattr(row, "site_id", site.id) != site.id:
            raise AppError(404, "Record not found for this website")
        return row

    try:
        if action == "connection-create":
            provider = _text(form, "provider")
            if provider not in svc.CAPABILITIES:
                raise AppError(422, "Choose a supported provider")
            config = {k: _text(form, k) for k in ("property", "property_id", "location_id", "base_url", "endpoint", "site_url", "model")}
            if provider.startswith("dataforseo"):
                try:
                    config["location_codes"] = json.loads(_text(form, "location_codes") or "{}")
                except ValueError as exc:
                    raise AppError(422, "Enter location codes as a JSON object") from exc
            creds = _credentials(form, provider)
            body = schemas.ConnectionIn(
                site_id=site.id,
                provider=provider,
                name=_text(form, "name"),
                config=config,
                credentials=creds,
                scopes=_scopes(form, provider, creds),
            )
            svc.create_connection(db, ctx, **body.model_dump())
        elif action in {"inspect", "keyword-ideas", "serp", "competitors", "backlinks", "unlinked-mentions", "authority", "local-grid"}:
            connection_id = _id(form, "connection_id")
            provider = "gsc" if action == "inspect" else (None if action == "authority" else "dataforseo")
            svc.get_connection(db, ctx, connection_id, site_id=site.id, provider=provider)
            if action == "inspect":
                lookup = schemas.url_inspection(connection_id, _text(form, "url", max_length=2000), ctx, db)
            elif action == "authority":
                lookup = search_data.r_authority(site.id, {"targets": [site.domain], "connection_ids": [str(connection_id)]}, ctx, db)
            elif action == "local-grid":
                try:
                    lat, lng = (float(_text(form, key)) for key in ("lat", "lng"))
                except ValueError as exc:
                    raise AppError(422, "Enter valid latitude and longitude") from exc
                keyword = _text(form, "term", max_length=200)
                business = _text(form, "business", max_length=200)
                if not keyword or not business:
                    raise AppError(422, "Enter a keyword and business name")
                lookup = search_data.r_grid(site.id, {"connection_id": str(connection_id), "keyword": keyword,
                                                     "business": business, "lat": lat, "lng": lng, "size": 3,
                                                     "language": _text(form, "language", max_length=12).lower()}, ctx, db)
            else:
                term = _text(form, "term", max_length=200)
                if not term and action in {"keyword-ideas", "serp", "unlinked-mentions"}:
                    raise AppError(422, "Enter a keyword or brand name")
                body = {"connection_id": str(connection_id), "seed": term, "keyword": term, "brand": term,
                        "country": _text(form, "country", max_length=2).upper(),
                        "language": _text(form, "language", max_length=12).lower(),
                        "device": _text(form, "device", max_length=7)}
                routes = {"keyword-ideas": search_data.r_keywords, "serp": search_data.r_serp,
                          "competitors": search_data.r_competitors, "backlinks": search_data.r_backlinks}
                if action == "unlinked-mentions":
                    lookup = search_data.r_unlinked(site.id, body, ctx, db, fetcher)
                else:
                    lookup = routes[action](site.id, body, ctx, db)
            return _page(request, ctx, db, site.id, area, lookup=lookup)
        elif action in {"connection-rotate", "connection-disconnect", "connection-oauth", "sync", "sync-schedule"}:
            c = svc.get_connection(db, ctx, _id(form, "connection_id"), site_id=site.id)
            if action == "connection-rotate":
                creds = _credentials(form, c.provider)
                if not creds:
                    raise AppError(422, "Enter the replacement credentials")
                svc.rotate_connection(
                    db, ctx, c.id, creds, _scopes(form, c.provider, creds), _when(form, "expires_at") if _text(form, "expires_at") else None
                )
            elif action == "connection-disconnect":
                svc.disconnect(db, ctx, c)
            elif action == "connection-oauth":
                return web.redirect(svc.oauth_start(db, ctx, c)["authorization_url"])
            elif action == "sync-schedule":
                body = schemas.SyncScheduleIn(interval_days=_text(form, "interval_days"), lookback_days=_text(form, "lookback_days"))
                svc.schedule_sync(db, ctx, c, **body.model_dump())
            else:
                body = schemas.SyncIn(
                    idempotency_key=_text(form, "idempotency_key"),
                    start_date=_text(form, "start_date"),
                    end_date=_text(form, "end_date"),
                    dimensions=_list(form, "dimensions") or None,
                    metrics=_list(form, "metrics") or None,
                    url=_text(form, "url") or None,
                    strategy=_text(form, "strategy") or None,
                )
                data = body.model_dump(mode="json", exclude_none=True)
                svc.queue_sync(db, ctx, c, data, data.pop("idempotency_key"))
        elif action == "prompt-preview":
            connection = svc.get_connection(db, ctx, _id(form, "connection_id"), site_id=site.id)
            if connection.provider not in ENGINES:
                raise AppError(422, "Choose an answer engine connection")
            if tenancy.is_paused(db, ctx.tenant.id, site.id, "integration_sync"):
                raise AppError(409, "Collection is paused for this site")
            svc.require_connection(connection)
            query = BenchmarkQuery(
                query=_text(form, "query", max_length=2000),
                country=_text(form, "country", max_length=2).upper(),
                language=_text(form, "language", max_length=20),
                region=_text(form, "region", max_length=100),
            )
            valid_country = len(query.country) == 2 and query.country.isascii() and query.country.isalpha()
            if not query.query or not valid_country or not query.language:
                raise AppError(422, "Enter a question, a two-letter country code, and a language code")
            result = await run_in_threadpool(call_engine, connection.provider, connection.config, svc.connection_secrets(connection), query)
            tenancy.log(db, ctx, "visibility.prompt_preview", "connection", connection.id, state=result["state"])
            db.commit()
            return _page(request, ctx, db, site.id, area, lookup={
                "platform": ENGINES[connection.provider]["platform"], "limitation": API_LIMITATION,
                "query": query.query, **result,
            })
        elif action == "collection-schedule":
            bench = owned(Benchmark, "benchmark_id")
            benchmark_id = bench.id
            body = schemas.CollectScheduleIn(connection_ids=form.getlist("engine_connection"), interval_days=_text(form, "interval_days"))
            if body.interval_days and (bench.state != "approved" or not body.connection_ids):
                raise AppError(422, "Approve the benchmark and select at least one answer connection")
            for connection_id in body.connection_ids:
                c = svc.get_connection(db, ctx, connection_id, site_id=site.id)
                if c.provider not in ENGINES:
                    raise AppError(422, "Select a supported answer engine")
                method = method_entry(c.provider)
                if not any(m["platform"] == method["platform"] and m["method"] == method["method"] for m in bench.methods):
                    raise AppError(422, "The benchmark must approve the selected answer collection method")
            schedule_collection(db, ctx, bench.id, body.connection_ids, body.interval_days)
        elif action == "benchmark-create":
            brands = [
                {
                    "name": _text(form, "brand_name"),
                    "client": True,
                    "domains": _list(form, "brand_domains"),
                    "aliases": _list(form, "brand_aliases"),
                }
            ]
            for i in range(1, 4):
                if _text(form, f"competitor_{i}_name"):
                    brands.append(
                        {
                            "name": _text(form, f"competitor_{i}_name"),
                            "domains": _list(form, f"competitor_{i}_domains"),
                            "aliases": _list(form, f"competitor_{i}_aliases"),
                        }
                    )
            methods = [
                {
                    "platform": _text(form, "platform"),
                    "method": _text(form, "method"),
                    "terms_url": _text(form, "terms_url"),
                    "authorization_basis": _text(form, "authorization_basis"),
                    "retention_days": _text(form, "retention_days", "30"),
                    "limitations": _text(form, "limitations"),
                }
            ] if _text(form, "platform") else []
            for provider in dict.fromkeys(form.getlist("engine_provider")):
                if provider not in ENGINES:
                    raise AppError(422, "Select a supported answer engine")
                methods.append(method_entry(provider))
            body = schemas.BenchmarkIn(
                site_id=site.id,
                name=_text(form, "name"),
                brands=brands,
                methods=methods,
                schedule_days=_text(form, "schedule_days") or None,
            )
            bench = svc.create_benchmark(db, ctx, **body.model_dump())
            benchmark_id = bench.id
        elif action in {"query", "approve", "observation"}:
            bench = owned(Benchmark, "benchmark_id")
            benchmark_id = bench.id
            if action == "query":
                keys = ("query", "intent", "country", "language", "region", "audience", "product", "funnel_stage")
                body = schemas.QueryIn(**{k: _text(form, k) for k in keys}, weight=_text(form, "weight", "1"))
                svc.add_query(db, ctx, bench.id, body.model_dump())
            elif action == "approve":
                svc.approve_benchmark(db, ctx, bench.id, _text(form, "rationale"))
            else:
                try:
                    method = bench.methods[int(_text(form, "method_index", "0"))]
                except (ValueError, IndexError) as exc:
                    raise AppError(422, "Select an approved observation interface") from exc
                body = schemas.ObservationIn(
                    query_id=_id(form, "query_id"),
                    external_id=_text(form, "external_id"),
                    exact_query=_text(form, "exact_query", strip=False),
                    platform=method["platform"],
                    method=method["method"],
                    model_version=_text(form, "model_version"),
                    run_label=_text(form, "run_label"),
                    state=_text(form, "state"),
                    context={k: _text(form, k) for k in ("country", "language", "region", "session", "device", "personalization")},
                    evidence_url=_text(form, "evidence_url"),
                    answer=_text(form, "answer", max_length=100000, strip=False) or None,
                    citations=[{"url": u, "kind": "linked_citation"} for u in _list(form, "citation_urls")],
                    error=_text(form, "error") or None,
                    observed_at=_when(form, "observed_at"),
                )
                svc.import_observation(db, ctx, bench.id, body.model_dump())
        elif action in {"review", "verify-citations", "citation-review"}:
            obs = svc._scoped(db, ctx, VisibilityObservation, _id(form, "observation_id"))
            bench = svc._scoped(db, ctx, Benchmark, obs.benchmark_id)
            if bench.site_id != site.id:
                raise AppError(404, "Observation not found for this website")
            benchmark_id = bench.id
            if action == "review":
                body = schemas.AccuracyIn(
                    accuracy=_text(form, "accuracy"), rationale=_text(form, "rationale"), evidence_refs=_list(form, "evidence_refs")
                )
                svc.review_observation(db, ctx, obs.id, **body.model_dump())
            elif action == "citation-review":
                body = schemas.CitationReviewIn(
                    url=_text(form, "citation_url"), relevance=_text(form, "relevance"), rationale=_text(form, "rationale")
                )
                svc.review_citation(db, ctx, obs.id, **body.model_dump())
            else:
                svc.verify_citations(db, ctx, obs.id, fetcher)
        elif action == "baseline":
            body = schemas.BaselineIn(
                site_id=site.id, name=_text(form, "name"), start=_text(form, "start_date"), end=_text(form, "end_date")
            )
            svc.save_baseline(db, ctx, **body.model_dump())
        elif action == "annotation":
            body = schemas.AnnotationIn(
                site_id=site.id,
                kind=_text(form, "kind"),
                occurred_at=_when(form, "occurred_at"),
                description=_text(form, "description"),
                evidence_url=_text(form, "evidence_url") or None,
            )
            row = MeasurementAnnotation(tenant_id=ctx.tenant.id, created_by=ctx.user.id, **body.model_dump())
            db.add(row)
            db.flush()
            tenancy.log(db, ctx, "measurement.annotated", "annotation", row.id, kind=row.kind)
            db.commit()
        elif action == "report-schedule":
            body = schemas.ReportScheduleIn(
                site_id=site.id,
                name=_text(form, "name"),
                interval_days=_text(form, "interval_days"),
                window_days=_text(form, "window_days"),
            )
            svc.schedule_report(db, ctx, **body.model_dump())
        elif action == "report-cancel":
            row = owned(ReportSchedule, "schedule_id")
            row.active = False
            tenancy.log(db, ctx, "report.schedule_cancelled", "report_schedule", row.id)
            db.commit()
        elif action == "alerts-check":
            if _text(form, "baseline_id"):
                baseline = owned(BaselineSnapshot, "baseline_id")
                period = schemas.BaselineIn(
                    site_id=site.id, name="Alert check", start=_text(form, "start_date"), end=_text(form, "end_date")
                )
                try:
                    threshold = float(_text(form, "drop_threshold", "0.3"))
                except ValueError as exc:
                    raise AppError(422, "Drop threshold must be a ratio between 0.05 and 1") from exc
                svc.check_alerts(db, ctx, site.id, baseline_id=baseline.id, start=period.start, end=period.end, drop_threshold=threshold)
            else:
                svc.check_alerts(db, ctx, site.id)
        elif action == "alert-ack":
            row = owned(MeasurementAlert, "alert_id")
            row.acknowledged_at = utcnow()
            tenancy.log(db, ctx, "alert.acknowledged", "alert", row.id)
            db.commit()
        else:
            raise AppError(404, "Unknown measurement action")
    except (AppError, ValidationError, svc.ProviderFailure) as exc:
        db.rollback()
        if isinstance(exc, ValidationError):
            message = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors())
            status = 422
        else:
            message, status = str(exc), getattr(exc, "status", 502)
        return _page(request, ctx, db, site.id, area, benchmark_id, error=message, status=status)
    params = {"saved": "1"}
    if benchmark_id:
        params["benchmark_id"] = str(benchmark_id)
    return web.redirect(_url(ctx, site.id, area, **params))
