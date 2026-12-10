"""Feature workspace: one consistent, plain-language screen per AEO/SEO capability.

Each feature declares what it does in everyday words, what it needs (a site, a connection), a small form, and a handler
that calls the existing service layer. Results render as readable tables. Pages are script-free (strict CSP) and every
POST is CSRF-checked; permissions stay enforced by the service functions themselves.
"""
from __future__ import annotations

import json
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import tenancy, web
from .auth import utcnow
from .deps import check_csrf, get_db, get_fetcher, web_ctx
from .errors import AppError
from .models import Site

router = APIRouter(include_in_schema=False)
AI_REFERRERS = ("chatgpt.com", "chat.openai.com", "perplexity.ai", "gemini.google.com", "claude.ai", "copilot.microsoft.com",
                "bing.com/chat", "you.com", "phind.com", "deepseek.com", "grok.com", "meta.ai")

# ---------------------------------------------------------------- helpers


def _uuid(v: str, label: str) -> UUID:
    try:
        return UUID(str(v).strip())
    except ValueError as e:
        raise AppError(422, f"Choose a {label}") from e


def _lines(v: str, limit: int = 500) -> list[str]:
    return [x.strip() for x in (v or "").splitlines() if x.strip()][:limit]


def _http():
    from .integrations import AdapterHTTP
    return AdapterHTTP()


def _conn(db, ctx, site, v, prefix: str):
    from .integrations import get_connection

    c = get_connection(db, ctx, _uuid(v.get("connection_id", ""), "connection"), site_id=site.id)
    if not c.provider.startswith(prefix):
        raise AppError(422, "That connection is for a different service")
    return c


# ---------------------------------------------------------------- handlers (thin wrappers over the service layer)


def h_connect(db, ctx, site, v, fetcher):
    from .integrations import ANSWER_ENGINE_CREDENTIALS, create_connection, public_connection

    provider = v.get("provider", "")
    creds_fields = ANSWER_ENGINE_CREDENTIALS.get(provider) or {"dataforseo": {"login", "password"}, "moz": {"access_id", "secret_key"},
                                                                "ahrefs": {"api_key"}, "bing": {"api_key"}, "pagespeed": {"api_key"}}.get(provider)
    if not creds_fields:
        raise AppError(422, "Choose a service")
    pair = {"api_key": v.get("api_key", ""), "login": v.get("login", ""), "password": v.get("password", ""),
            "access_id": v.get("login", ""), "secret_key": v.get("password", "")}
    creds = {k: pair[k].strip() for k in creds_fields}
    if not all(creds.values()):
        raise AppError(422, "Enter the key (or login and password) for this service")
    codes = {}
    for line in _lines(v.get("location_codes", ""), 50):
        if "=" in line:
            k, val = line.split("=", 1)
            codes[k.strip().upper()] = val.strip()
    config = {"model": v.get("model", "").strip(), "location_codes": codes, "site_url": v.get("site_url", "").strip() or site.start_url}
    c = create_connection(db, ctx, site.id, provider, v.get("name") or provider, config, creds, [])
    return {"message": f"Connected {provider}. It now appears in every feature that uses it.", "connection": public_connection(c)}


def h_answer_runs(db, ctx, site, v, fetcher):
    from .answer_engines import ENGINES, collect
    from .integrations_models import Connection

    bench = _uuid(v.get("benchmark_id", ""), "benchmark")
    ids = [c.id for c in db.scalars(select(Connection).where(Connection.site_id == site.id, Connection.provider.in_(list(ENGINES)),
                                                             Connection.revoked_at.is_(None)))]
    if v.get("connection_id"):
        ids = [_uuid(v["connection_id"], "engine")]
    if not ids:
        raise AppError(409, "Connect at least one AI engine first (Connect a service)")
    out = collect(db, ctx, bench, ids, v.get("run_label", ""))
    return {"message": f"Collected {len(out['observations'])} answers in run {out['run_label']}. Open Measurements → Visibility for rates.",
            "answers": out["observations"], "skipped": out["skipped"]}


def h_llms(db, ctx, site, v, fetcher):
    from .aeo import generate_llms_txt, validate_llms_txt
    from .models import CrawlRun, Page

    if v.get("mode") == "check":
        return validate_llms_txt(v.get("text", ""))
    run = db.scalar(select(CrawlRun).where(CrawlRun.site_id == site.id, CrawlRun.state.in_(("completed", "partial")))
                    .order_by(CrawlRun.created_at.desc()).limit(1))
    if not run:
        raise AppError(409, "Run a website audit first; the draft is built from your crawled pages")
    pages = [{"url": u, "title": (d or {}).get("title"), "description": (d or {}).get("meta_description"), "depth": dp}
             for u, dp, d in db.execute(select(Page.url, Page.depth, Page.data).where(Page.run_id == run.id, Page.status_code == 200))
             if "title" in (d or {}) and not (d or {}).get("noindex")]
    text = generate_llms_txt(site.name or site.domain, v.get("summary", ""), pages)
    return {"llms_txt": text, "check": validate_llms_txt(text), "next_step": f"Save this as https://{site.domain}/llms.txt"}


def h_logs(db, ctx, site, v, fetcher):
    from .aeo import analyse_crawler_logs
    from .crawler import robots_from_record
    from .models import CrawlRun

    run = db.scalar(select(CrawlRun).where(CrawlRun.site_id == site.id, CrawlRun.state.in_(("completed", "partial")))
                    .order_by(CrawlRun.created_at.desc()).limit(1))
    if not run or not run.robots:
        raise AppError(409, "Run a website audit first so logs can be compared with your robots.txt")
    out = analyse_crawler_logs(v.get("log", ""), robots_from_record(run.robots))
    out["bots"] = [{k: b[k] for k in ("token", "purpose", "requests", "requests_to_disallowed_paths", "assessment")} for b in out["bots"]]
    return out


def h_wikidata(db, ctx, site, v, fetcher):
    from .aeo import same_as_gaps, wikidata_observation
    from .intelligence import compare_entity, scoped
    from .intelligence_models import EntityProfile

    ctx.require("site.manage")
    obj = scoped(db, ctx, EntityProfile, _uuid(v.get("entity_id", ""), "entity"))
    obs = wikidata_observation(v.get("qid", "").strip().upper(), fetcher)
    obj.observations = [o for o in obj.observations if "wikidata.org" not in o["source"]["url"]][:99] + [obs]
    obj.analysis = {**compare_entity(obj.canonical, obj.observations), "same_as": same_as_gaps(obj.canonical, obs)}
    db.commit()
    return {"wikidata_label": obs["fields"].get("name"), "description": obs.get("description"), "profiles": obs["same_as"],
            **obj.analysis["same_as"], "conflicts": obj.analysis["conflicts"]}


def h_indexnow(db, ctx, site, v, fetcher):
    from .aeo import indexnow_setup, indexnow_submit, indexnow_verify

    action = v.get("action", "setup")
    if action == "verify":
        return indexnow_verify(db, ctx, site, fetcher)
    if action == "submit":
        ctx.require("site.manage")
        out = indexnow_submit(site, _lines(v.get("urls", ""), 10_000))
        tenancy.log(db, ctx, "site.indexnow_submitted", "site", site.id, reason="manual", **out)
        db.commit()
        return out
    return indexnow_setup(db, ctx, site)


def _sd(fn_name):
    def handler(db, ctx, site, v, fetcher):
        from . import search_data as sd

        ctx.require("site.manage")
        if fn_name == "decay":
            return sd.content_decay(db, ctx, site.id, days=int(v.get("days") or 28), min_clicks=int(v.get("min_clicks") or 20),
                                    drop=float(v.get("drop") or 30) / 100)
        c = _conn(db, ctx, site, v, "dataforseo")
        with _http() as http:
            if fn_name == "keywords":
                return sd.keyword_ideas(c, v["seed"], v.get("country") or "US", v.get("language") or "en", http)
            if fn_name == "serp":
                return sd.serp_check(c, v["keyword"], v.get("domain") or site.domain, v.get("country") or "US", v.get("language") or "en",
                                     v.get("device") or "desktop", http)
            if fn_name == "competitors":
                return sd.competitors(c, site.domain, v.get("country") or "US", v.get("language") or "en", http)
            if fn_name == "backlinks":
                return sd.backlinks(c, v.get("target") or site.domain, http)
            if fn_name == "unlinked":
                return sd.unlinked_mentions(c, v["brand"], [site.domain], http, fetcher)
            return sd.local_rank_grid(c, v["keyword"], v["business"], float(v["lat"]), float(v["lng"]), int(v.get("size") or 5),
                                      float(v.get("spacing_km") or 1), v.get("language") or "en", v.get("device") or "mobile", http)
    return handler


def h_authority(db, ctx, site, v, fetcher):
    from .search_data import authority_metrics

    with _http() as http:
        return authority_metrics(db, ctx, site.id, _lines(v.get("targets", ""), 50) or [site.domain], [_uuid(v["connection_id"], "connection")], http)


def h_plagiarism(db, ctx, site, v, fetcher):
    from .search_data import plagiarism_check

    ctx.require("site.manage")
    with _http() as http:
        return plagiarism_check(v.get("text", ""), http)


def h_listings(db, ctx, site, v, fetcher):
    from .config import get_settings
    from .intelligence import scoped
    from .intelligence_models import EntityProfile
    from .net import normalize_url
    from .search_data import check_listing

    ctx.require("site.manage")
    obj = scoped(db, ctx, EntityProfile, _uuid(v.get("entity_id", ""), "location"))
    rows = [check_listing(u, obj.canonical, fetcher, get_settings().robots_token.lower()) for u in
            (normalize_url(x) for x in _lines(v.get("urls", ""), 50)) if u]
    return {"listings": [{"url": r["url"], "state": r["state"], "consistent": r.get("consistent"), **(r.get("found") or {})} for r in rows]}


def h_inspect(db, ctx, site, v, fetcher):
    from .integrations import inspect_url

    ctx.require("site.manage")
    with _http() as http:
        return inspect_url(_conn(db, ctx, site, v, "gsc"), v.get("url", ""), http)


def h_bing(db, ctx, site, v, fetcher):
    from .integrations import bing_submit_urls

    ctx.require("site.manage")
    with _http() as http:
        return bing_submit_urls(_conn(db, ctx, site, v, "bing"), _lines(v.get("urls", "")), http)


def h_ai_referrals(db, ctx, site, v, fetcher):
    """Visits from AI assistants, from GA4 sessionSource rows. Queues the needed GA4 sync when none exists yet."""
    from sqlalchemy import func, text

    from .integrations import get_connection, queue_sync
    from .integrations_models import MetricPoint

    days = int(v.get("days") or 28)
    src = MetricPoint.dimensions["sessionSource"].astext
    since = utcnow().date() - timedelta(days=days)
    rows = db.execute(select(src, func.sum(MetricPoint.value)).where(
        MetricPoint.site_id == site.id, MetricPoint.metric == "ga4.sessions", MetricPoint.period_start >= since,
        MetricPoint.dimensions.has_key("sessionSource")).group_by(text("1"))).all()
    if not rows:
        if not v.get("connection_id"):
            raise AppError(409, "Choose your GA4 connection; we will import sessions by source first")
        c = get_connection(db, ctx, _uuid(v["connection_id"], "GA4 connection"), provider="ga4", site_id=site.id)
        end = utcnow().date() - timedelta(days=1)
        run = queue_sync(db, ctx, c, {"start_date": (end - timedelta(days=days - 1)).isoformat(), "end_date": end.isoformat(),
                                      "dimensions": ["date", "sessionSource"], "metrics": ["sessions", "keyEvents"]},
                         f"ai-referrals:{end}:{days}")
        return {"message": "Importing sessions by source from GA4. Refresh this page in a minute.", "sync_run": str(run.id)}
    total = sum(v_ for _, v_ in rows)
    ai = sorted(((s, n) for s, n in rows if s and any(r in s.lower() for r in AI_REFERRERS)), key=lambda x: -x[1])
    ai_total = sum(n for _, n in ai)
    return {"period_days": days, "ai_sessions": int(ai_total), "all_sessions": int(total),
            "ai_share_pct": round(100 * ai_total / total, 2) if total else None,
            "by_assistant": [{"source": s, "sessions": int(n)} for s, n in ai],
            "note": "Counts visits whose GA4 source is an AI assistant. Some assistants send no referrer, so this is a minimum."}


def h_channel(db, ctx, site, v, fetcher):
    from .channels import EVENTS, create_channel, public_channel
    from .integrations_models import NotificationChannel

    if v.get("kind"):
        config = {"chat_id": v.get("chat_id", ""), "endpoint": v.get("endpoint", ""), "recipients": v.get("recipients", ""),
                  "account_sid": v.get("account_sid", ""), "from_number": v.get("from_number", ""), "to_number": v.get("to_number", "")}
        create_channel(db, ctx, kind=v["kind"], name=v.get("name", ""), config=config, secret=v.get("secret", ""),
                       events=[e for e in EVENTS if v.get(f"event_{e}") or v.get("events") == "all"] or list(EVENTS))
    rows = db.scalars(select(NotificationChannel).where(NotificationChannel.tenant_id == ctx.tenant.id))
    return {"channels": [{k: c[k] for k in ("name", "kind", "events", "active", "last_delivery_at", "last_error")} for c in map(public_channel, rows)]}


def h_branding(db, ctx, site, v, fetcher):
    import base64

    from .reports import save_branding, verify_report_domain

    if v.get("action") == "verify":
        return verify_report_domain(db, ctx)
    data = {k: v[k] for k in ("company_name", "primary_color", "footer", "report_domain") if v.get(k) is not None and v.get(k) != ""}
    if v.get("logo_file"):
        data["logo_base64"] = base64.b64encode(v["logo_file"]).decode()
    data["hide_platform_name"] = v.get("hide_platform_name") == "yes"
    return save_branding(db, ctx, data)


def h_share(db, ctx, site, v, fetcher):
    from .reports import create_share

    return create_share(db, ctx, _uuid(v.get("artifact_id", ""), "saved report"), password=v.get("password", ""),
                        expires_days=int(v.get("expires_days") or 30))


def h_rules(db, ctx, site, v, fetcher):
    from .cms_automation import apply_rule, preview_rule

    ctx.require("site.manage")
    rule = {"resource": v.get("resource"), "field": v.get("field"), "template": v.get("template", ""), "language": v.get("language", ""),
            "preserve_existing": v.get("preserve_existing", "yes") == "yes", "name": v.get("name", "")}
    cid = _uuid(v.get("connection_id", ""), "WordPress connection")
    if v.get("preview_digest"):
        return apply_rule(db, ctx, site.id, cid, rule, v["preview_digest"], v.get("reviewed_note", ""))
    out = preview_rule(db, ctx, site.id, cid, rule, limit=int(v.get("limit") or 100))
    out["rows"] = [{k: r[k] for k in ("id", "action", "current", "proposed", "missing_variables")} for r in out["rows"]]
    out["apply"] = {"preview_digest": out["preview_digest"], "rule": rule}
    return out


def h_platform(db, ctx, site, v, fetcher):
    from .cms_automation import export_file, plan_platform_metadata, platform_items

    ctx.require("site.manage")
    platform = v.get("platform", "")
    config = {"shop": v.get("shop", ""), "collection_id": v.get("collection_id", ""), "base_url": v.get("base_url", "")}
    with _http() as http:
        items = platform_items(platform, config, v.get("secret", ""), http)
    rows = plan_platform_metadata(items, v.get("field", "seo_title"), v.get("template", ""), site.name or site.domain, v.get("preserve", "yes") == "yes")
    payload, _ = export_file(platform, rows)
    return {"summary": {k: sum(r["action"] == k for r in rows) for k in ("change", "unchanged", "skip_preserved", "skip_missing_variables")},
            "rows": [{k: r.get(k) for k in ("title", "action", "current", "proposed")} for r in rows], "import_file": payload}


def h_migration(db, ctx, site, v, fetcher):
    from .cms_automation import plan_migration, verify_migration
    from .models import CrawlRun, Page

    ctx.require("site.manage")
    if v.get("mode") == "verify":
        maps = [{"old": a, "new": b} for a, b in (ln.split(None, 1) for ln in _lines(v.get("mappings", "")) if len(ln.split()) == 2)]
        out = verify_migration(maps, fetcher)
        out["results"] = [{"old": r["old"], "final": r["final"], "status": r["status"], "passed": r["passed"]} for r in out["results"]]
        return out
    run = db.scalar(select(CrawlRun).where(CrawlRun.site_id == site.id, CrawlRun.state.in_(("completed", "partial")))
                    .order_by(CrawlRun.created_at.desc()).limit(1))
    if not run:
        raise AppError(409, "Run a website audit of the current site first")
    old = [{"url": u, "title": (d or {}).get("title")} for u, d in db.execute(select(Page.url, Page.data).where(Page.run_id == run.id,
                                                                                                            Page.status_code == 200))]
    new = [{"url": ln.split(" | ")[0].strip(), "title": ln.split(" | ", 1)[1].strip() if " | " in ln else ""} for ln in _lines(v.get("new_urls", ""), 50_000)]
    plan = plan_migration(old, new)
    return {"redirects": plan["redirects"], "unmatched": plan["unmatched"], "htaccess": plan["htaccess"], "nginx": plan["nginx"]}


# ---------------------------------------------------------------- registry
# field kinds: text, textarea, file, select:a,b, choice:<source>  (sources: connection:<prefix>, benchmark, entity, artifact)

F = lambda name, label, kind="text", help="": {"name": name, "label": label, "kind": kind, "help": help}  # noqa: E731
DFS = F("connection_id", "DataForSEO connection", "choice:connection:dataforseo", "Add one under Connect a service")
GEO = [F("country", "Country code", help="For example US, GB, IN"), F("language", "Language code", help="For example en")]


# ---------------------------------------------------------------- catalog completion handlers (sve.catalog_extras)


def h_api_keys(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    mode = v.get("mode", "list")
    if mode == "create":
        days = v.get("expires_days", "").strip()
        return cx.create_api_key(db, ctx, v.get("name", ""), v.get("scope", "read"), int(days) if days.isdigit() else None)
    if mode == "revoke":
        cx.revoke_api_key(db, ctx, _uuid(v.get("key_id", ""), "API key"))
    return {"message": "Use keys as 'Authorization: Bearer <key>' on /api/v1/t/<workspace>/… routes. Read keys act as a viewer.",
            "keys": cx.list_api_keys(db, ctx)}


def h_social(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx
    from .platform_models import SocialFeed

    mode = v.get("mode", "list")
    if mode == "add":
        feed = cx.create_feed(db, ctx, site, v.get("name", ""), v.get("feed_url", ""), v.get("authorization", ""), v.get("confirm") == "yes")
        feed = cx.refresh_feed(db, ctx, feed, fetcher)
    elif mode in ("refresh", "approve", "embed"):
        feeds = db.scalars(select(SocialFeed).where(SocialFeed.site_id == site.id, SocialFeed.revoked_at.is_(None))
                           .order_by(SocialFeed.created_at.desc())).all()
        if not feeds:
            raise AppError(409, "Add an authorized feed first")
        feed = feeds[0]
        if mode == "refresh":
            feed = cx.refresh_feed(db, ctx, feed, fetcher)
        elif mode == "approve":
            ids = _lines(v.get("approve_ids", "")) or [i["id"] for i in feed.items[: int(v.get("limit") or 12)]]
            cx.configure_feed(db, ctx, feed, include=v.get("include", ""), exclude=v.get("exclude", ""), media=v.get("media", "show"),
                              limit=int(v.get("limit") or 12), approve=ids)
        else:
            link = cx.embed_link(db, ctx, feed)
            return {"message": "Embed this on your own website. Only approved, cached items are shown.", "embed_url": link,
                    "embed_code": f'<iframe src="{link}" title="{feed.name}" loading="lazy" style="width:100%;min-height:640px;border:0"></iframe>'}
    feeds = db.scalars(select(SocialFeed).where(SocialFeed.site_id == site.id, SocialFeed.revoked_at.is_(None))).all()
    return {"feeds": [{"name": f.name, "source": f.source_url, "fetched": f.fetched_at, "items_cached": len(f.items),
                       "approved": len(f.approved), "showing": len(cx.visible_items(f)), "media": (f.filters or {}).get("media"),
                       "last_error": f.last_error} for f in feeds],
            "latest_items": [{"id": i["id"], "title": i["title"] or i["text"][:80], "published": i["published"], "has_media": bool(i["image"])}
                             for i in (feeds[0].items[:20] if feeds else [])]}


def h_files(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    data = v.get("file")
    if not isinstance(data, bytes | bytearray) or not data:
        raise AppError(422, "Choose a file you own")
    mode = v.get("mode", "optimize_image")
    if mode == "optimize_image":
        width = v.get("max_width", "").strip()
        return cx.optimize_image(bytes(data), v.get("format", "webp"), int(width) if width.isdigit() else 0, int(v.get("quality") or 80))
    if mode in ("csv_to_json", "json_to_csv"):
        try:
            return cx.convert_table(bytes(data), mode)
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise AppError(422, f"Could not read the file ({type(e).__name__})") from e
    if mode == "ocr":
        return cx.ocr_image(bytes(data), v.get("language", "eng") or "eng")
    raise AppError(422, "Choose what to do with the file")


def h_analytics_health(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    mode = v.get("mode", "health")
    if mode == "backfill":
        return cx.backfill(db, ctx, site)
    if mode == "attribution":
        return cx.ga4_attribution(db, ctx, site, _uuid(v.get("connection_id", ""), "GA4 connection"))
    rows = cx.connector_health(db, ctx, site)["connections"]
    for r in rows:
        r.pop("_gaps", None)
    return {"summary": {"connections": len(rows), "healthy": sum(r["state"] == "healthy" for r in rows),
                        "with_missing_periods": sum(bool(r["missing_periods"]) for r in rows)}, "connections": rows}


def h_directory(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    return cx.save_directory(db, ctx, listed=v.get("listed") == "yes", slug=v.get("slug", ""), headline=v.get("headline", ""),
                             services=v.get("services", ""), regions=v.get("regions", ""), website=v.get("website", ""), contact=v.get("contact", ""))


def h_billing(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    mode = v.get("mode", "overview")
    if mode == "request_refund":
        cx.request_refund(db, ctx, v.get("invoice_id", ""), v.get("amount", ""), v.get("reason", ""))
    elif mode in ("approve_refund", "reject_refund"):
        cx.decide_refund(db, ctx, _uuid(v.get("refund_id", ""), "refund"), mode.split("_")[0])
    elif mode == "partner_code":
        return cx.set_partner_code(db, ctx, v.get("partner_code", ""))
    elif mode == "partner_report":
        return cx.partner_report(db, ctx)
    out = cx.invoices(db, ctx)
    out["refund_requests"] = cx.list_refunds(db, ctx)
    out["promotion_codes"] = "Customers can enter a coupon or promotion code at checkout; codes are created and limited in Stripe."
    return out


def h_free_audit(db, ctx, site, v, fetcher):
    from .config import get_settings
    from .execution_models import LeadPolicy

    policy = db.get(LeadPolicy, ctx.tenant.id)
    ready = bool(policy and policy.capture_enabled and "free_audit_page" in (policy.permitted_sources or []))
    return {"message": "Ready – share or link this page." if ready else
            "Setup needed: enable lead capture and add 'free_audit_page' to permitted sources (Delivery → Leads → Lead policy).",
            "public_page": f"{get_settings().base_url.rstrip('/')}/free-audit/{ctx.tenant.id}", "ready": ready,
            "how_it_works": "Visitors give consent, verify their email, and staff see a scored, deduplicated lead with an audit they can run "
                            "and review before anything is sent."}


def h_devices(db, ctx, site, v, fetcher):
    from . import catalog_extras as cx

    return {"message": "Open the devices page on each browser you want alerts on." if cx.vapid_public_key()
            else "Browser push is awaiting setup: the operator must set SVE_VAPID_PRIVATE_KEY.",
            "devices_page": f"/t/{ctx.tenant.id}/devices", "install": "The app can be installed from the browser menu (Install Artificia)."}

FEATURES = {
    "connect": dict(group="Get started", icon="plug", title="Connect a service", run="Connect",
                    what="Add the API key for an AI engine or data provider once; every feature that needs it can then use it.",
                    why="AI answer tracking, keyword data, backlinks and Bing all read from your own accounts, so you control cost and terms.",
                    needs="An API key from the provider (stored encrypted, never shown again).", fn=h_connect, fields=[
                        F("provider", "Service", "select:openai_answers,perplexity,gemini,anthropic_answers,dataforseo_ai_overview,"
                          "dataforseo_ai_mode,dataforseo,moz,ahrefs,bing,pagespeed"),
                        F("name", "Nickname", help="So you recognise it later"), F("model", "Model name", help="AI engines only, e.g. the exact model id from the provider"),
                        F("api_key", "API key", help="Leave blank for DataForSEO / Moz"), F("login", "Login / access id", help="DataForSEO login or Moz access id"),
                        F("password", "Password / secret", help="DataForSEO password or Moz secret"),
                        F("location_codes", "Location codes", "textarea", "DataForSEO only: one per line, e.g. US=2840"),
                        F("site_url", "Bing site URL", help="Bing only; defaults to your site")]),
    "answer-runs": dict(group="AI visibility", icon="spark", title="Ask AI engines your questions", run="Ask now",
                        what="Sends every approved question in a benchmark to ChatGPT, Perplexity, Gemini, Claude and Google AI Overviews, "
                             "then records who was mentioned and cited.",
                        why="Shows whether AI assistants recommend you or your competitors when customers ask.",
                        needs="An approved benchmark (Measurements → Visibility) and at least one connected AI engine.", fn=h_answer_runs, fields=[
                            F("benchmark_id", "Benchmark", "choice:benchmark"),
                            F("connection_id", "Only this engine (optional)", "choice:connection:engines"), F("run_label", "Run name (optional)")]),
    "ai-referrals": dict(group="AI visibility", icon="trend", title="Visits from AI assistants", run="Show visits",
                         what="Counts website visits that came from ChatGPT, Perplexity, Gemini, Claude, Copilot and similar assistants.",
                         why="Proves whether AI visibility turns into real traffic.", needs="A connected GA4 property.", fn=h_ai_referrals, fields=[
                             F("connection_id", "GA4 connection", "choice:connection:ga4"), F("days", "Days", help="Default 28")]),
    "llms-txt": dict(group="AI visibility", icon="doc", title="llms.txt generator & checker", run="Run",
                     what="Builds a clean index of your key pages for AI tools, or checks one you already have.",
                     why="Optional hygiene: a tidy map of your best pages. It is a voluntary standard, not a ranking factor.",
                     needs="A completed website audit (to generate).", fn=h_llms, fields=[
                         F("mode", "What to do", "select:generate,check"), F("summary", "One-sentence summary of your business"),
                         F("text", "Existing llms.txt (for check)", "textarea")]),
    "crawler-logs": dict(group="AI visibility", icon="shield", title="AI crawler log check", run="Analyse",
                         what="Shows which AI crawlers (GPTBot, ClaudeBot, PerplexityBot…) really visit you and whether they follow your robots.txt.",
                         why="Confirms AI engines can actually read your site.", needs="A server or CDN access log (combined format).", fn=h_logs,
                         fields=[F("log", "Paste log lines", "textarea", "IP addresses are not stored")]),
    "wikidata": dict(group="AI visibility", icon="globe", title="Wikidata & profile check", run="Compare",
                     what="Compares your business profile with Wikidata and lists official profiles you have not declared with sameAs.",
                     why="AI engines lean on knowledge graphs to understand who you are.", needs="An entity in Studio → Entities and its Wikidata id.",
                     fn=h_wikidata, fields=[F("entity_id", "Entity", "choice:entity"), F("qid", "Wikidata id", help="For example Q42")]),
    "keywords": dict(group="Keywords & content", icon="search", title="Keyword ideas", run="Find keywords",
                     what="Finds related keywords with monthly searches, cost per click, difficulty and intent.",
                     why="Shows which questions are worth a page.", needs="A DataForSEO connection.", fn=_sd("keywords"),
                     fields=[DFS, F("seed", "Topic or keyword"), *GEO]),
    "serp": dict(group="Keywords & content", icon="rank", title="Rank checker", run="Check rank",
                 what="Checks where your site ranks for a keyword on desktop or mobile in a chosen country, with the top 10 results.",
                 why="See your real position and who outranks you.", needs="A DataForSEO connection.", fn=_sd("serp"),
                 fields=[DFS, F("keyword", "Keyword"), F("domain", "Domain (optional)"), *GEO, F("device", "Device", "select:desktop,mobile")]),
    "competitors": dict(group="Keywords & content", icon="users", title="Find competitors", run="Find",
                        what="Lists sites that rank for the same keywords as you.", why="Know who you are really competing with in search.",
                        needs="A DataForSEO connection.", fn=_sd("competitors"), fields=[DFS, *GEO]),
    "content-decay": dict(group="Keywords & content", icon="down", title="Pages losing traffic", run="Find pages",
                          what="Finds pages whose Google clicks dropped compared with the previous period.",
                          why="Refreshing a slipping page is usually faster than writing a new one.", needs="Search Console synced with the page dimension.",
                          fn=_sd("decay"), fields=[F("days", "Window (days)"), F("min_clicks", "Minimum clicks before"), F("drop", "Drop at least (%)")]),
    "plagiarism": dict(group="Keywords & content", icon="copy", title="Plagiarism check", run="Check",
                       what="Searches the web for copies of a piece of text.", why="Protects originality before you publish.",
                       needs="The operator's Copyscape key.", fn=h_plagiarism, fields=[F("text", "Text to check", "textarea")]),
    "backlinks": dict(group="Authority", icon="link", title="Backlinks", run="Show backlinks",
                      what="Lists sites linking to you, with totals for links and referring domains.", why="Links remain a strong trust signal.",
                      needs="A DataForSEO connection.", fn=_sd("backlinks"), fields=[DFS, F("target", "Domain (optional)")]),
    "authority": dict(group="Authority", icon="star", title="Authority scores (DA / DR)", run="Look up",
                      what="Looks up Moz DA/PA, Ahrefs DR or DataForSEO Rank for any domains.", why="Compare strength with competitors at a glance.",
                      needs="A Moz, Ahrefs or DataForSEO connection.", fn=h_authority,
                      fields=[F("connection_id", "Provider connection", "choice:connection:authority"), F("targets", "Domains (one per line)", "textarea")]),
    "unlinked": dict(group="Authority", icon="at", title="Unlinked mentions", run="Find",
                     what="Finds pages that mention your brand but do not link to you, and confirms each by visiting the page.",
                     why="These are the easiest links to earn: they already like you.", needs="A DataForSEO connection.", fn=_sd("unlinked"),
                     fields=[DFS, F("brand", "Brand name")]),
    "local-grid": dict(group="Local", icon="pin", title="Local rank grid", run="Scan area",
                       what="Checks your Google Maps position across a grid of points around your location.",
                       why="Shows exactly which neighbourhoods see you in the map pack.", needs="A DataForSEO connection.", fn=_sd("grid"),
                       fields=[DFS, F("keyword", "Search phrase", help="e.g. dentist near me"), F("business", "Business name exactly as on Google"),
                               F("lat", "Latitude"), F("lng", "Longitude"), F("size", "Grid size", "select:5,3,7"), F("spacing_km", "Spacing (km)"),
                               F("language", "Language code"), F("device", "Device", "select:mobile,desktop")]),
    "listings": dict(group="Local", icon="list", title="Directory listing check", run="Check listings",
                     what="Visits your directory listings (Yelp, Yellow Pages…) and checks name, phone and address match.",
                     why="Consistent business details build trust with Google and AI engines.", needs="A location in Studio → Entities.",
                     fn=h_listings, fields=[F("entity_id", "Location", "choice:entity"), F("urls", "Listing URLs (one per line)", "textarea")]),
    "url-inspection": dict(group="Search engines", icon="eye", title="Is my page on Google?", run="Inspect",
                           what="Asks Google Search Console whether a page is indexed, which canonical Google chose and when it was crawled.",
                           why="The definitive answer to \"why isn't my page showing?\"", needs="A Search Console connection.", fn=h_inspect,
                           fields=[F("connection_id", "Search Console", "choice:connection:gsc"), F("url", "Page URL")]),
    "indexnow": dict(group="Search engines", icon="bolt", title="Instant indexing (IndexNow)", run="Run",
                     what="Tells Bing, Yandex and others about new or updated pages right away. Runs automatically after verified publishes.",
                     why="New content gets discovered in hours, not weeks.", needs="A key file on your site (we generate it).", fn=h_indexnow,
                     fields=[F("action", "Step", "select:setup,verify,submit"), F("urls", "URLs to submit (one per line)", "textarea")]),
    "bing-submit": dict(group="Search engines", icon="send", title="Submit URLs to Bing", run="Submit",
                        what="Submits URLs through Bing Webmaster Tools.", why="Bing also powers Copilot answers.", needs="A Bing connection.",
                        fn=h_bing, fields=[F("connection_id", "Bing connection", "choice:connection:bing"), F("urls", "URLs (one per line)", "textarea")]),
    "alerts": dict(group="Reports & alerts", icon="bell", title="Alert channels", run="Save channel",
                   what="Sends audit regressions, AI collection failures, approvals and incidents to Slack, Teams, Discord, Google Chat, "
                        "Telegram, email, SMS or WhatsApp.", why="Problems reach the right person without anyone checking the dashboard.",
                   needs="A webhook URL or bot token for the channel.", fn=h_channel, fields=[
                       F("kind", "Channel", "select:slack,teams,discord,google_chat,telegram,webhook,email,twilio_sms,twilio_whatsapp"),
                       F("name", "Name"), F("secret", "Webhook URL / bot token / auth token"), F("chat_id", "Telegram chat id"),
                       F("endpoint", "Webhook endpoint"), F("recipients", "Email recipients (comma separated)"), F("account_sid", "Twilio account SID"),
                       F("from_number", "From number"), F("to_number", "To number"), F("events", "Events", "select:all")]),
    "branding": dict(group="Reports & alerts", icon="brush", title="White-label branding", run="Save branding",
                     what="Puts your agency name, colour and logo on every PDF and shared report, optionally on your own domain.",
                     why="Reports look like they come from you.", needs="Nothing; a logo PNG/JPEG is optional.", fn=h_branding, fields=[
                         F("company_name", "Company name"), F("primary_color", "Brand colour", help="#rrggbb"), F("logo_file", "Logo", "file"),
                         F("footer", "Report footer"), F("report_domain", "Custom report domain (optional)"),
                         F("hide_platform_name", "Hide Artificia name", "select:no,yes"), F("action", "Action", "select:save,verify")]),
    "share": dict(group="Reports & alerts", icon="share", title="Share a report", run="Create link",
                  what="Creates a link to a saved report that clients can open without an account, optionally password-protected.",
                  why="Share results in one click; links expire and can be revoked.", needs="A saved report (Measurements → Reports).",
                  fn=h_share, fields=[F("artifact_id", "Saved report", "choice:artifact"), F("password", "Password (optional)"),
                                      F("expires_days", "Expires after (days)")]),
    "metadata-rules": dict(group="Website automation", icon="wand", title="Bulk titles & descriptions", run="Preview",
                           what="Writes SEO titles, descriptions, slugs or image alt text for many pages, products or images from one template.",
                           why="Fixes hundreds of missing or weak tags in minutes, with approval and rollback.",
                           needs="A WordPress connection (WooCommerce for products).", fn=h_rules, fields=[
                               F("connection_id", "WordPress connection", "choice:connection:wordpress"),
                               F("resource", "Apply to", "select:posts,pages,products,media"),
                               F("field", "Field", "select:seo_title,seo_description,slug,alt_text,image_title"),
                               F("template", "Template", help="e.g. {product_name} by {brand} | {site_name}"),
                               F("preserve_existing", "Keep existing values", "select:yes,no"), F("language", "Language (WPML/Polylang, optional)")]),
    "platforms": dict(group="Website automation", icon="cart", title="Shopify, Webflow & PrestaShop metadata", run="Build import file",
                      what="Reads your store catalogue, writes titles or descriptions from a template and gives you a ready import file.",
                      why="Same bulk fixes for non-WordPress stores.", needs="A read-only API key for the store (used once, not stored).",
                      fn=h_platform, fields=[F("platform", "Platform", "select:shopify,webflow,prestashop"), F("secret", "API key / token"),
                                             F("shop", "Shopify store (*.myshopify.com)"), F("collection_id", "Webflow collection id"),
                                             F("base_url", "PrestaShop URL"), F("field", "Field", "select:seo_title,seo_description"),
                                             F("template", "Template"), F("preserve", "Keep existing values", "select:yes,no")]),
    "migration": dict(group="Website automation", icon="route", title="Site migration planner", run="Run",
                      what="Matches your old URLs to the new site, writes the redirect rules and later verifies every redirect.",
                      why="Moving a site without redirects is the fastest way to lose rankings.", needs="A completed audit of the current site.",
                      fn=h_migration, fields=[F("mode", "Step", "select:plan,verify"),
                                              F("new_urls", "New URLs (one per line, optional ' | title')", "textarea"),
                                              F("mappings", "Redirects to verify ('old new' per line)", "textarea")]),
    "api-keys": dict(group="Workspace & billing", icon="key", title="API keys", run="Run",
                     what="Create named REST API keys for this workspace, see when each was last used, and revoke them.",
                     why="Lets your own tools read audits and reports without sharing a person's password.",
                     needs="Owner or admin role.", fn=h_api_keys, fields=[
                         F("mode", "Action", "select:list,create,revoke"), F("name", "Key name", help="e.g. Looker Studio export"),
                         F("scope", "Scope", "select:read,write"), F("expires_days", "Expires after (days)", help="Blank = no expiry"),
                         F("key_id", "Key id to revoke")]),
    "billing": dict(group="Workspace & billing", icon="card", title="Plan, invoices, coupons & refunds", run="Run",
                    what="Shows your plan entitlement and invoices, records refund requests for staff review, and manages your partner code.",
                    why="Keeps subscription questions, discounts and referrals in one auditable place.",
                    needs="Owner role for refunds and partner codes; Stripe billing for invoices.", fn=h_billing, fields=[
                        F("mode", "Action", "select:overview,request_refund,approve_refund,reject_refund,partner_code,partner_report"),
                        F("invoice_id", "Invoice id (refund)"), F("amount", "Refund amount"), F("reason", "Reason", "textarea"),
                        F("refund_id", "Refund request id (staff decision)"), F("partner_code", "Partner code", help="e.g. HARBOUR-AGENCY")]),
    "directory": dict(group="Workspace & billing", icon="globe", title="Public directory listing", run="Save listing",
                      what="Opt in to a public profile in the Artificia directory, or remove it. Nothing is listed unless you choose to.",
                      why="Agencies and consultants can be found by businesses looking for search-visibility help.",
                      needs="Owner or admin role.", fn=h_directory, fields=[
                          F("listed", "List this workspace publicly", "select:no,yes"), F("slug", "Profile address", help="directory/<this>"),
                          F("headline", "One-line description"), F("services", "Services (comma separated)"),
                          F("regions", "Regions served (comma separated)"), F("website", "Website (https)"), F("contact", "Contact page (https)")]),
    "social-feed": dict(group="Authority", icon="share", title="Authorized social timeline", run="Run",
                        what="Imports a social or news feed you own (RSS, Atom or JSON Feed), lets you approve and filter items, "
                             "and gives you a responsive embed for your site.",
                        why="Shows fresh, brand-approved activity on your pages without third-party tracking scripts.",
                        needs="A feed URL for an account you own or are licensed to display.", fn=h_social, fields=[
                            F("mode", "Action", "select:list,add,refresh,approve,embed"), F("name", "Timeline name"),
                            F("feed_url", "Feed URL (https)"), F("authorization", "How you are authorized", "textarea",
                                                                  "e.g. 'Our company account; marketing lead approved display'"),
                            F("confirm", "I own or am licensed to display this account", "select:no,yes"),
                            F("approve_ids", "Item ids to show (one per line; blank = newest)", "textarea"),
                            F("include", "Only items mentioning (comma separated)"), F("exclude", "Hide items mentioning"),
                            F("media", "Images", "select:show,hide"), F("limit", "Items to show")]),
    "files": dict(group="Files", icon="doc", title="Image optimizer, file converter & OCR", run="Process file",
                  what="Optimize or convert images you own, convert CSV and JSON files, or read text from an image (OCR).",
                  why="Smaller images load faster; clean data files import cleanly; OCR recovers text from scans.",
                  needs="A file you own (max 900 kB). OCR needs Tesseract installed on the server.", fn=h_files, fields=[
                      F("mode", "Task", "select:optimize_image,csv_to_json,json_to_csv,ocr"), F("file", "File", "file:*"),
                      F("format", "Image format", "select:webp,jpeg,png"), F("max_width", "Max width (px)"),
                      F("quality", "Quality 30-95"), F("language", "OCR language", help="Tesseract code, e.g. eng")]),
    "analytics-health": dict(group="Reports & alerts", icon="pulse", title="Connector health & backfill", run="Run",
                             what="Checks each analytics connection, lists missing days, queues syncs to backfill them, and reads GA4 "
                                  "attribution settings.",
                             why="Reports and alerts are only as good as complete, correctly defined data.",
                             needs="At least one connected source (Search Console, GA4, Business Profile or Bing).", fn=h_analytics_health, fields=[
                                 F("mode", "Action", "select:health,backfill,attribution"),
                                 F("connection_id", "GA4 connection (attribution only)", "choice:connection:ga4")]),
    "free-audit": dict(group="Leads & agency", icon="users", title="Free website audit page", run="Show page",
                       what="A public, consent-based page where prospects request a free audit; leads are verified, scored and deduplicated.",
                       why="Turns interest into qualified, permissioned leads with a clear audit trail.",
                       needs="Lead capture enabled with the free_audit_page source permitted.", fn=h_free_audit, fields=[]),
    "browser-alerts": dict(group="Reports & alerts", icon="bell", title="Browser alerts & app install", run="Show",
                           what="Receive alerts as browser notifications on this device and install Artificia as an app.",
                           why="Urgent regressions reach you even when the dashboard is closed.",
                           needs="Operator VAPID key for push.", fn=h_devices, fields=[]),
}
GROUP_ORDER = ["Get started", "AI visibility", "Keywords & content", "Authority", "Local", "Search engines", "Reports & alerts",
               "Website automation", "Leads & agency", "Files", "Workspace & billing"]
ICONS = {"key": "M15 7a4 4 0 1 1-3.9 4.9L3 20v-3h3v-3h3l2.1-2.1A4 4 0 0 1 15 7z M16 8h.01", "card": "M3 6h18v12H3z M3 10h18 M7 15h3",
         "pulse": "M3 12h4l3-8 4 16 3-8h4", "plug": "M9 2v6 M15 2v6 M6 8h12v4a6 6 0 0 1-12 0z M12 18v4", "spark": "M12 3l2.4 5.6L20 11l-5.6 2.4L12 19l-2.4-5.6L4 11l5.6-2.4z",
         "trend": "M3 17l6-6 4 4 8-8 M15 7h6v6", "doc": "M6 3h9l4 4v14H6z M14 3v5h5 M9 13h7 M9 17h5",
         "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z", "globe": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M3 12h18 M12 3c2.5 3 2.5 15 0 18 M12 3c-2.5 3-2.5 15 0 18",
         "search": "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M20 20l-4-4", "rank": "M4 20V14 M10 20V8 M16 20v-4 M22 20V4",
         "users": "M16 20v-2a4 4 0 0 0-8 0v2 M12 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "down": "M3 7l6 6 4-4 8 8 M15 17h6v-6",
         "copy": "M8 8h12v12H8z M4 16V4h12", "link": "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1 M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
         "star": "M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z", "at": "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M16 12v1.5a2.5 2.5 0 0 0 5 0V12a9 9 0 1 0-3.5 7.1",
         "pin": "M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
         "list": "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01", "eye": "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
         "bolt": "M13 2L4 14h7l-1 8 9-12h-7z", "send": "M22 2L11 13 M22 2l-7 20-4-9-9-4z", "bell": "M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9 M10 21h4",
         "brush": "M9 15l6-6 4 4-6 6z M4 20c0-3 2-5 5-5", "share": "M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M8.6 13.5l6.8 4 M15.4 6.5l-6.8 4",
         "wand": "M15 4V2 M15 16v-2 M8 9h2 M20 9h2 M17.8 11.8L19 13 M17.8 6.2L19 5 M3 21l9-9 M12.2 6.2L11 5", "cart": "M3 3h2l2.4 12h11.2l2-8H6 M9 20h.01 M18 20h.01",
         "route": "M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z M18 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4z M6 15V9a4 4 0 0 1 4-4h6 M18 9v6a4 4 0 0 1-4 4H8"}


# ---------------------------------------------------------------- choices and rendering


def _choices(db, ctx, site, source: str) -> list[tuple[str, str]]:
    from .answer_engines import ENGINES
    from .integrations_models import Benchmark, Connection, ReportArtifact
    from .intelligence_models import EntityProfile

    if not site:
        return []
    if source.startswith("connection:"):
        want = source.split(":", 1)[1]
        groups = {"engines": set(ENGINES), "authority": {"dataforseo", "moz", "ahrefs"}}
        rows = db.scalars(select(Connection).where(Connection.site_id == site.id, Connection.revoked_at.is_(None)))
        return [(str(c.id), f"{c.name} ({c.provider})") for c in rows
                if (c.provider in groups[want] if want in groups else c.provider.startswith(want))]
    if source == "benchmark":
        return [(str(b.id), f"{b.name} ({b.state})") for b in db.scalars(select(Benchmark).where(Benchmark.site_id == site.id))]
    if source == "entity":
        return [(str(e.id), e.name) for e in db.scalars(select(EntityProfile).where(EntityProfile.site_id == site.id))]
    if source == "artifact":
        return [(str(a.id), f"{a.title} · {a.created_at:%d %b %Y}") for a in db.scalars(
            select(ReportArtifact).where(ReportArtifact.site_id == site.id).order_by(ReportArtifact.created_at.desc()).limit(50))]
    return []


def _site(db, ctx, site_id) -> Site | None:
    if site_id:
        return tenancy.get_site(db, ctx, _uuid(site_id, "website"))
    return db.scalar(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name).limit(1))


def _status(db, ctx, site, feature) -> str:
    for f in feature["fields"]:
        if f["kind"].startswith("choice:") and not f["name"].startswith("connection_id_opt") and not any(w in f["label"].lower() for w in ("optional", "only)")):
            if not _choices(db, ctx, site, f["kind"][7:]):
                return "setup"
    return "ready"


@router.get("/t/{tenant_id}/features")
def hub(request: Request, site_id: str = "", ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    site = _site(db, ctx, site_id)
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)).all()
    groups = {g: [] for g in GROUP_ORDER}
    for key, f in FEATURES.items():
        groups[f["group"]].append({"key": key, **{k: f[k] for k in ("title", "what", "needs", "icon")}, "status": _status(db, ctx, site, f)})
    return web.render(request, "features.html", groups=groups, site=site, sites=sites, icons=ICONS, feature=None)


@router.get("/t/{tenant_id}/features/{key}")
def feature_page(request: Request, key: str, site_id: str = "", ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db)):
    return _render(request, db, ctx, key, _site(db, ctx, site_id), {}, None, None)


def _render(request, db, ctx, key, site, values, result, error, status=200):
    if key not in FEATURES:
        raise AppError(404, "Feature not found")
    f = FEATURES[key]
    fields = [{**fl, "options": _choices(db, ctx, site, fl["kind"][7:]) if fl["kind"].startswith("choice:") else None} for fl in f["fields"]]
    sites = db.scalars(select(Site).where(Site.tenant_id == ctx.tenant.id).order_by(Site.name)).all()
    return web.render(request, "features.html", status=status, feature={"key": key, **{k: v for k, v in f.items() if k != "fn"}, "fields": fields},
                      site=site, sites=sites, values=values, result=result, run_error=error, icons=ICONS, groups=None)


@router.post("/t/{tenant_id}/features/{key}")
async def feature_run(request: Request, key: str, ctx: tenancy.Ctx = Depends(web_ctx), db: Session = Depends(get_db),
                      fetcher=Depends(get_fetcher)):
    form = await request.form()
    check_csrf(request, form.get("csrf"))
    if key not in FEATURES:
        raise AppError(404, "Feature not found")
    site = _site(db, ctx, form.get("site_id", ""))
    if site is None:
        raise AppError(409, "Add a website first")
    values = {}
    for k, v in form.multi_items():
        if k == "csrf":
            continue
        if hasattr(v, "read"):
            data = await v.read()
            limit = 900_000 if key == "files" else 400_000
            if len(data) > limit:
                return _render(request, db, ctx, key, site, {}, None, f"File too large (max {limit // 1000} kB)", 422)
            values[k] = data or None
        else:
            values[k] = str(v)[:2_000_000]
    shown = {k: v for k, v in values.items() if isinstance(v, str) and k not in ("secret", "api_key", "password")}
    try:
        result = FEATURES[key]["fn"](db, ctx, site, values, fetcher)
        return _render(request, db, ctx, key, site, shown, json.loads(json.dumps(result, default=str)), None)
    except AppError as e:
        db.rollback()
        return _render(request, db, ctx, key, site, shown, None, e.message, 422 if e.status < 500 else e.status)
    except Exception as e:
        from .integrations import ProviderFailure

        db.rollback()
        if isinstance(e, ProviderFailure):
            return _render(request, db, ctx, key, site, shown, None, f"The provider could not complete the request: {e}", 502)
        if not isinstance(e, KeyError | ValueError):
            raise
        return _render(request, db, ctx, key, site, shown, None, f"Please complete the form ({e})", 422)
