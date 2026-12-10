"""Import AI citation research (research_data.json from the ai-citation-* Claude skills) into a visibility benchmark.

python -m sve.cli import-research research_data.json --email you@example.com [--country US] [--utc-offset +05:30]

Brands come from meta.company + competitors, every bank question becomes a benchmark query (so untested ones show as
pending), and every COMPLETED/FAILED test goes through integrations.import_observation, so the app's exact-prompt,
approved-method, locale and retention rules apply unchanged. The analyst's own mention/recommendation judgements are
kept in the observation context; the app still runs its own deterministic extraction and review.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import select

from . import integrations as svc
from . import tenancy
from .errors import AppError
from .integrations_models import Benchmark, BenchmarkQuery
from .models import Site

TERMS = {  # consumer products the skills test in a browser; API engines live in answer_engines.ENGINES
    "ChatGPT Search": "https://openai.com/policies/terms-of-use/",
    "Perplexity": "https://www.perplexity.ai/hub/legal/terms-of-service",
    "Google Gemini": "https://policies.google.com/terms",
    "Claude": "https://www.anthropic.com/legal/consumer-terms",
    "Microsoft Copilot": "https://www.microsoft.com/en-us/microsoft-copilot/for-individuals/termsofuse",
    "Google AI Overviews": "https://policies.google.com/terms",
}
METHODS = {"live": ("browser_manual_capture", "Analyst asked the question in the platform's own interface and recorded "
                                              "the answer and its sources (ai-citation research skill)."),
           "external": ("user_supplied_export", "Answers and sources from an export or screenshots supplied by the account owner.")}
_TIME = re.compile(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(.*?)\s*$")
_OFFSET = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2}):?(\d{2})?$", re.I)


def _host(url: str) -> str:
    return (urlsplit((url or "").strip()).hostname or "").lower().removeprefix("www.")


def parse_offset(text: str) -> timezone | None:
    if text.strip().upper() in {"UTC", "GMT", "Z"}:
        return UTC
    m = _OFFSET.match(text.strip())
    if not m:
        return None
    delta = timedelta(hours=int(m[2]), minutes=int(m[3] or 0))
    return timezone(-delta if m[1] == "-" else delta)


def observed_at(test: dict, default_tz: timezone | None) -> datetime:
    """date + time ('16:05 +05:30', '16:05 UTC'); a zone abbreviation such as 'IST' needs --utc-offset."""
    m = _TIME.match(test.get("time") or "")
    hh, mm, ss, zone = (int(m[1]), int(m[2]), int(m[3] or 0), m[4]) if m else (0, 0, 0, "")
    tz = parse_offset(zone) if zone else default_tz or UTC
    if tz is None:
        if default_tz is None:
            raise ValueError(f"time {test.get('time')!r} has a zone abbreviation; pass --utc-offset such as +05:30")
        tz = default_tz
    return datetime.combine(date.fromisoformat(test["date"]), datetime.min.time(), tzinfo=tz).replace(hour=hh, minute=mm, second=ss)


def find_site(db, user, website: str):
    """The user's site whose domain matches meta.website, across all of their workspaces."""
    want = _host(website)
    for tenant, _role in tenancy.tenants_for(db, user):
        ctx = tenancy.context_for(db, user, tenant.id)
        for site in db.scalars(select(Site).where(Site.tenant_id == tenant.id)):
            if site.domain.lower().removeprefix("www.") == want:
                return ctx, site
    raise AppError(404, f"No site for {want or 'meta.website'} in your workspaces; add it in the app first")


def import_research(db, ctx, site, data: dict, *, country: str, language: str, name: str = "", retention_days: int = 30,
                    default_tz: timezone | None = None) -> dict:
    meta = data.get("meta", {})
    tests = data.get("tests", [])
    # Validate everything before writing anything.
    problems = [f"meta.{k} is required" for k in ("company", "website") if not meta.get(k)]
    times, pairs = {}, set()
    for t in tests:
        if t.get("status") not in ("COMPLETED", "FAILED"):
            continue
        try:
            if t["platform"] not in TERMS:
                raise ValueError(f"platform must be one of {', '.join(TERMS)}")
            if t.get("source", "live") not in METHODS:
                raise ValueError("source must be live or external")
            times[t["test_id"]] = observed_at(t, default_tz)
            pairs.add((t["platform"], t.get("source", "live")))
        except (KeyError, ValueError) as e:
            problems.append(f"{t.get('test_id', '?')}: {'missing ' if isinstance(e, KeyError) else ''}{e}")
    if problems:
        raise ValueError("; ".join(problems[:20]))
    name = name or f"{meta['company']} - AI citation research"
    bench = db.scalar(select(Benchmark).where(Benchmark.site_id == site.id, Benchmark.name == name))
    if bench is None:
        brands = [{"name": meta["company"], "aliases": meta.get("brand_aliases", []), "domains": [_host(meta["website"])], "client": True}]
        brands += [{"name": c["name"], "aliases": c.get("aliases", []), "domains": [_host(c.get("website", ""))], "client": False}
                   for c in data.get("competitors", [])]
        # Approved methods are immutable, so approve live capture on all six platforms now; later batches can then import.
        methods = [{"platform": p, "method": METHODS[s][0], "terms_url": TERMS[p], "authorization_basis": METHODS[s][1],
                    "retention_days": retention_days,
                    "limitations": "One observation per question, platform and time; answers vary with account, location and time."}
                   for p, s in sorted(pairs | {(p, "live") for p in TERMS})]
        bench = svc.create_benchmark(db, ctx, site.id, name, brands, methods)
    queries = {q.query: q for q in db.scalars(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == bench.id))}
    if bench.state == "draft":
        bank = {q["question_id"]: q for q in data.get("questions", [])}
        texts = [(q["question"], q) for q in bank.values()]
        texts += [(t["question_as_typed"], bank.get(t["question_id"], {})) for t in tests if t.get("question_as_typed")]
        for text, q in texts:
            if text not in queries:
                queries[text] = svc.add_query(db, ctx, bench.id, {
                    "query": text, "intent": (q.get("search_intent") or "unspecified")[:50], "country": country, "language": language,
                    "audience": (q.get("audience") or "")[:200], "product": (q.get("relevant_service") or "")[:200]})
        svc.approve_benchmark(db, ctx, bench.id, f"Imported from research_data.json ({len(bank)} questions); "
                                                 f"approved by CLI operator {ctx.user.email}")
    qtext = {q["question_id"]: q["question"] for q in data.get("questions", [])}
    out = {"benchmark_id": str(bench.id), "queries": len(queries), "imported": 0, "not_tested": 0, "skipped": []}
    for t in tests:
        if t.get("status") not in ("COMPLETED", "FAILED"):
            out["not_tested"] += 1
            continue
        text = t.get("question_as_typed") or qtext.get(t.get("question_id"), "")
        if text not in queries:
            out["skipped"].append((t["test_id"], "question is not in the approved benchmark; use a new --benchmark name"))
            continue
        if t.get("country") and t["country"] not in (country, meta.get("country")):
            out["skipped"].append((t["test_id"], f"tested from {t['country']}, benchmark country is {country}"))
            continue
        answer = (t.get("answer") or "").strip()
        absent = t["status"] == "COMPLETED" and answer.upper() == "NO AI OVERVIEW SHOWN"
        state = "failed" if t["status"] == "FAILED" else "absent" if absent else "succeeded"
        try:
            svc.import_observation(db, ctx, bench.id, {
                "query_id": queries[text].id, "external_id": f"skill:{t['test_id']}", "exact_query": text,
                "platform": t["platform"], "method": METHODS[t.get("source", "live")][0], "model_version": t.get("model") or "not shown",
                "run_label": t["date"], "state": state, "observed_at": times[t["test_id"]],
                "context": {"country": country, "language": language, "region": "", "signed_in": t.get("signed_in"),
                            "skill_test_id": t["test_id"], "skill_question_id": t.get("question_id"),
                            "recorded_time": f"{t['date']} {t.get('time', '')}".strip(),
                            "analyst": {k: t.get(k) for k in ("brand_mentioned", "company_recommended", "recommendation_position",
                                                              "competitors_mentioned", "verification")}},
                "evidence_url": t.get("evidence_ref") or f"research_data.json#{t['test_id']}",
                "answer": answer if state == "succeeded" else None,
                "citations": [{"url": c["url"], "kind": "linked_citation"} for c in t.get("citations", []) if c.get("url")],
                "error": None if state == "succeeded" else t.get("error") or (
                    "No AI Overview shown for this query" if absent else "Attempted; no usable answer captured"),
            })
            out["imported"] += 1
        except AppError as e:
            db.rollback()
            out["skipped"].append((t["test_id"], e.message))
    db.commit()  # an idempotent re-import commits nothing, so release its advisory locks here
    return out
