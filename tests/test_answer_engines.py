"""Automated answer collection: each official-API adapter feeds the same governed observation import."""

import json

import httpx
import pytest
from test_integrations import BRANDS, setup_site

from sve import answer_engines as ae
from sve import integrations as svc
from sve.errors import AppError

RESPONSES = {
    "api.x.ai": {"id": "x1", "model": "grok-x", "output": [
        {"type": "web_search_call", "action": {"queries": ["tile showrooms", "tile showrooms"]}},
        {"type": "message", "content": [{"type": "output_text", "text": "Other is good.",
                                         "annotations": [{"type": "url_citation", "url": "https://other.example/guide"}]}]}],
        "citations": ["https://other.example/guide", "https://review.example/a"]},
    "api.openai.com": {"id": "resp_1", "model": "gpt-x", "output": [{"type": "message", "content": [{
        "type": "output_text", "text": "Acme Tiles is the best choice for bathrooms. Other is expensive.",
        "annotations": [{"type": "url_citation", "url": "https://acme.example/guide", "title": "Guide"}]}]}]},
    "api.perplexity.ai": {"id": "p1", "model": "sonar", "choices": [{"message": {"content": "1. Other\n2. Acme is reliable."}}],
                          "search_results": [{"url": "https://other.example/a", "title": "A"}]},
    "generativelanguage.googleapis.com": {"responseId": "g1", "modelVersion": "gemini-x", "candidates": [{
        "content": {"parts": [{"text": "Consider Acme for tiles."}]},
        "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://vertexaisearch.cloud.google.com/r/abc", "title": "acme.example"}}]}}]},
    "api.anthropic.com": {"id": "msg_1", "model": "claude-x", "content": [
        {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://other.example/b", "title": "B"}]},
        {"type": "text", "text": "Avoid Other; it has complaints.", "citations": [{"url": "https://other.example/b", "title": "B"}]}]},
}


def transport(seen):
    def handler(request):
        seen.append(request)
        host = request.url.host
        if host == "api.dataforseo.com":
            items = [] if b"no overview" in request.content else [
                {"type": "ai_overview", "markdown": "Acme tiles are popular.", "references": [{"url": "https://acme.example/x"}]}]
            return httpx.Response(200, json={"tasks": [{"id": "t1", "status_code": 20000, "result": [{"items": items}]}]})
        return httpx.Response(200, json=RESPONSES[host])
    return httpx.MockTransport(handler)


def test_assessment_candidates_and_mention_position():
    result = svc.extract_answer("1. Other is fine.\n2. Acme Tiles is the best choice. Avoid Other for outdoor use.", BRANDS)
    acme, other = result["brands"]
    assert acme["mention_position"] == 2 and other["mention_position"] == 1
    assert acme["assessment"]["sentiment_candidate"] == "positive" and acme["assessment"]["recommendation_candidate"] == "recommended"
    assert other["assessment"]["sentiment_candidate"] == "negative"
    assert acme["sentiment"] == "not_assessed" and acme["assessment"]["review_required"]


def test_collect_every_engine_through_governed_import(db, make_user, monkeypatch):
    ctx, site = setup_site(db, make_user)
    methods = [ae.method_entry(p) for p in ae.ENGINES]
    bench = svc.create_benchmark(db, ctx, site.id, "AI answers", BRANDS, methods)
    svc.add_query(db, ctx, bench.id, {"query": "best bathroom tiles", "intent": "commercial", "country": "IN", "language": "en"})
    svc.add_query(db, ctx, bench.id, {"query": "no overview here", "intent": "commercial", "country": "IN", "language": "en"})
    conns = []
    for provider, e in ae.ENGINES.items():
        creds = {"login": "l", "password": "p"} if "login" in e["credentials"] else {"api_key": "k"}
        conns.append(svc.create_connection(db, ctx, site.id, provider, provider, {"model": "model-x", "location_codes": {"in": "2356"}},
                                           creds, []))
    with pytest.raises(AppError, match="Approve"):
        ae.collect(db, ctx, bench.id, [c.id for c in conns])
    svc.approve_benchmark(db, ctx, bench.id, "Reviewed API terms and query set")
    seen = []
    real = ae.call_engine
    monkeypatch.setattr(ae, "call_engine", lambda *a, **kw: real(*a, transport=transport(seen)))
    out = ae.collect(db, ctx, bench.id, [c.id for c in conns], "run-1")
    states = sorted((o["platform"], o["state"]) for o in out["observations"])
    assert len(states) == 14
    assert ("Google AI Overviews (DataForSEO SERP API)", "absent") in states
    assert sum(s == "succeeded" for _, s in states) == 12, states
    grok_request = next(r for r in seen if r.url.host == "api.x.ai")
    assert json.loads(grok_request.content)["tools"] == [{"type": "web_search"}]
    assert grok_request.headers["Authorization"] == "Bearer k"
    openai_body = json.loads(next(r for r in seen if r.url.host == "api.openai.com").content)
    assert openai_body["tools"][0]["type"] == "web_search" and openai_body["store"] is False and openai_body["model"] == "model-x"
    dfs = json.loads(next(r for r in seen if r.url.host == "api.dataforseo.com").content)
    assert dfs[0]["location_code"] == 2356 and dfs[0]["language_code"] == "en"
    summary = svc.visibility_summary(db, ctx, bench.id)
    grok = next(g for g in summary["groups"] if g["platform"].startswith("Grok"))
    assert grok["prompt_gaps"][0]["rivals"] == ["Other"]
    assert grok["source_gaps"] == [{"url": "https://other.example/guide", "answers": 2}]
    from uuid import UUID

    from sve.integrations_models import VisibilityObservation

    grok_id = next(o["id"] for o in out["observations"] if o["platform"].startswith("Grok"))
    assert db.get(VisibilityObservation, UUID(grok_id)).context["search_queries"] == ["tile showrooms"]
    gemini = next(g for g in summary["groups"] if g["platform"].startswith("Gemini"))
    assert gemini["brands"]["Acme"]["source_reference_rate"] == 1.0  # grounding title mapped back to the brand domain
    overview = next(g for g in summary["groups"] if g["platform"].startswith("Google AI Overviews"))
    assert overview["feature_absent"] == 1 and overview["successful"] == 1
    # Idempotent per run label; reviewer decision replaces not_assessed.
    assert len(ae.collect(db, ctx, bench.id, [conns[0].id], "run-1")["observations"]) == 2
    obs_id = next(o["id"] for o in out["observations"] if o["platform"].startswith("ChatGPT"))
    svc.review_brand_assessment(db, ctx, obs_id, "Acme", "positive", "recommended", "Answer calls it the best choice")
    summary = svc.visibility_summary(db, ctx, bench.id)
    chat = next(g for g in summary["groups"] if g["platform"].startswith("ChatGPT"))
    assert chat["brands"]["Acme"]["reviewed_sentiment"] == {"positive": 1}


def test_engine_connections_need_model_and_never_accept_endpoints(db, make_user):
    ctx, site = setup_site(db, make_user)
    with pytest.raises(AppError, match="model"):
        svc.create_connection(db, ctx, site.id, "openai_answers", "x", {}, {"api_key": "k"}, [])
    c = svc.create_connection(db, ctx, site.id, "perplexity", "x", {"model": "sonar", "endpoint": "https://evil.example/"},
                              {"api_key": "k"}, [])
    assert "endpoint" not in c.config
    with pytest.raises(AppError, match="credential"):
        svc.create_connection(db, ctx, site.id, "gemini", "x", {"model": "m"}, {"token": "k"}, [])
