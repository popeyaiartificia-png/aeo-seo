"""Automated AI answer collection through official provider APIs (never consumer-interface scraping).

Each tenant connects its own API key (bring-your-own-key); endpoints are fixed here, never tenant-supplied.
Every answer is imported through integrations.import_observation, so the approved-query, approved-method,
locale and retention rules of a manual import apply unchanged. API answers are not identical to what a
signed-in consumer sees in the product; that limitation is stored with every observation.
"""
from __future__ import annotations

import base64
import re
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select

from . import tenancy
from .auth import utcnow
from .errors import AppError
from .integrations_models import Benchmark, BenchmarkQuery, Connection, VisibilityObservation

API_LIMITATION = ("Official API answer with the provider's web-search tool. It can differ from the signed-in consumer product, "
                  "personalised results and other locations; it is one sample, not the population of answers.")
_DOMAIN = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$", re.I)

ENGINES = {
    "openai_answers": {"platform": "ChatGPT (OpenAI API)", "method": "responses_api_web_search",
                       "url": "https://api.openai.com/v1/responses", "terms_url": "https://openai.com/policies/services-agreement/",
                       "docs": "https://platform.openai.com/docs/guides/tools-web-search", "credentials": {"api_key"}},
    "grok_answers": {"platform": "Grok (xAI API)", "method": "responses_api_web_search",
                     "url": "https://api.x.ai/v1/responses", "terms_url": "https://x.ai/legal/terms-of-service",
                     "docs": "https://docs.x.ai/developers/tools/web-search", "credentials": {"api_key"}},
    "perplexity": {"platform": "Perplexity (Sonar API)", "method": "sonar_chat_completions",
                   "url": "https://api.perplexity.ai/chat/completions", "terms_url": "https://www.perplexity.ai/hub/legal/terms-of-service",
                   "docs": "https://docs.perplexity.ai/api-reference/chat-completions-post", "credentials": {"api_key"}},
    "gemini": {"platform": "Gemini (Google AI API)", "method": "generate_content_google_search",
               "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
               "terms_url": "https://ai.google.dev/gemini-api/terms",
               "docs": "https://ai.google.dev/gemini-api/docs/google-search", "credentials": {"api_key"}},
    "anthropic_answers": {"platform": "Claude (Anthropic API)", "method": "messages_api_web_search",
                          "url": "https://api.anthropic.com/v1/messages", "terms_url": "https://www.anthropic.com/legal/commercial-terms",
                          "docs": "https://docs.anthropic.com/en/docs/agents-and-tools/tool-use/web-search-tool",
                          "credentials": {"api_key"}},
    "dataforseo_ai_overview": {"platform": "Google AI Overviews (DataForSEO SERP API)", "method": "serp_google_organic_ai_overview",
                               "url": "https://api.dataforseo.com/v3/serp/google/organic/live/advanced",
                               "terms_url": "https://dataforseo.com/terms-of-service",
                               "docs": "https://docs.dataforseo.com/v3/serp/google/organic/live/advanced/",
                               "credentials": {"login", "password"}},
    "dataforseo_ai_mode": {"platform": "Google AI Mode (DataForSEO SERP API)", "method": "serp_google_ai_mode",
                           "url": "https://api.dataforseo.com/v3/serp/google/ai_mode/live/advanced",
                           "terms_url": "https://dataforseo.com/terms-of-service",
                           "docs": "https://docs.dataforseo.com/v3/serp/google/ai_mode/live/advanced/",
                           "credentials": {"login", "password"}},
}
UNSUPPORTED = {"Microsoft Copilot": "Microsoft offers no public API for consumer Copilot answers. Import authorized evidence "
                                    "(manual capture with the platform's permission) through the observation import instead."}


def method_entry(provider: str) -> dict:
    """The benchmark method record a tenant approves before this engine may collect for it."""
    e = ENGINES[provider]
    return {"platform": e["platform"], "method": e["method"], "terms_url": e["terms_url"],
            "authorization_basis": "Tenant-owned API key used under the provider's API terms", "retention_days": 90,
            "limitations": API_LIMITATION}


def _citation(url: str, title: str = "", kind: str = "linked_citation") -> dict:
    return {"url": url, "kind": kind, "title": (title or "")[:300]}


def build_request(provider: str, config: dict, secrets_: dict, query: BenchmarkQuery) -> tuple[str, dict, object]:
    e, model = ENGINES[provider], config.get("model", "")
    if provider.startswith("dataforseo"):
        token = base64.b64encode(f"{secrets_['login']}:{secrets_['password']}".encode()).decode()
        location = (config.get("location_codes") or {}).get(query.country.upper())
        if not location:
            raise AppError(422, f"Configure a DataForSEO location code for country {query.country}")
        task = {"keyword": query.query, "location_code": int(location), "language_code": query.language.split("-")[0].lower(),
                "device": config.get("device", "desktop")}
        if provider == "dataforseo_ai_overview":
            task["load_async_ai_overview"] = True
        return e["url"], {"Authorization": f"Basic {token}"}, [task]
    if not model:
        raise AppError(422, "Set the provider model name on the connection; model names are never assumed")
    locale = f" Answer for a user in {query.country}" + (f", {query.region}" if query.region else "") + f", language {query.language}."
    if provider == "openai_answers":
        tool = {"type": "web_search", "user_location": {"type": "approximate", "country": query.country.upper()[:2]}}
        return e["url"], {"Authorization": f"Bearer {secrets_['api_key']}"}, {
            "model": model, "input": query.query, "instructions": locale, "tools": [tool], "store": False}
    if provider == "grok_answers":
        return e["url"], {"Authorization": f"Bearer {secrets_['api_key']}"}, {
            "model": model, "input": [{"role": "system", "content": locale}, {"role": "user", "content": query.query}],
            "tools": [{"type": "web_search"}], "store": False}
    if provider == "perplexity":
        return e["url"], {"Authorization": f"Bearer {secrets_['api_key']}"}, {
            "model": model, "messages": [{"role": "system", "content": locale}, {"role": "user", "content": query.query}]}
    if provider == "gemini":
        return e["url"].format(model=model), {"x-goog-api-key": secrets_["api_key"]}, {
            "contents": [{"parts": [{"text": query.query}]}], "systemInstruction": {"parts": [{"text": locale}]},
            "tools": [{"google_search": {}}]}
    return e["url"], {"x-api-key": secrets_["api_key"], "anthropic-version": "2023-06-01"}, {
        "model": model, "max_tokens": int(config.get("max_tokens", 1500)), "system": locale,
        "messages": [{"role": "user", "content": query.query}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 5}]}


def parse_response(provider: str, body: dict) -> dict:
    """Return {state, answer, citations, model_version, response_id, error}."""
    if provider in {"openai_answers", "grok_answers"}:
        texts, cites, queries = [], [], []
        for item in body.get("output", []):
            if item.get("type") == "web_search_call":
                action = item.get("action") or {}
                queries.extend(action.get("queries") or [action.get("query")])
            for c in item.get("content", []) if item.get("type") == "message" else []:
                if c.get("type") == "output_text":
                    texts.append(c.get("text", ""))
                    cites += [_citation(a["url"], a.get("title", "")) for a in c.get("annotations", []) if a.get("type") == "url_citation"]
        if provider == "grok_answers":
            linked = {citation["url"] for citation in cites}
            cites.extend(_citation(url, kind="source_reference") for url in body.get("citations") or []
                         if isinstance(url, str) and url not in linked)
        return {"answer": "".join(texts), "citations": cites, "model_version": body.get("model", ""),
                "response_id": body.get("id", ""), "search_queries": queries}
    if provider == "perplexity":
        msg = (body.get("choices") or [{}])[0].get("message", {})
        results = body.get("search_results") or [{"url": u} for u in body.get("citations", [])]
        return {"answer": msg.get("content", ""), "citations": [_citation(r["url"], r.get("title", "")) for r in results if r.get("url")],
                "model_version": body.get("model", ""), "response_id": body.get("id", "")}
    if provider == "gemini":
        cand = (body.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        cites = []
        for chunk in cand.get("groundingMetadata", {}).get("groundingChunks", []):
            web = chunk.get("web", {})
            # Grounding URIs are Google redirect links; the title carries the source domain, which brand matching needs.
            title = (web.get("title") or "").strip().lower()
            if _DOMAIN.match(title):
                cites.append({**_citation(f"https://{title}/", title, "source_reference"), "redirect_uri": web.get("uri", "")})
            elif web.get("uri"):
                cites.append(_citation(web["uri"], title, "source_reference"))
        return {"answer": text, "citations": cites, "model_version": body.get("modelVersion", ""),
                "search_queries": cand.get("groundingMetadata", {}).get("webSearchQueries", []),
                "response_id": body.get("responseId", "")}
    if provider == "anthropic_answers":
        texts, cites = [], []
        for block in body.get("content", []):
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
                cites += [_citation(c["url"], c.get("title", "")) for c in block.get("citations") or [] if c.get("url")]
            elif block.get("type") == "web_search_tool_result" and isinstance(block.get("content"), list):
                cites += [_citation(r["url"], r.get("title", ""), "source_reference") for r in block["content"] if r.get("url")]
        return {"answer": "".join(texts), "citations": cites, "model_version": body.get("model", ""), "response_id": body.get("id", "")}
    task = (body.get("tasks") or [{}])[0]
    if task.get("status_code") not in (20000, None):
        return {"state": "failed", "error": f"Provider task status {task.get('status_code')}: {task.get('status_message', '')}"[:500]}
    result = (task.get("result") or [{}])[0] or {}
    items = [i for i in result.get("items") or [] if i.get("type") in ("ai_overview", "ai_mode")]
    if not items:
        return {"state": "absent", "error": "The result page contained no AI answer feature for this query",
                "model_version": f"serp:{result.get('se_domain', 'google')}", "response_id": task.get("id", "")}
    answer, cites = [], []
    for item in items:
        answer.append(item.get("markdown") or item.get("text") or "")
        for ref in item.get("references") or []:
            if ref.get("url"):
                cites.append(_citation(ref["url"], ref.get("title", ""), "source_reference"))
        for sub in item.get("items") or []:
            answer.append(sub.get("markdown") or sub.get("text") or "")
            cites += [_citation(r["url"], r.get("title", ""), "source_reference") for r in sub.get("references") or [] if r.get("url")]
    return {"answer": "\n".join(a for a in answer if a), "citations": cites, "model_version": f"serp:{result.get('se_domain', 'google')}",
            "response_id": task.get("id", "")}


def call_engine(provider: str, config: dict, secrets_: dict, query: BenchmarkQuery, *, transport=None) -> dict:
    url, headers, payload = build_request(provider, config, secrets_, query)
    try:
        with httpx.Client(timeout=90, follow_redirects=False, trust_env=False, transport=transport) as client:
            r = client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        return {"state": "failed", "error": f"Network error: {type(exc).__name__}"}
    if r.status_code in (401, 403):
        return {"state": "blocked", "error": "Provider rejected the connection credentials"}
    if r.status_code == 429:
        return {"state": "failed", "error": "Provider rate limit reached"}
    if r.status_code >= 400 or len(r.content) > 3_000_000:
        return {"state": "failed", "error": f"Provider returned HTTP {r.status_code}"}
    try:
        body = r.json()
        parsed = parse_response(provider, body)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return {"state": "failed", "error": f"Unreadable provider response: {type(exc).__name__}"}
    if isinstance(body, dict):  # token counts for the caller's cost log (DataForSEO bills per task, not tokens)
        parsed["usage"] = body.get("usage") or body.get("usageMetadata")
    parsed.setdefault("state", "succeeded" if parsed.get("answer", "").strip() else "failed")
    if parsed["state"] == "failed" and not parsed.get("error"):
        parsed["error"] = "Provider returned no answer text"
    return parsed


def collect(db, ctx, benchmark_id, connection_ids: list, run_label: str = "", *, transport=None) -> dict:
    """Ask every approved query to every connected engine once, importing each result as an observation."""
    from .integrations import _scoped, connection_secrets, import_observation, require_connection

    ctx.require("site.manage")
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    if bench.state != "approved":
        raise AppError(409, "Approve the benchmark before collecting answers")
    if tenancy.is_paused(db, ctx.tenant.id, bench.site_id, "integration_sync"):
        raise AppError(409, "Collection is paused for this site")
    queries = list(db.scalars(select(BenchmarkQuery).where(BenchmarkQuery.benchmark_id == bench.id)))
    run_label = run_label or f"auto-{utcnow():%Y%m%dT%H%M}"
    summary = {"run_label": run_label, "observations": [], "skipped": []}
    for cid in connection_ids:
        c = _scoped(db, ctx, Connection, cid)
        if c.provider not in ENGINES or c.site_id != bench.site_id:
            raise AppError(422, "Connection is not an answer engine for this site")
        require_connection(c)
        e = ENGINES[c.provider]
        if not any(m["platform"] == e["platform"] and m["method"] == e["method"] for m in bench.methods):
            summary["skipped"].append({"connection_id": str(c.id), "reason": "Method not approved in this benchmark"})
            continue
        secrets_ = connection_secrets(c)
        for q in queries:
            external_id = f"{c.id}:{q.id}:{run_label}"
            done = db.scalar(select(VisibilityObservation).where(VisibilityObservation.benchmark_id == bench.id,
                                                                 VisibilityObservation.external_id == external_id))
            if done:  # re-running a label resumes it; the provider is never called (or billed) twice
                summary["observations"].append({"id": str(done.id), "platform": done.platform, "state": done.state, "reused": True})
                continue
            try:
                result = call_engine(c.provider, c.config, secrets_, q, transport=transport)
            except AppError as exc:
                result = {"state": "blocked", "error": exc.message}
            observed = utcnow()
            evidence = f"{e['url'].split('{')[0].rstrip('/')}#{result.get('response_id') or uuid.uuid4().hex}"
            data = {"query_id": q.id, "external_id": external_id, "exact_query": q.query, "platform": e["platform"],
                    "method": e["method"], "model_version": result.get("model_version") or c.config.get("model", "unknown"),
                    "run_label": run_label, "state": result["state"], "evidence_url": evidence,
                    "context": {"country": q.country, "language": q.language, "region": q.region, "collector": "answer_engines",
                                "connection_id": str(c.id), "limitation": API_LIMITATION,
                                "search_queries": list(dict.fromkeys(q.strip()[:500] for q in
                                    (result.get("search_queries") or []) if isinstance(q, str) and q.strip()))[:50]},
                    "answer": result.get("answer"), "citations": result.get("citations", []), "error": result.get("error"),
                    "observed_at": observed}
            row = import_observation(db, ctx, bench.id, data)
            summary["observations"].append({"id": str(row.id), "platform": row.platform, "state": row.state})
            if row.state in ("succeeded", "absent"):
                c.status, c.last_success_at, c.last_error = "connected", utcnow(), None
            else:
                c.last_error = row.error
        c.last_attempt_at = utcnow()
        db.commit()
    tenancy.log(db, ctx, "visibility.collected", "benchmark", bench.id, run_label=run_label, count=len(summary["observations"]))
    db.commit()
    return summary


def schedule_collection(db, ctx, benchmark_id, connection_ids: list, interval_days: int) -> Benchmark:
    from .integrations import _scoped
    from .jobs import enqueue

    ctx.require("site.manage")
    bench = _scoped(db, ctx, Benchmark, benchmark_id)
    if not 0 <= interval_days <= 90:
        raise AppError(422, "Cadence must be 0-90 days (zero disables)")
    for cid in connection_ids:
        connection = _scoped(db, ctx, Connection, cid)
        if connection.provider not in ENGINES or connection.site_id != bench.site_id:
            raise AppError(422, "Only answer-engine connections for this site can be scheduled")
    version = uuid.uuid4().hex[:16]
    bench.schedule_days = interval_days or None
    bench.collection = {"version": version, "interval_days": interval_days, "connection_ids": [str(c) for c in connection_ids],
                        "actor_id": str(ctx.user.id)} if interval_days else {}
    if interval_days:
        enqueue(db, "answer_collection", {"benchmark_id": str(bench.id), "version": version}, tenant_id=ctx.tenant.id,
                key=f"answer-collection:{bench.id}:{version}")
    tenancy.log(db, ctx, "visibility.collection_scheduled", "benchmark", bench.id, interval_days=interval_days)
    db.commit()
    return bench


def handle_answer_collection(db, job, fetcher=None, stop=None) -> str:
    from .integrations import _job_context
    from .jobs import enqueue

    bench = db.get(Benchmark, uuid.UUID(job.payload["benchmark_id"]))
    sched = bench.collection if bench else {}
    if not bench or bench.tenant_id != job.tenant_id or not sched or sched.get("version") != job.payload.get("version"):
        return "cancelled"
    try:
        ctx = _job_context(db, bench.tenant_id, uuid.UUID(sched["actor_id"]))
        collect(db, ctx, bench.id, [uuid.UUID(c) for c in sched["connection_ids"]], f"scheduled-{utcnow():%Y%m%d}")
    except AppError:
        return "cancelled"
    nxt = utcnow() + timedelta(days=sched["interval_days"])
    enqueue(db, "answer_collection", dict(job.payload), tenant_id=bench.tenant_id,
            key=f"answer-collection:{bench.id}:{sched['version']}:{nxt:%Y-%m-%d}", run_after=nxt)
    db.commit()
    return "succeeded"
