"""Demo workspace for sales demonstrations: python -m sve.cli demo-seed <owner-email>

Creates a separate workspace "<Org> (Demo)" with two fictional businesses on reserved *.example domains, an audit history,
findings from the real rule catalogue, an approved AI-answer benchmark whose answers run through the real extraction
pipeline, and Search Console / GA4 metric points. Everything is marked demo (site.profile.demo) and the UI shows a banner.
"""
from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from . import integrations as svc
from . import rules, tenancy
from .answer_engines import ENGINES, method_entry
from .auth import utcnow
from .db import SessionLocal
from .findings import fingerprint
from .integrations_models import Connection, MetricPoint, ReportArtifact, SyncRun
from .models import CrawlRun, Finding, Membership, Tenant, User

SITES = [
    {"name": "Northwind Tiles", "domain": "northwindtiles.example", "industry": "ecommerce", "brand": "Northwind Tiles",
     "competitors": [("TileCraft", "tilecraft.example"), ("StoneHaus", "stonehaus.example")],
     "health": [61, 66, 70, 74, 79, 84, 87], "clicks": 140,
     "questions": ["best tiles for a small bathroom", "porcelain vs ceramic tiles for kitchen floor", "where to buy large format tiles online",
                   "how to choose anti-slip outdoor tiles", "best grout colour for white subway tiles", "tile shops with free samples"]},
    {"name": "BrightSmile Dental", "domain": "brightsmile.example", "industry": "local", "brand": "BrightSmile Dental",
     "competitors": [("CityDent", "citydent.example"), ("Pearl Clinic", "pearlclinic.example")],
     "health": [72, 75, 81, 83, 86, 90], "clicks": 55,
     "questions": ["emergency dentist open on weekends", "how much does teeth whitening cost", "best dentist for anxious patients",
                   "invisalign vs braces for adults"]},
]
FINDINGS = [("HTTP-001", 4), ("ONP-004", 18), ("ONP-002", 3), ("SD-002", 6), ("ONP-010", 22), ("PERF-003", 9), ("HTTP-003", 5),
            ("SOC-001", 14), ("CNT-003", 7), ("SEC-004", 1), ("IDX-004", 2), ("PERF-004", 1), ("LNK-001", 4), ("AEO-002", 1),
            ("ONP-015", 11), ("IMG-001", 6)]
ENGINE_BIAS = {"openai_answers": .72, "perplexity": .64, "gemini": .55, "anthropic_answers": .48, "dataforseo_ai_overview": .41}
POSITIVE = ["is a strong choice", "is well regarded for its range", "is often recommended", "stands out for clear pricing"]
NEUTRAL = ["also offers this", "is another option", "lists this on its site"]


def _answer(rnd, brand, domain, comps, mentioned, cited, q):
    parts = [f"Here is a practical answer to “{q}”."]
    order = [c for c in comps if rnd.random() < .62] or [rnd.choice(comps)]
    if mentioned:
        order.insert(rnd.randint(0, len(order)), (brand, domain))
    for i, (name, dom) in enumerate(order, 1):
        phrase = rnd.choice(POSITIVE if name == brand else POSITIVE + NEUTRAL)
        link = f" [source](https://{dom}/guide)" if (name != brand and rnd.random() < .5) or (name == brand and cited) else ""
        parts.append(f"{i}. {name} {phrase}.{link}")
    parts.append("Compare samples, warranties and reviews before deciding.")
    return "\n".join(parts)


def seed(owner_email: str, *, rnd: random.Random | None = None) -> str:
    rnd = rnd or random.Random(20261202)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == owner_email.lower()))
        if not user:
            raise SystemExit(f"No user {owner_email}; sign up first")
        base = db.scalar(select(Tenant).join(Membership).where(Membership.user_id == user.id).limit(1))
        tenant = tenancy.create_tenant(db, user, f"{base.name if base else 'Artificia'} (Demo)", "127.0.0.1")
        tenant.plan = "managed"
        db.commit()
        ctx = tenancy.context_for(db, user, tenant.id)
        for spec in SITES:
            _seed_site(db, ctx, spec, rnd)
        return str(tenant.id)


def _scorecard(health: int, total: int, i: int, n: int) -> dict:
    """Same shape as findings.scorecard() so every screen renders demo audits exactly like real ones."""
    left = n - i
    sev = {"critical": max(0, left - 4), "high": 2 + left, "medium": 5 + left, "low": 4 + left // 2, "info": 5 + left}
    return {"version": "demo", "coverage": {"urls_recorded": total + 20, "fetched": total + 12, "blocked_robots": 4, "blocked_unsafe": 0,
                                            "blocked_policy": 0, "failed": 1, "not_crawled": 0, "sitemap_urls": total,
                                            "sitemap_urls_crawled": total, "limit_reached": False},
            "technical_health": {"value": health, "numerator": round(total * health / 100), "denominator": total,
                                 "site_level_critical_or_high": False,
                                 "formula": "Indexable HTML pages with no critical/high finding / indexable HTML pages crawled in this run",
                                 "limitations": "Demo sample data."},
            "indexability": {"html_pages": total + 8, "indexable": total, "noindex": 5, "canonicalised_elsewhere": 3},
            "findings": {"by_severity": {s: sev.get(s, 0) for s in rules.SEVERITIES},
                         "by_category": {"on_page": 9, "links": 4, "performance": 4, "structured_data": 3, "social": 2, "aeo": 1}}}


def _seed_site(db, ctx, spec, rnd):
    site = tenancy.create_site(db, ctx, url=f"https://{spec['domain']}/", name=spec["name"], authorized=True,
                               profile={"demo": True, "business_model": spec["industry"]})
    site.verified_at = utcnow()
    now = utcnow()
    runs = []
    for i, h in enumerate(spec["health"]):
        at = now - timedelta(days=7 * (len(spec["health"]) - i))
        total = 180 + 6 * i
        run = CrawlRun(tenant_id=ctx.tenant.id, site_id=site.id, state="completed", trigger="schedule", config={"max_pages": 2000},
                       stats={"findings": {"new": max(0, 6 - i), "resolved": i * 2, "regressed": 1 if i == 3 else 0}},
                       scorecard=_scorecard(h, total, i, len(spec["health"])),
                       rules_version=rules.RULESET_VERSION, created_at=at, started_at=at, finished_at=at + timedelta(minutes=9))
        db.add(run)
        runs.append(run)
    db.flush()
    last = runs[-1]
    for rule_id, n in FINDINGS[: len(FINDINGS) - (4 if spec["industry"] == "local" else 0)]:
        r = rules.RULES[rule_id]
        urls = [f"https://{spec['domain']}/{p}/" for p in rnd.sample(["products", "bathroom", "kitchen", "outdoor", "blog/guide", "about",
                                                                       "contact", "samples", "services", "pricing", "faq"], 3)][:max(1, min(n, 3))]
        target = "site" if rule_id in {"SEC-004", "PERF-004", "AEO-002"} else urls[0]
        sev = r.severity
        db.add(Finding(tenant_id=ctx.tenant.id, site_id=site.id, fingerprint=fingerprint(rule_id, target), rule_id=rule_id, rule_version=r.version,
                       category=r.category, severity=sev, confidence=r.confidence, title=r.title, target=target, affected_urls=urls,
                       evidence=[{"source": "crawler", "observed_at": last.finished_at.isoformat(), "url": urls[0], "field": "sample",
                                  "value": f"{n} page(s) affected", "test": rule_id}],
                       observation=f"{n} page(s) affected in the latest audit.", recommendation=r.recommendation, validation_method=r.validation,
                       fix_risk=r.fix_risk, effort=r.effort, priority=round({"critical": 10, "high": 6, "medium": 3, "low": 1, "info": .25}[sev] * (1 + n / 10), 2),
                       score_explanation=[{"factor": "formula", "value": "severity x confidence x reach x key page / effort"}],
                       first_seen_run_id=runs[0].id, last_seen_run_id=last.id))
    db.commit()
    _seed_answers(db, ctx, site, spec, rnd)
    _seed_metrics(db, ctx, site, spec, rnd)


def _seed_answers(db, ctx, site, spec, rnd):
    brands = [{"name": spec["brand"], "aliases": [], "domains": [spec["domain"]], "client": True}] + \
             [{"name": n, "aliases": [], "domains": [d], "client": False} for n, d in spec["competitors"]]
    engines = list(ENGINE_BIAS)
    bench = svc.create_benchmark(db, ctx, site.id, "Customer questions", brands, [method_entry(e) for e in engines])
    queries = [svc.add_query(db, ctx, bench.id, {"query": q, "intent": "commercial", "country": "US", "language": "en"})
               for q in spec["questions"]]
    svc.approve_benchmark(db, ctx, bench.id, "Demo: representative customer questions across five answer engines")
    for week in range(4):
        for e in engines:
            for q in queries:
                bias = ENGINE_BIAS[e] + week * .04 - (.1 if spec["industry"] == "local" and e == "anthropic_answers" else 0)
                mentioned = rnd.random() < bias
                cited = mentioned and rnd.random() < .55
                when = utcnow() - timedelta(days=7 * (3 - week), hours=rnd.randint(1, 20))
                svc.import_observation(db, ctx, bench.id, {
                    "query_id": q.id, "external_id": f"demo:{e}:{q.id}:{week}", "exact_query": q.query, "platform": ENGINES[e]["platform"],
                    "method": ENGINES[e]["method"], "model_version": "demo-sample", "run_label": f"week-{week + 1}", "state": "succeeded",
                    "context": {"country": "US", "language": "en", "region": ""}, "evidence_url": f"https://demo.example/{e}/{q.id}/{week}",
                    "answer": _answer(rnd, spec["brand"], spec["domain"], spec["competitors"], mentioned, cited, q.query), "observed_at": when})


def _seed_metrics(db, ctx, site, spec, rnd):
    def conn(provider, config):
        c = Connection(tenant_id=ctx.tenant.id, site_id=site.id, provider=provider, name=f"{provider.upper()} (demo)", config=config,
                       credentials_enc=svc.encrypt_credentials(ctx.tenant.id, {"access_token": "demo"}), status="connected",
                       last_success_at=utcnow(), created_by=ctx.user.id)
        db.add(c)
        db.flush()
        run = SyncRun(tenant_id=ctx.tenant.id, connection_id=c.id, requested_by=ctx.user.id, state="succeeded", idempotency_key="demo",
                      request={"demo": True}, finished_at=utcnow())
        db.add(run)
        db.flush()
        return c, run
    gsc, gsc_run = conn("gsc", {"property": f"sc-domain:{spec['domain']}"})
    ga4, ga4_run = conn("ga4", {"property_id": "123456"})
    today = datetime.now(UTC).date()

    def point(c, run, metric, value, day, dims):
        fp = hashlib.sha256(f"{metric}|{day}|{sorted(dims.items())}".encode()).hexdigest()
        db.add(MetricPoint(tenant_id=ctx.tenant.id, site_id=site.id, connection_id=c.id, sync_run_id=run.id, fingerprint=fp, metric=metric,
                           value=float(value), unit="count", period_start=day, period_end=day, dimensions=dims, source="demo sample data"))
    for i in range(60, 0, -1):
        day = today - timedelta(days=i)
        weekly = 1 + .18 * (day.weekday() < 5)
        clicks = spec["clicks"] * (1 + (60 - i) / 110) * weekly * rnd.uniform(.88, 1.12)
        point(gsc, gsc_run, "gsc.clicks", round(clicks), day, {"date": day.isoformat()})
        point(gsc, gsc_run, "gsc.impressions", round(clicks * rnd.uniform(28, 34)), day, {"date": day.isoformat()})
        for src, share in (("google", .52), ("(direct)", .2), ("chatgpt.com", .05 + (60 - i) / 1500), ("perplexity.ai", .025),
                           ("gemini.google.com", .015), ("copilot.microsoft.com", .008), ("bing", .06), ("facebook.com", .04)):
            point(ga4, ga4_run, "ga4.sessions", round(clicks * 1.9 * share * rnd.uniform(.85, 1.15)), day,
                  {"date": day.isoformat(), "sessionSource": src})
    db.commit()
    report = svc.build_report(db, ctx, site.id, today - timedelta(days=28), today - timedelta(days=1))
    db.add(ReportArtifact(tenant_id=ctx.tenant.id, site_id=site.id, title=f"{spec['name']} · monthly report", payload=report))
    db.commit()

